import sqlite3
import hashlib
import json
import time
import re
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from config import Config
from loguru import logger

class DatabaseManager:
    """Manage SQLite database for tracking posted content and preventing duplicates"""
    
    def __init__(self):
        """Initialize database connection and create tables if needed"""
        self.db_path = Config.DATABASE_PATH
        self.init_database()
        logger.info(f"Database manager initialized: {self.db_path}")
    
    def init_database(self):
        """Create database tables if they don't exist"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Create posts table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS posts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        content_hash TEXT UNIQUE NOT NULL,
                        title TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        verse_reference TEXT,
                        content_json TEXT NOT NULL,
                        posted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        instagram_post_id TEXT,
                        success BOOLEAN NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # Create content_history table for tracking similar content
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS content_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        content_hash TEXT NOT NULL,
                        similar_hashes TEXT,
                        topic TEXT NOT NULL,
                        keywords TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # Create posting_schedule table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS posting_schedule (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        scheduled_time TIMESTAMP NOT NULL,
                        content_json TEXT NOT NULL,
                        status TEXT DEFAULT 'pending',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        posted_at TIMESTAMP,
                        error_message TEXT
                    )
                ''')
                
                # Create indexes for better performance
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_content_hash ON posts(content_hash)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_posted_at ON posts(posted_at)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_topic ON posts(topic)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_schedule_time ON posting_schedule(scheduled_time)')
                
                conn.commit()
                logger.info("Database tables initialized successfully")
                
        except Exception as e:
            logger.error(f"Error initializing database: {str(e)}")
            raise
    
    def generate_content_hash(self, content: Dict) -> str:
        """
        Generate a hash for content to identify duplicates
        
        Args:
            content: Content dictionary
            
        Returns:
            SHA256 hash of the content
        """
        # Create a normalized string from key content elements
        hash_elements = [
            content.get('title', '').lower().strip(),
            content.get('verse_reference', '').lower().strip(),
            content.get('topic', '').lower().strip(),
            # Use first slide content for hashing to avoid minor variations
            content.get('slide_breakdown', [''])[0].lower().strip() if content.get('slide_breakdown') else ''
        ]
        
        # Remove empty elements and join
        hash_string = '|'.join([elem for elem in hash_elements if elem])
        
        # Generate SHA256 hash
        return hashlib.sha256(hash_string.encode('utf-8')).hexdigest()
    
    def is_duplicate_content(self, content: Dict, similarity_threshold: float = 0.8) -> Tuple[bool, Optional[str]]:
        """
        Check if content is a duplicate or too similar to existing content
        
        Args:
            content: Content dictionary to check
            similarity_threshold: Minimum similarity to consider as duplicate (0.0 to 1.0)
            
        Returns:
            Tuple of (is_duplicate, reason)
        """
        try:
            content_hash = self.generate_content_hash(content)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Check for exact hash match
                cursor.execute('''
                    SELECT title, posted_at FROM posts 
                    WHERE content_hash = ? AND success = 1
                ''', (content_hash,))
                
                exact_match = cursor.fetchone()
                if exact_match:
                    return True, f"Exact duplicate found: '{exact_match[0]}' posted at {exact_match[1]}"
                
                # Check for similar content by topic and verse reference
                topic = content.get('topic', '')
                verse_ref = content.get('verse_reference', '')
                
                if verse_ref:
                    cursor.execute('''
                        SELECT title, posted_at FROM posts 
                        WHERE verse_reference = ? AND success = 1 
                        AND posted_at > datetime('now', ?)
                    ''', (verse_ref, f'-{Config.VERSE_COOLDOWN_DAYS} days'))
                    
                    verse_match = cursor.fetchone()
                    if verse_match:
                        return True, f"Same verse recently used: '{verse_match[0]}' posted at {verse_match[1]}"
                
                # Check for same topic posted recently.
                # If only one configured topic, this limit can deadlock posting, so it is disabled by default.
                enforce_topic_limit = len(Config.CONTENT_TOPICS) > 1 or Config.ENFORCE_TOPIC_WINDOW_LIMIT_SINGLE_TOPIC
                if enforce_topic_limit and topic:
                    cursor.execute('''
                        SELECT title, posted_at FROM posts 
                        WHERE topic = ? AND success = 1 
                        AND posted_at > datetime('now', ?)
                        ORDER BY posted_at DESC
                    ''', (topic, f'-{Config.TOPIC_WINDOW_DAYS} days'))
                    
                    recent_topic_posts = cursor.fetchall()
                    if len(recent_topic_posts) >= Config.MAX_TOPIC_POSTS_PER_WINDOW:
                        return True, (
                            f"Topic '{topic}' used too frequently. Recent posts: {len(recent_topic_posts)} "
                            f"in last {Config.TOPIC_WINDOW_DAYS} day(s)"
                        )
                
                return False, None
                
        except Exception as e:
            logger.error(f"Error checking duplicate content: {str(e)}")
            return False, None

    def get_uniqueness_context(self, days: int = None, limit: int = None) -> Dict[str, List[str]]:
        """
        Fetch recent successful posting context to guide prompt diversification.
        """
        lookback_days = days if days is not None else Config.UNIQUENESS_LOOKBACK_DAYS
        lookback_limit = limit if limit is not None else Config.UNIQUENESS_LOOKBACK_POSTS

        context = {
            "recent_titles": [],
            "recent_verses": [],
            "recent_hooks": [],
            "recent_topics": [],
        }
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    '''
                    SELECT title, verse_reference, topic, content_json
                    FROM posts
                    WHERE success = 1
                    AND posted_at > datetime('now', ?)
                    ORDER BY posted_at DESC
                    LIMIT ?
                    ''',
                    (f'-{lookback_days} days', lookback_limit),
                )
                rows = cursor.fetchall()

            for title, verse_reference, topic, content_json in rows:
                if title:
                    context["recent_titles"].append(str(title).strip())
                if verse_reference:
                    context["recent_verses"].append(str(verse_reference).strip())
                if topic:
                    context["recent_topics"].append(str(topic).strip())

                try:
                    payload = json.loads(content_json or "{}")
                except json.JSONDecodeError:
                    payload = {}
                hook = self._extract_hook_text(payload)
                if hook:
                    context["recent_hooks"].append(hook)

            # Deduplicate while preserving order.
            for key, values in context.items():
                seen = set()
                deduped = []
                for value in values:
                    norm = value.lower().strip()
                    if not norm or norm in seen:
                        continue
                    seen.add(norm)
                    deduped.append(value)
                context[key] = deduped
            return context

        except Exception as e:
            logger.warning(f"Failed to build uniqueness context: {e}")
            return context

    def _extract_hook_text(self, payload: Dict) -> str:
        """
        Best-effort extraction of the opening hook from saved content_json.
        """
        if not isinstance(payload, dict):
            return ""
        candidates = [
            payload.get("caption_hook", ""),
            payload.get("title", ""),
            ((payload.get("slide1", {}) or {}).get("headline", "")),
        ]
        story_slides = payload.get("story_slides") or []
        if story_slides and isinstance(story_slides, list):
            first = story_slides[0]
            if isinstance(first, dict):
                candidates.append(first.get("text", ""))

        for item in candidates:
            text = " ".join(str(item).split()).strip()
            if text:
                # Keep prompt context compact.
                return " ".join(re.findall(r"\w+|[^\w\s]", text))[:140]
        return ""
    
    def save_post_record(self, content: Dict, success: bool, instagram_post_id: Optional[str] = None, error_message: Optional[str] = None) -> bool:
        """
        Save a record of posted content
        
        Args:
            content: Content dictionary that was posted
            success: Whether the post was successful
            instagram_post_id: Instagram post ID if successful
            error_message: Error message if failed
            
        Returns:
            True if saved successfully, False otherwise
        """
        try:
            content_hash = self.generate_content_hash(content)
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO posts (
                        content_hash, title, topic, verse_reference, 
                        content_json, instagram_post_id, success
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    content_hash,
                    content.get('title', ''),
                    content.get('topic', ''),
                    content.get('verse_reference', ''),
                    json.dumps(content),
                    instagram_post_id,
                    success
                ))
                
                conn.commit()
                logger.info(f"Saved post record: {content.get('title', 'Unknown')} (Success: {success})")
                return True
                
        except Exception as e:
            logger.error(f"Error saving post record: {str(e)}")
            return False
    
    def get_recent_posts(self, days: int = 30, limit: int = 50) -> List[Dict]:
        """
        Get recent posts from the database
        
        Args:
            days: Number of days to look back
            limit: Maximum number of posts to return
            
        Returns:
            List of post records
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM posts 
                    WHERE posted_at > datetime('now', '-{} days')
                    ORDER BY posted_at DESC
                    LIMIT ?
                '''.format(days), (limit,))
                
                columns = [description[0] for description in cursor.description]
                posts = []
                
                for row in cursor.fetchall():
                    post_dict = dict(zip(columns, row))
                    # Parse JSON content
                    if post_dict['content_json']:
                        try:
                            post_dict['content'] = json.loads(post_dict['content_json'])
                        except json.JSONDecodeError:
                            post_dict['content'] = {}
                    posts.append(post_dict)
                
                return posts
                
        except Exception as e:
            logger.error(f"Error getting recent posts: {str(e)}")
            return []
    
    def get_posting_stats(self, days: int = 30) -> Dict:
        """
        Get posting statistics
        
        Args:
            days: Number of days to analyze
            
        Returns:
            Dictionary with statistics
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Total posts
                cursor.execute('''
                    SELECT COUNT(*) FROM posts 
                    WHERE posted_at > datetime('now', '-{} days')
                '''.format(days))
                total_posts = cursor.fetchone()[0]
                
                # Successful posts
                cursor.execute('''
                    SELECT COUNT(*) FROM posts 
                    WHERE posted_at > datetime('now', '-{} days') AND success = 1
                '''.format(days))
                successful_posts = cursor.fetchone()[0]
                
                # Posts by topic
                cursor.execute('''
                    SELECT topic, COUNT(*) as count FROM posts 
                    WHERE posted_at > datetime('now', '-{} days') AND success = 1
                    GROUP BY topic
                    ORDER BY count DESC
                '''.format(days))
                topics = dict(cursor.fetchall())
                
                # Recent failures
                cursor.execute('''
                    SELECT title, posted_at FROM posts 
                    WHERE posted_at > datetime('now', '-{} days') AND success = 0
                    ORDER BY posted_at DESC
                    LIMIT 5
                '''.format(days))
                recent_failures = cursor.fetchall()
                
                success_rate = (successful_posts / total_posts * 100) if total_posts > 0 else 0
                
                return {
                    'total_posts': total_posts,
                    'successful_posts': successful_posts,
                    'success_rate': success_rate,
                    'posts_by_topic': topics,
                    'recent_failures': recent_failures,
                    'period_days': days
                }
                
        except Exception as e:
            logger.error(f"Error getting posting stats: {str(e)}")
            return {}
    
    def cleanup_old_records(self, days_to_keep: int = 90) -> bool:
        """
        Clean up old database records to prevent database from growing too large
        
        Args:
            days_to_keep: Number of days of records to keep
            
        Returns:
            True if cleanup successful, False otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Delete old posts (keep successful ones longer)
                cursor.execute('''
                    DELETE FROM posts 
                    WHERE posted_at < datetime('now', '-{} days') 
                    AND success = 0
                '''.format(days_to_keep // 2))  # Keep failed posts for shorter time
                
                cursor.execute('''
                    DELETE FROM posts 
                    WHERE posted_at < datetime('now', '-{} days')
                '''.format(days_to_keep))
                
                # Delete old content history
                cursor.execute('''
                    DELETE FROM content_history 
                    WHERE created_at < datetime('now', '-{} days')
                '''.format(days_to_keep))
                
                # Delete old completed schedule entries
                cursor.execute('''
                    DELETE FROM posting_schedule 
                    WHERE created_at < datetime('now', '-{} days') 
                    AND status IN ('completed', 'failed')
                '''.format(days_to_keep // 3))
                
                deleted_rows = cursor.rowcount
                conn.commit()
                
                logger.info(f"Cleaned up {deleted_rows} old database records")
                return True
                
        except Exception as e:
            logger.error(f"Error cleaning up database: {str(e)}")
            return False
    
    def schedule_post(self, content: Dict, scheduled_time: datetime) -> bool:
        """
        Schedule a post for future posting
        
        Args:
            content: Content dictionary to schedule
            scheduled_time: When to post the content
            
        Returns:
            True if scheduled successfully, False otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO posting_schedule (scheduled_time, content_json)
                    VALUES (?, ?)
                ''', (scheduled_time.isoformat(), json.dumps(content)))
                
                conn.commit()
                logger.info(f"Scheduled post: {content.get('title', 'Unknown')} for {scheduled_time}")
                return True
                
        except Exception as e:
            logger.error(f"Error scheduling post: {str(e)}")
            return False
    
    def get_pending_posts(self, current_time: datetime) -> List[Dict]:
        """
        Get posts that are scheduled to be posted now or in the past
        
        Args:
            current_time: Current datetime
            
        Returns:
            List of scheduled post data
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT id, content_json FROM posting_schedule
                    WHERE scheduled_time <= ? AND status = 'pending'
                    ORDER BY scheduled_time ASC
                ''', (current_time.isoformat(),))
                
                pending_posts = []
                for post_id, content_json in cursor.fetchall():
                    try:
                        content = json.loads(content_json)
                        content['schedule_id'] = post_id
                        pending_posts.append(content)
                    except json.JSONDecodeError:
                        logger.error(f"Invalid JSON in scheduled post {post_id}")
                        continue
                
                return pending_posts
                
        except Exception as e:
            logger.error(f"Error getting pending posts: {str(e)}")
            return []
    
    def update_schedule_status(self, schedule_id: int, status: str, error_message: Optional[str] = None) -> bool:
        """
        Update the status of a scheduled post
        
        Args:
            schedule_id: ID of the scheduled post
            status: New status ('completed', 'failed', etc.)
            error_message: Error message if failed
            
        Returns:
            True if updated successfully, False otherwise
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE posting_schedule 
                    SET status = ?, posted_at = CURRENT_TIMESTAMP, error_message = ?
                    WHERE id = ?
                ''', (status, error_message, schedule_id))
                
                conn.commit()
                return True
                
        except Exception as e:
            logger.error(f"Error updating schedule status: {str(e)}")
            return False

# Example usage and testing
if __name__ == "__main__":
    # Test the database manager
    try:
        db = DatabaseManager()
        
        # Test content
        test_content = {
            'title': 'Test Post',
            'topic': 'love and relationships',
            'verse_reference': 'Bhagavad Gita Chapter 2, Verse 47',
            'content': 'Test content for database',
            'slides_needed': 1,
            'slide_breakdown': ['Test slide content']
        }
        
        # Test duplicate checking
        is_dup, reason = db.is_duplicate_content(test_content)
        print(f"Is duplicate: {is_dup}, Reason: {reason}")
        
        # Test saving post record
        success = db.save_post_record(test_content, True, "test_post_id")
        print(f"Saved post record: {success}")
        
        # Test getting stats
        stats = db.get_posting_stats()
        print(f"Stats: {stats}")
        
    except Exception as e:
        print(f"Error testing database manager: {e}")
