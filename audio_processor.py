import os
import re
import time
from typing import Dict, List, Optional
from config import Config
from loguru import logger

try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False
    logger.warning("pyttsx3 not installed; falling back to gTTS for audio.")

from gtts import gTTS

class AudioProcessor:
    """Handle audio generation for Instagram posts"""

    KRISHNA_VOICE_KEYWORDS = [
        "rishi",
        "hemant",
        "raj",
        "vijay",
        "male",
        "daniel",
        "alex",
        "fred",
        "jorge",
        "tom",
    ]
    
    def __init__(self):
        """Initialize the audio processor"""
        self.audio_dir = os.path.join(Config.BASE_DIR, 'audio')
        os.makedirs(self.audio_dir, exist_ok=True)
        logger.info("Audio processor initialized")
    
    def generate_audio_for_content(self, content: Dict) -> List[str]:
        """
        Generate audio narration for content
        
        Args:
            content: Content dictionary from Gemini
            
        Returns:
            Path to generated audio file or None if failed
        """
        if not Config.GENERATE_AUDIO:
            logger.info("Audio generation disabled in configuration")
            return []
        
        try:
            logger.info(f"Generating audio for: {content['title']}")
            
            slide_texts = self._build_slide_texts(content)
            
            if not slide_texts:
                logger.warning("No slide text available for audio generation")
                return []

            audio_paths: List[str] = []
            for idx, slide_text in enumerate(slide_texts, start=1):
                slide_title = f"{content['title']}_slide{idx}"
                path = self._create_audio_file(slide_text, slide_title)
                if path:
                    audio_paths.append(path)
                else:
                    logger.error(f"Failed to create audio for slide {idx}")
            
            if audio_paths:
                logger.info(f"Generated audio clips: {audio_paths}")
            return audio_paths
            
        except Exception as e:
            logger.error(f"Error generating audio: {str(e)}")
            return []
    
    def _prepare_audio_text(self, content: Dict) -> str:
        """
        Prepare text content for audio narration
        
        Args:
            content: Content dictionary
            
        Returns:
            Formatted text for audio
        """
        audio_parts = []
        
        # Add title
        if 'title' in content:
            audio_parts.append(content['title'])
        
        # Add main content or slide breakdown
        if 'slide_breakdown' in content and content['slide_breakdown']:
            # Use slide content for better narration
            for i, slide_text in enumerate(content['slide_breakdown']):
                if i > 0:  # Add pause between slides
                    audio_parts.append("... ")
                audio_parts.append(slide_text)
        elif 'content' in content:
            audio_parts.append(content['content'])
        
        # Add Sanskrit verse if available
        if 'sanskrit_verse' in content and content['sanskrit_verse']:
            audio_parts.append(f"The Sanskrit verse is: {content['sanskrit_verse']}")
        
        # Add verse reference
        if 'verse_reference' in content and content['verse_reference']:
            audio_parts.append(f"From {content['verse_reference']}")
        
        # Add practical advice
        if 'practical_advice' in content and content['practical_advice']:
            audio_parts.append(f"Practical advice: {content['practical_advice']}")
        
        # Join all parts
        full_text = '. '.join(audio_parts)
        full_text = self._clean_text_for_speech(full_text)
        style = getattr(Config, "AUDIO_STYLE", "default")
        if style == "monk":
            full_text = self._apply_monk_style(full_text)
        return full_text

    def _build_slide_texts(self, content: Dict) -> List[str]:
        texts: List[str] = []
        breakdown = content.get("slide_breakdown") or []
        for idx, slide_text in enumerate(breakdown, start=1):
            cleaned = self._clean_text_for_speech(slide_text)
            if cleaned:
                texts.append(self._apply_audio_style(cleaned, slide_index=idx))

        if not texts and 'content' in content:
            cleaned = self._clean_text_for_speech(content['content'])
            texts = [self._apply_audio_style(cleaned, slide_index=1)]
        if not texts and 'title' in content:
            cleaned = self._clean_text_for_speech(content['title'])
            texts = [self._apply_audio_style(cleaned, slide_index=1)]
        return texts

    def _apply_audio_style(self, text: str, slide_index: int = 1) -> str:
        style = getattr(Config, "AUDIO_STYLE", "default")
        if style == "monk":
            return self._apply_monk_style(text)
        if style == "krishna":
            return self._apply_krishna_style(text, slide_index=slide_index)
        return text

    def _apply_monk_style(self, text: str) -> str:
        """
        Approximate a calmer, more meditative delivery using punctuation-based pauses.
        gTTS doesn't support pitch/tone changes, so we lean on rhythm and spacing.
        """
        # More pauses after commas and before key sections
        text = text.replace(", ", ", ... ")
        text = text.replace("Practical advice", "... Practical advice")
        text = text.replace("From ", "... From ")

        # Encourage shorter phrases (avoid long run-ons)
        text = text.replace(" - ", ". ")

        # Avoid excessive ellipses
        while "...." in text:
            text = text.replace("....", "...")
        while "... ..." in text:
            text = text.replace("... ...", "...")

        return text.strip()

    def _apply_krishna_style(self, text: str, slide_index: int = 1) -> str:
        """
        Devotional narration style that sounds like guidance from Krishna to Arjuna.
        """
        refined = self._apply_monk_style(text)
        # Add invocation on first slide for a Krishna-like narrative voice.
        if slide_index == 1 and not refined.lower().startswith(("arjuna", "o arjuna", "partha")):
            refined = f"Arjuna, listen calmly. {refined}"
        refined = re.sub(r"\byou\b", "you, Arjuna", refined, count=1, flags=re.IGNORECASE)
        while "Arjuna, Arjuna" in refined:
            refined = refined.replace("Arjuna, Arjuna", "Arjuna")
        return refined.strip()
    
    def _clean_text_for_speech(self, text: str) -> str:
        """
        Clean text to make it more suitable for speech synthesis
        
        Args:
            text: Raw text
            
        Returns:
            Cleaned text for speech
        """
        # Remove or replace characters that don't work well with TTS
        replacements = {
            '&': 'and',
            '@': 'at',
            '#': 'hashtag',
            '...': '. ',
            '–': '-',
            '—': '-',
            '‘': "'",
            '’': "'",
            '“': '"',
            '”': '"',
            '•': '. ',
            '→': 'to',
            '←': 'from'
        }
        
        for old, new in replacements.items():
            text = text.replace(old, new)
        
        # Remove excessive whitespace
        text = ' '.join(text.split())
        
        # Ensure proper sentence endings
        if text and not text.endswith(('.', '!', '?')):
            text += '.'
        
        return text
    
    def _create_audio_file(self, text: str, title: str) -> Optional[str]:
        """
        Create audio file from text using Google Text-to-Speech
        
        Args:
            text: Text to convert to speech
            title: Title for filename
            
        Returns:
            Path to created audio file or None if failed
        """
        try:
            # Create safe filename
            safe_title = "".join(c for c in title if c.isalnum() or c in (' ', '-', '_')).rstrip()
            safe_title = safe_title.replace(' ', '_')[:50]  # Limit length
            
            timestamp = int(time.time())
            filename = f"{safe_title}_{timestamp}.mp3"
            filepath = os.path.join(self.audio_dir, filename)
            
            # Create TTS object
            engine_preference = getattr(Config, "AUDIO_TTS_ENGINE", "pyttsx3")
            if engine_preference == "pyttsx3" and PYTTSX3_AVAILABLE:
                if self._synthesize_with_pyttsx3(text, filepath):
                    return filepath
                logger.warning("pyttsx3 synthesis failed; falling back to gTTS")

            # Fallback to gTTS
            return self._synthesize_with_gtts(text, filepath)
            
        except Exception as e:
            logger.error(f"Error creating audio file: {str(e)}")
            return None

    def _synthesize_with_pyttsx3(self, text: str, filepath: str) -> bool:
        try:
            engine = pyttsx3.init()
            voice_id = self._choose_pyttsx3_voice(engine)
            if voice_id:
                engine.setProperty("voice", voice_id)
            style = getattr(Config, "AUDIO_STYLE", "default")
            base_rate = 180 if style == "krishna" else 200
            engine.setProperty("rate", int(base_rate * Config.AUDIO_SPEED))
            try:
                if style == "krishna":
                    engine.setProperty("pitch", 85)
            except Exception:
                # Not all pyttsx3 backends support pitch property.
                pass
            engine.save_to_file(text, filepath)
            engine.runAndWait()
            engine.stop()
            logger.debug(f"pyttsx3 audio created: {filepath}")
            return True
        except Exception as e:
            logger.error(f"pyttsx3 synthesis failed: {e}")
            return False

    def _choose_pyttsx3_voice(self, engine) -> Optional[str]:
        voices = engine.getProperty("voices") or []
        style = getattr(Config, "AUDIO_STYLE", "default")
        gender = Config.AUDIO_VOICE_GENDER.lower()

        if style == "krishna":
            for keyword in self.KRISHNA_VOICE_KEYWORDS:
                for voice in voices:
                    name = (voice.name or "").lower()
                    vid = (voice.id or "").lower()
                    if keyword in name or keyword in vid:
                        return voice.id

        # Generic gender-based fallback
        for voice in voices:
            name = (voice.name or "").lower()
            vid = (voice.id or "").lower()
            if gender in name or gender in vid:
                return voice.id

        return voices[0].id if voices else None

    def _synthesize_with_gtts(self, text: str, filepath: str) -> Optional[str]:
        try:
            if getattr(Config, "AUDIO_STYLE", "default") == "krishna":
                logger.warning(
                    "AUDIO_STYLE=krishna with gTTS may not sound male/deep. "
                    "Use AUDIO_TTS_ENGINE=pyttsx3 for better Krishna-like voice."
                )
            tts = gTTS(
                text=text,
                lang=Config.AUDIO_LANGUAGE,
                tld=getattr(Config, "AUDIO_TLD", "com"),
                slow=False if Config.AUDIO_SPEED >= 1.0 else True
            )
            temp_filepath = filepath.replace('.mp3', '_temp.mp3')
            tts.save(temp_filepath)
            import shutil
            shutil.move(temp_filepath, filepath)
            logger.debug(f"gTTS audio created: {filepath}")
            return filepath
        except Exception as e:
            logger.error(f"gTTS synthesis failed: {e}")
            return None
    
    def create_background_music_mix(self, narration_path: str, background_music_path: Optional[str] = None) -> Optional[str]:
        """
        Mix narration with background music (simplified for Python 3.14 compatibility)
        
        Args:
            narration_path: Path to narration audio
            background_music_path: Path to background music (optional)
            
        Returns:
            Path to mixed audio file or original narration path
        """
        logger.info("Background music mixing not available - using narration only")
        return narration_path
    
    def get_audio_info(self, audio_path: str) -> Dict:
        """
        Get basic information about an audio file
        
        Args:
            audio_path: Path to audio file
            
        Returns:
            Dictionary with basic audio information
        """
        try:
            if not os.path.exists(audio_path):
                return {}
            
            return {
                'file_size': os.path.getsize(audio_path),
                'format': os.path.splitext(audio_path)[1][1:].upper()
            }
            
        except Exception as e:
            logger.error(f"Error getting audio info: {str(e)}")
            return {}
    
    def cleanup_old_audio_files(self, days_to_keep: int = 7) -> bool:
        """
        Clean up old audio files to save disk space
        
        Args:
            days_to_keep: Number of days of files to keep
            
        Returns:
            True if cleanup successful
        """
        try:
            current_time = time.time()
            cutoff_time = current_time - (days_to_keep * 24 * 60 * 60)
            
            deleted_count = 0
            total_size_freed = 0
            
            for filename in os.listdir(self.audio_dir):
                filepath = os.path.join(self.audio_dir, filename)
                
                if os.path.isfile(filepath):
                    file_mtime = os.path.getmtime(filepath)
                    
                    if file_mtime < cutoff_time:
                        file_size = os.path.getsize(filepath)
                        os.remove(filepath)
                        deleted_count += 1
                        total_size_freed += file_size
                        logger.debug(f"Deleted old audio file: {filename}")
            
            if deleted_count > 0:
                logger.info(f"Cleaned up {deleted_count} old audio files, freed {total_size_freed/1024/1024:.1f} MB")
            
            return True
            
        except Exception as e:
            logger.error(f"Error cleaning up audio files: {str(e)}")
            return False

