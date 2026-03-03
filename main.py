#!/usr/bin/env python3
"""
Main automation script for an Instagram carousel autopublisher.
This script orchestrates content generation, image creation, and Instagram posting.
"""

import os
import sys
import time
import json
import schedule
import random
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import signal
from pathlib import Path

# Setup logging first
from loguru import logger
import pytz

# Import our modules
from config import Config, setup_directories, validate_config
from gemini_content_generator import GeminiContentGenerator
from image_processor import ImageProcessor
from instagram_api import InstagramAPI
from database_manager import DatabaseManager
from audio_processor import AudioProcessor

class InstagramBot:
    """Main bot class that coordinates all components"""
    
    def __init__(self):
        """Initialize the Instagram bot"""
        logger.info("Initializing Instagram Carousel Bot...")
        
        # Setup directories
        setup_directories()
        
        # Validate configuration
        try:
            validate_config()
        except ValueError as e:
            logger.error(f"Configuration validation failed: {e}")
            logger.error("Please check your .env file and ensure all required API keys are set")
            sys.exit(1)
        
        # Initialize components
        try:
            self.content_generator = GeminiContentGenerator()
            self.image_processor = ImageProcessor()
            self.instagram_api = InstagramAPI()
            self.database = DatabaseManager()
            self.audio_processor = AudioProcessor()
            
            # Validate Instagram API is initialized (manual or automatic posting)
            # If automated posting isn't available, it will use manual posting mode
            if not self.instagram_api:
                logger.error("Failed to initialize Instagram API")
                sys.exit(1)
            
            logger.info("All components initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize components: {str(e)}")
            sys.exit(1)
        
        # Setup timezone
        self.timezone = pytz.timezone('Asia/Calcutta')
        
        # Track running state
        self.running = True
        self.posts_today = 0
        self.last_post_date = None
        
        logger.info(f"Bot initialized for IG Business Account ID: {Config.INSTAGRAM_BUSINESS_ACCOUNT_ID}")
    
    def generate_and_post_content(self, topic: Optional[str] = None) -> bool:
        """
        Generate content and post to Instagram
        
        Args:
            topic: Specific topic to generate content for
            
        Returns:
            True if posted successfully, False otherwise
        """
        try:
            logger.info(f"Starting content generation and posting process")
            self._clear_output_staging()

            uniqueness_context = self.database.get_uniqueness_context()
            attempted_titles: List[str] = []
            attempted_verses: List[str] = []
            desired_slides = int(getattr(Config, "SLIDES_COUNT", 0) or 0)

            def _generate_candidate(candidate_topic: Optional[str], attempt_no: int, duplicate_reason: str = "") -> Dict:
                ctx = dict(uniqueness_context or {})
                ctx["attempted_titles"] = list(attempted_titles)
                ctx["attempted_verses"] = list(attempted_verses)
                if duplicate_reason:
                    ctx["duplicate_reason"] = duplicate_reason
                return self.content_generator.generate_content(
                    candidate_topic,
                    uniqueness_context=ctx,
                    attempt_index=attempt_no,
                    desired_slides=desired_slides if desired_slides > 0 else None,
                )
            
            # Generate content
            logger.info("Generating content with Gemini AI...")
            content = _generate_candidate(topic, attempt_no=1)
            
            if not content:
                logger.error("Failed to generate content")
                return False
            
            logger.info(f"Generated content: '{content['title']}'")
            
            # Check for duplicates
            is_duplicate, reason = self.database.is_duplicate_content(content)
            if is_duplicate:
                logger.warning(f"Content is duplicate: {reason}")
                attempted_titles.append((content or {}).get("title", ""))
                attempted_verses.append((content or {}).get("verse_reference", "") or (content or {}).get("shloka_ref", ""))
                
                # Try generating different content up to 3 times
                for attempt in range(3):
                    logger.info(f"Attempting to generate unique content (attempt {attempt + 1}/3)")
                    alternative_topics = [t for t in Config.CONTENT_TOPICS if t != content.get('topic')]
                    new_topic = random.choice(alternative_topics) if alternative_topics else topic
                    
                    content = _generate_candidate(new_topic, attempt_no=attempt + 2, duplicate_reason=reason or "")
                    if content:
                        is_duplicate, reason = self.database.is_duplicate_content(content)
                        if not is_duplicate:
                            logger.info("Generated unique content on retry")
                            break
                        else:
                            logger.warning(f"Retry {attempt + 1} also duplicate: {reason}")
                            attempted_titles.append((content or {}).get("title", ""))
                            attempted_verses.append((content or {}).get("verse_reference", "") or (content or {}).get("shloka_ref", ""))
                else:
                    logger.error("Failed to generate unique content after 3 attempts")
                    return False
            # Save caption summary as a text file (same format as create_post)
            self._write_caption_file(content)

            # Create template images if needed
            self.image_processor.create_template_images()
            
            # Generate images
            logger.info(f"Creating {content['slides_needed']} images...")
            image_paths = self.image_processor.create_post_images(content)
            
            if not image_paths:
                logger.error("Failed to create images")
                self.database.save_post_record(content, False, error_message="Image creation failed")
                return False
            
            logger.info(f"Created {len(image_paths)} images: {[os.path.basename(p) for p in image_paths]}")
            
            # Generate audio if enabled
            audio_paths = []
            if Config.GENERATE_AUDIO:
                logger.info("Generating audio narration...")
                audio_paths = self.audio_processor.generate_audio_for_content(content)
                if audio_paths:
                    logger.info(
                        f"Generated audio clips: {[os.path.basename(p) for p in audio_paths]}"
                    )
                else:
                    logger.warning("Audio generation failed, continuing without audio")

            if Config.REQUIRE_UPLOAD_APPROVAL:
                if not self._confirm_instagram_upload(content, image_paths):
                    logger.warning("Instagram upload canceled by terminal approval")
                    self.database.save_post_record(content, False, error_message="Upload canceled by user")
                    self._save_manual_post_draft(content, image_paths, audio_paths, "Upload canceled by user")
                    return False
            
            # Post to Instagram
            logger.info("Posting to Instagram...")
            success = self.instagram_api.post_content(content, image_paths)
            
            if success:
                logger.info(f"✅ Successfully posted: '{content['title']}'")
                self.database.save_post_record(content, True)
                
                # Update daily counter
                today = datetime.now(self.timezone).date()
                if self.last_post_date != today:
                    self.posts_today = 0
                    self.last_post_date = today
                self.posts_today += 1
                
                logger.info(f"Posts today: {self.posts_today}/{Config.POSTS_PER_DAY}")
                
                # Cleanup old files
                self._cleanup_generated_files(image_paths, audio_paths)
                
                return True
            else:
                logger.error(f"❌ Failed to post: '{content['title']}'")
                self.database.save_post_record(content, False, error_message="Instagram posting failed")
                self._save_manual_post_draft(content, image_paths, audio_paths, "Instagram posting failed")
                return False
                
        except Exception as e:
            logger.error(f"Error in content generation and posting: {str(e)}")
            if 'content' in locals():
                self.database.save_post_record(content, False, error_message=str(e))
                self._save_manual_post_draft(
                    content,
                    locals().get("image_paths", []),
                    locals().get("audio_paths", []),
                    str(e),
                )
            return False

    def _clear_output_staging(self) -> None:
        """
        Clear previously generated slides/captions before creating a new post,
        matching create_post.py behavior.
        """
        try:
            os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
            removed = 0
            for filename in os.listdir(Config.OUTPUT_DIR):
                if filename.endswith(('.png', '.jpg', '.jpeg', '.txt')):
                    filepath = os.path.join(Config.OUTPUT_DIR, filename)
                    if os.path.isfile(filepath):
                        os.remove(filepath)
                        removed += 1
            if removed:
                logger.info(f"Cleared {removed} old output files from {Config.OUTPUT_DIR}")
        except Exception as e:
            logger.warning(f"Failed to clear output staging files: {e}")

    def _save_manual_post_draft(
        self,
        content: Dict,
        image_paths: List[str],
        audio_paths: List[str],
        error_message: Optional[str] = None,
    ) -> None:
        """
        Persist a manual draft so failed Instagram uploads are not lost.
        """
        try:
            manual_posts_dir = os.path.join(Config.BASE_DIR, "manual_posts")
            os.makedirs(manual_posts_dir, exist_ok=True)
            timestamp = int(time.time())
            draft_path = os.path.join(manual_posts_dir, f"post_{timestamp}.json")

            payload = {
                "title": content.get("title", ""),
                "caption": content.get("caption") or content.get("content") or "",
                "verse_reference": content.get("verse_reference") or content.get("shloka_ref") or "",
                "practical_advice": content.get("practical_advice") or "",
                "hashtags": content.get("hashtags") or [],
                "images": image_paths,
                "audio_paths": audio_paths,
                "created_at": datetime.now(self.timezone).isoformat(),
                "post_error": error_message or "",
            }

            with open(draft_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)

            logger.warning(f"Saved manual upload draft: {draft_path}")
        except Exception as draft_error:
            logger.error(f"Failed to save manual upload draft: {draft_error}")

    def _write_caption_file(self, content: Dict) -> Optional[str]:
        """
        Save the caption text and hashtags in the same style as `create_post.py`.
        """
        try:
            os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
            timestamp = int(time.time())
            caption_path = os.path.join(Config.OUTPUT_DIR, f"caption_{timestamp}.txt")
            if self.instagram_api:
                caption_text = self.instagram_api.build_caption(content).strip()
            else:
                caption_text = (
                    content.get("caption_hook")
                    or content.get("title")
                    or content.get("caption")
                    or content.get("content")
                    or ""
                ).strip()

            hashtags = content.get("hashtags") or []
            normalized_hashtags = [
                tag if str(tag).startswith("#") else f"#{str(tag).strip()}"
                for tag in hashtags
                if str(tag).strip()
            ]

            with open(caption_path, "w", encoding="utf-8") as f:
                f.write(caption_text)
                f.write("\n\n")
                f.write(".\n.\n.\n\n")
                f.write(" ".join(normalized_hashtags))

            logger.info(f"Saved caption text to {caption_path}")
            return caption_path
        except Exception as e:
            logger.warning(f"Failed to save caption file: {e}")
            return None

    def _confirm_instagram_upload(self, content: Dict, image_paths: List[str]) -> bool:
        """
        Ask for terminal approval before publishing to Instagram.
        """
        title = (content or {}).get("title") or (content or {}).get("caption_hook") or "Untitled post"
        logger.info(
            f"Awaiting approval before upload: '{title}' with {len(image_paths)} image(s)."
        )
        print("\n" + "=" * 72)
        print(f"Ready to upload: {title}")
        print(f"Slides: {len(image_paths)}")
        print("Type 'y' to post now. Any other input cancels upload.")
        print("=" * 72)
        try:
            answer = input("Approve Instagram upload? [y/N]: ").strip().lower()
        except EOFError:
            logger.warning("No interactive terminal input available; upload canceled.")
            return False
        return answer in {"y", "yes"}
    
    def _cleanup_generated_files(self, image_paths: List[str], audio_paths: List[str], keep_recent: int = 5):
        """
        Clean up generated files to save disk space
        
        Args:
            image_paths: List of image paths from current post
            audio_path: Audio path from current post
            keep_recent: Number of recent files to keep
        """
        try:
            # Clean up old output images
            output_dir = Config.OUTPUT_DIR
            if os.path.exists(output_dir):
                output_files = []
                for file in os.listdir(output_dir):
                    if file.endswith(('.png', '.jpg', '.jpeg')):
                        filepath = os.path.join(output_dir, file)
                        output_files.append((filepath, os.path.getmtime(filepath)))
                
                # Sort by modification time (newest first)
                output_files.sort(key=lambda x: x[1], reverse=True)
                
                # Keep recent files, delete older ones (but not from current post)
                current_basenames = [os.path.basename(p) for p in image_paths]
                
                for i, (filepath, mtime) in enumerate(output_files):
                    filename = os.path.basename(filepath)
                    # Keep recent files and current post files
                    if i >= keep_recent * Config.POSTS_PER_DAY and filename not in current_basenames:
                        try:
                            os.remove(filepath)
                            logger.debug(f"Cleaned up old image: {filename}")
                        except Exception as e:
                            logger.warning(f"Failed to delete {filename}: {e}")
            
            # Clean up audio files
            self.audio_processor.cleanup_old_audio_files(days_to_keep=7)
            
        except Exception as e:
            logger.warning(f"Error during cleanup: {e}")
    
    def schedule_posts(self):
        """Setup the posting schedule"""
        logger.info("Setting up posting schedule...")
        
        for post_time in Config.POST_TIMES:
            schedule.every().day.at(post_time).do(self.scheduled_post_job)
            logger.info(f"Scheduled daily post at {post_time}")
        
        # Schedule maintenance tasks
        schedule.every().day.at("02:00").do(self.daily_maintenance)
        schedule.every().sunday.at("03:00").do(self.weekly_maintenance)
        
        logger.info("Posting schedule configured")
    
    def scheduled_post_job(self):
        """Job function called by scheduler"""
        try:
            today = datetime.now(self.timezone).date()
            
            # Reset daily counter if new day
            if self.last_post_date != today:
                self.posts_today = 0
                self.last_post_date = today
            
            # Check if we've reached daily limit
            if self.posts_today >= Config.POSTS_PER_DAY:
                logger.info(f"Daily posting limit reached ({self.posts_today}/{Config.POSTS_PER_DAY})")
                return
            
            # Generate and post content
            success = self.generate_and_post_content()
            
            if success:
                logger.info(f"Scheduled post completed successfully")
            else:
                logger.error("Scheduled post failed")
                
        except Exception as e:
            logger.error(f"Error in scheduled post job: {e}")
    
    def daily_maintenance(self):
        """Daily maintenance tasks"""
        try:
            logger.info("Running daily maintenance...")
            
            # Clean up old database records
            self.database.cleanup_old_records(days_to_keep=90)
            
            # Clean up old audio files
            self.audio_processor.cleanup_old_audio_files(days_to_keep=7)
            
            # Get and log posting stats
            stats = self.database.get_posting_stats(days=7)
            logger.info(f"Weekly stats: {stats['successful_posts']} successful posts, {stats['success_rate']:.1f}% success rate")
            
        except Exception as e:
            logger.error(f"Error in daily maintenance: {e}")
    
    def weekly_maintenance(self):
        """Weekly maintenance tasks"""
        try:
            logger.info("Running weekly maintenance...")
            
            # More aggressive cleanup
            self.database.cleanup_old_records(days_to_keep=60)
            
            # Clean up old images
            output_dir = Config.OUTPUT_DIR
            if os.path.exists(output_dir):
                current_time = time.time()
                week_ago = current_time - (7 * 24 * 60 * 60)
                
                for filename in os.listdir(output_dir):
                    filepath = os.path.join(output_dir, filename)
                    if os.path.isfile(filepath) and os.path.getmtime(filepath) < week_ago:
                        try:
                            os.remove(filepath)
                            logger.debug(f"Weekly cleanup: removed {filename}")
                        except Exception as e:
                            logger.warning(f"Failed to remove {filename}: {e}")
            
            # Log comprehensive stats
            stats = self.database.get_posting_stats(days=30)
            logger.info(f"Monthly performance: {stats}")
            
        except Exception as e:
            logger.error(f"Error in weekly maintenance: {e}")
    
    def run_continuous(self):
        """Run the bot continuously with scheduled posts"""
        logger.info("Starting Instagram Carousel Bot in continuous mode")
        logger.info(f"📅 Posting {Config.POSTS_PER_DAY} times daily at: {', '.join(Config.POST_TIMES)}")
        
        # Setup schedule
        self.schedule_posts()
        
        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("Bot is running... Press Ctrl+C to stop")
        
        try:
            while self.running:
                schedule.run_pending()
                time.sleep(60)  # Check every minute
                
        except KeyboardInterrupt:
            logger.info("Received interrupt signal")
        
        logger.info("Bot stopped gracefully")
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {signum}, shutting down...")
        self.running = False
    
    def run_single_post(self, topic: Optional[str] = None):
        """Run a single post immediately (for testing)"""
        logger.info("🧪 Running single post for testing")
        
        success = self.generate_and_post_content(topic)
        
        if success:
            logger.info("✅ Single post completed successfully")
        else:
            logger.error("❌ Single post failed")
        
        return success
    
    def show_stats(self, days: int = 7):
        """Show posting statistics"""
        stats = self.database.get_posting_stats(days)
        
        print(f"\n📊 Posting Statistics (Last {days} days)")
        print("=" * 50)
        print(f"Total Posts: {stats['total_posts']}")
        print(f"Successful Posts: {stats['successful_posts']}")
        print(f"Success Rate: {stats['success_rate']:.1f}%")
        
        if stats['posts_by_topic']:
            print(f"\nPosts by Topic:")
            for topic, count in stats['posts_by_topic'].items():
                print(f"  • {topic}: {count}")
        
        if stats['recent_failures']:
            print(f"\nRecent Failures:")
            for title, date in stats['recent_failures']:
                print(f"  • {title} ({date})")
        
        print("=" * 50)

def main():
    """Main function"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Instagram Carousel Automation Bot')
    parser.add_argument('--mode', choices=['continuous', 'single', 'stats'], 
                       default='continuous',
                       help='Run mode: continuous (scheduled), single (test post), or stats (show statistics)')
    parser.add_argument('--now', action='store_true',
                       help='Post one time immediately and exit (shortcut for --mode single)')
    parser.add_argument('--topic', type=str, 
                       help='Specific topic for single post mode')
    parser.add_argument('--days', type=int, default=7,
                       help='Number of days for stats mode')
    parser.add_argument('--log-level', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
                       default='INFO', help='Log level')
    
    args = parser.parse_args()

    # Determine effective mode (allow --now to override)
    run_mode = 'single' if args.now else args.mode
    
    # Configure logging
    logger.remove()  # Remove default handler
    
    # Add console handler
    logger.add(
        sys.stdout,
        level=args.log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    )
    
    # Add file handler
    log_dir = Path(Config.BASE_DIR) / "logs"
    log_dir.mkdir(exist_ok=True)
    
    logger.add(
        log_dir / "autopublisher_{time:YYYY-MM-DD}.log",
        level="DEBUG",
        rotation="1 day",
        retention="30 days",
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"
    )
    
    try:
        # Initialize bot
        bot = InstagramBot()
        
        # Run based on mode
        if run_mode == 'continuous':
            bot.run_continuous()
        elif run_mode == 'single':
            bot.run_single_post(args.topic)
        elif run_mode == 'stats':
            bot.show_stats(args.days)
            
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