# Example usage and testing
if __name__ == "__main__":
    # Test the audio processor
    try:
        processor = AudioProcessor()
        
        # Test content
        test_content = {
            'title': 'Finding Peace in Modern Life',
            'topic': 'dealing with stress and anxiety',
            'verse_reference': 'Bhagavad Gita Chapter 2, Verse 47',
            'sanskrit_verse': 'कर्मण्येवाधिकारस्ते मा फलेषु कदाचन',
            'content': 'In our fast-paced world, stress and anxiety are common. The Bhagavad Gita teaches us how to find inner peace.',
            'practical_advice': 'Focus on your actions, not results. Practice mindfulness. Let go of attachment to outcomes.',
            'slides_needed': 2,
            'slide_breakdown': [
                'Modern life brings constant pressure and stress. We worry about outcomes we cannot control.',
                'The Gita teaches us to focus on our duty and effort, while surrendering the results to the divine.'
            ]
        }
        
        # Generate audio
        audio_path = processor.generate_audio_for_content(test_content)
        
        if audio_path:
            print(f"Generated audio: {audio_path}")
            
            # Get audio info
            info = processor.get_audio_info(audio_path)
            print(f"Audio info: {info}")
        else:
            print("Failed to generate audio")
            
    except Exception as e:
        print(f"Error testing audio processor: {e}")
