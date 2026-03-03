import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent

# Load environment variables from app-local .env file
load_dotenv(PROJECT_DIR / '.env')

class Config:
    """Configuration class for Instagram automation bot"""
    BASE_DIR = str(PROJECT_DIR)
    
    # Instagram Graph API configuration
    INSTAGRAM_ACCESS_TOKEN = os.getenv('INSTAGRAM_ACCESS_TOKEN', '')
    INSTAGRAM_BUSINESS_ACCOUNT_ID = os.getenv('INSTAGRAM_BUSINESS_ACCOUNT_ID', '')
    INSTAGRAM_GRAPH_API_VERSION = os.getenv('INSTAGRAM_GRAPH_API_VERSION', 'v22.0')
    # Public base URL that serves files from OUTPUT_DIR (required for Graph API image publishing)
    PUBLIC_IMAGE_BASE_URL = os.getenv('PUBLIC_IMAGE_BASE_URL', '')
    # Optional: Cloudinary hosting fallback
    CLOUDINARY_CLOUD_NAME = os.getenv('CLOUDINARY_CLOUD_NAME', '')
    CLOUDINARY_UPLOAD_PRESET = os.getenv('CLOUDINARY_UPLOAD_PRESET', '')  # unsigned preset
    CLOUDINARY_API_KEY = os.getenv('CLOUDINARY_API_KEY', '')
    CLOUDINARY_API_SECRET = os.getenv('CLOUDINARY_API_SECRET', '')
    CLOUDINARY_FOLDER = os.getenv('CLOUDINARY_FOLDER', 'autopublisher')
    # Audio configuration
    AUDIO_TTS_ENGINE = os.getenv('AUDIO_TTS_ENGINE', 'pyttsx3')  # pyttsx3 or gtts
    AUDIO_VOICE_GENDER = os.getenv('AUDIO_VOICE_GENDER', 'male')
    AUDIO_STYLE = os.getenv('AUDIO_STYLE', 'default').strip().lower()  # default, monk, krishna
    AUDIO_SPEED = float(os.getenv('AUDIO_SPEED', '1.0'))
    
    # Google Gemini API Configuration
    GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
    
    # Bot Configuration
    POSTS_PER_DAY = 3
    POST_TIMES = ['09:00', '15:00', '21:00']  # Times to post (24-hour format)
    REQUIRE_UPLOAD_APPROVAL = os.getenv('REQUIRE_UPLOAD_APPROVAL', 'False').strip().lower() in {'1', 'true', 'yes'}

    # Content generation controls
    # 0 = let the model decide (story style will typically produce 4-6 slides)
    SLIDES_COUNT = int(os.getenv("SLIDES_COUNT", "0") or 0)
    
    # Image Configuration
    IMAGE_SIZE = (1080, 1080)  # 1:1 aspect ratio for Instagram
    TEMPLATE_DIR = str(PROJECT_DIR / 'templates')
    OUTPUT_DIR = str(PROJECT_DIR / 'output')
    WATERMARK_OPACITY = 0.9  # More visible watermark
    
    # Instagram Quote Template Configuration (1080x1080)
    # Font sizes based on strict design rules
    FONT_SIZE_HOOK_DEFAULT = 100
    FONT_SIZE_HOOK_SMALL = 110    # < 60 characters
    FONT_SIZE_HOOK_MEDIUM = 95    # 60-120 characters  
    FONT_SIZE_HOOK_LARGE = 80     # 120-180 characters
    FONT_SIZE_SUPPORTING = 60
    #FONT_SIZE_HEADER = 42         # "GEETHA SIMPLIFIED"
    #FONT_SIZE_FOOTER = 34
    
    # Layout constraints
    MAX_LINES_TOTAL = 4
    SAFE_MARGIN_TOP_BOTTOM = 120
    TEXT_VERTICAL_SPACE = 0.7     # 70% of canvas
    MAX_LINE_WIDTH_PERCENT = 0.85  # 85% of image width (practical for large bold fonts)
    
    # Spacing
    HOOK_LINE_HEIGHT = 1.1
    SUPPORTING_LINE_HEIGHT = 1.25
    HEADER_LETTER_SPACING = 8
    
    # Audio Configuration
    AUDIO_LANGUAGE = os.getenv('AUDIO_LANGUAGE', 'en')
    GENERATE_AUDIO = os.getenv('GENERATE_AUDIO', 'False').strip().lower() in {'1', 'true', 'yes'}
    
    # Database Configuration
    DATABASE_PATH = str(PROJECT_DIR / 'quotes_database.db')
    
    # Content Configuration
    # Leave empty by default; generated content should provide its own hashtags.
    HASHTAGS_BASE = []
    
    CONTENT_TOPICS = [
        'career struggles',
        'self-doubt',
        'relationship issues',
        'work-life balance',
        'personal growth',
        'stress and anxiety',
        'heart breaks',
        'family conflicts',
        'finding purpose',
        'overcoming fear',
        'dealing with change',
        'building confidence',
        'mindfulness and presence',
        'letting go of attachments',
        'finding inner peace',
        'navigating uncertainty',
        'embracing impermanence',
        'cultivating compassion',
        'developing resilience',
        'managing anger',
        'balancing material and spiritual life',
        'selfless service and giving',
        'finding joy in simplicity',
        'overcoming procrastination',
        'building healthy habits'
    ]

    # Duplicate/uniqueness controls
    VERSE_COOLDOWN_DAYS = int(os.getenv('VERSE_COOLDOWN_DAYS', '30'))
    TOPIC_WINDOW_DAYS = int(os.getenv('TOPIC_WINDOW_DAYS', '7'))
    MAX_TOPIC_POSTS_PER_WINDOW = int(os.getenv('MAX_TOPIC_POSTS_PER_WINDOW', '2'))
    ENFORCE_TOPIC_WINDOW_LIMIT_SINGLE_TOPIC = (
        os.getenv('ENFORCE_TOPIC_WINDOW_LIMIT_SINGLE_TOPIC', 'False').strip().lower() in {'1', 'true', 'yes'}
    )
    UNIQUENESS_LOOKBACK_DAYS = int(os.getenv('UNIQUENESS_LOOKBACK_DAYS', '60'))
    UNIQUENESS_LOOKBACK_POSTS = int(os.getenv('UNIQUENESS_LOOKBACK_POSTS', '25'))
    
    # Gemini Prompt Template - 4 Slide Carousel Format
    GEMINI_PROMPT_TEMPLATE = """
You are a social content writer for Instagram carousels.

Generate a 4-slide carousel post based on this user-provided context:
Context: "{topic}"

CRITICAL: ALL text must be SHORT. These slides use very large fonts (30-96px).
Every extra word makes it unreadable. Be punchy, not verbose.

Return ONLY valid JSON, no markdown, no backticks:
{{
  "topic_label": "{topic}",
  "shloka_ref": "OPTIONAL (only if context explicitly asks for a verse/reference); otherwise empty string",
  "hashtags": ["tag1","tag2","tag3","tag4","tag5","tag6","tag7","tag8","tag9","tag10"],
  "caption_hook": "Emotional opening line for Instagram caption",

  "slide1": {{
    "type": "hook",
    "headline": "STRICT MAX 7 WORDS - punchy relatable statement or question",
    "subtext": "STRICT MAX 20 WORDS - the modern pain point, 1 sentence",
    "bridge": "STRICT MAX 15 WORDS - one-line tease of what Geetha says"
  }},

  "slide2": {{
    "type": "reference",
    "shloka_ref": "OPTIONAL (only if context explicitly asks for a verse/reference); otherwise empty string",
    "sanskrit": "OPTIONAL: Leave empty unless you're providing a verse/reference",
    "translation": "STRICT MAX 18 WORDS - plain English",
    "context": "STRICT MAX 45 WORDS - short explanation (leave empty if no verse/reference)"
  }},

  "slide3": {{
    "type": "explanation",
    "title": "STRICT MAX 5 WORDS",
    "points": [
      {{"icon": "emoji", "heading": "STRICT MAX 4 WORDS", "body": "STRICT MAX 18 WORDS - 1 sentence"}},
      {{"icon": "emoji", "heading": "STRICT MAX 4 WORDS", "body": "STRICT MAX 18 WORDS - 1 sentence"}},
      {{"icon": "emoji", "heading": "STRICT MAX 4 WORDS", "body": "STRICT MAX 18 WORDS - 1 sentence"}}
    ]
  }},

  "slide4": {{
    "type": "takeaway",
    "title": "STRICT MAX 4 WORDS",
    "action": "STRICT MAX 30 WORDS - one concrete action starting today",
    "closing_quote": "STRICT MAX 12 WORDS - poetic, memorable, final line",
    "cta": "Save this + follow for more"
  }}
}}
"""

    # Gemini Prompt Template - Story style (high-retention narrative, variable slides)
    GEMINI_STORY_PROMPT_TEMPLATE = """
You are a social storyteller for Instagram carousels.
Generate a short, high-retention carousel story based on this user-provided context:
Context: "{topic}"

Write in simple, emotional, conversational English that modern Instagram users instantly understand.
Goal: each slide must make the user want to read the next slide.

Rules:
- 1 to 12 slides total (default is usually 4 to 6 unless overridden).
- Use this exact flow:
  1) Hook with curiosity + open loop
  2) Short relatable moment/story tension
  3) Emotional turning point
  4) Key insight explained in plain words
  5) Practical takeaway (and optional 6th reflection slide)
- Keep each slide easy to read: max 2 short sentences.
- Do NOT use generic titles like "Hook", "Story", "Action", "Reflection".
- Do NOT copy example titles like "Late Night Spiral", "The Breaking Point", "A Quiet Realization", "One Step Today".
- Every slide title must be contextual and natural (2-5 words), or leave title empty.
- Avoid heavy jargon. If using a special term, explain simply in a few words.
- Avoid generic motivational fluff. Be specific and human. Stay faithful to the context.
- Keep tone humble, reflective, and thought-provoking.

Return ONLY valid JSON (no markdown, no backticks):
{{
  "topic_label": "{topic}",
  "caption_hook": "One-line hook for caption",
  "story_title": "Short title for the story",
  "shloka_ref": "OPTIONAL (only if context explicitly asks for a verse/reference); otherwise empty string",
  "shloka_text": "OPTIONAL (only if context explicitly asks for a verse/reference); otherwise empty string",
  "shloka_meaning": "OPTIONAL: Plain English meaning in 1 short sentence (empty if no reference)",
  "story_slides": [
    {{"title": "Late Night Spiral", "text": "Curiosity line that opens loop"}},
    {{"title": "The Breaking Point", "text": "Relatable tension, 1-2 short sentences"}},
    {{"title": "A Quiet Realization", "text": "Turning point, 1-2 short sentences"}},
    {{"title": "The Shift", "text": "Simple explanation of the key insight (mention reference only if provided)"}},
    {{"title": "One Step Today", "text": "Concrete action users can do today"}}
  ],
  "closing_statement": "One-line closing reflection",
  "hashtags": ["tag1","tag2","tag3","tag4","tag5","tag6","tag7","tag8","tag9","tag10"]
}}
"""

    CONTENT_STYLE = os.getenv('CONTENT_STYLE', 'story').strip().lower()

# Create directories if they don't exist
def setup_directories():
    """Create necessary directories for the application"""
    import os
    
    directories = [
        Config.TEMPLATE_DIR,
        Config.OUTPUT_DIR,
        str(PROJECT_DIR / 'logs'),
        str(PROJECT_DIR / 'audio'),
        str(PROJECT_DIR / 'manual_posts'),
    ]
    
    for directory in directories:
        os.makedirs(directory, exist_ok=True)

# Validation function
def validate_config():
    """Validate that all required configuration is present"""
    required_vars = [
        'GEMINI_API_KEY',
        'INSTAGRAM_ACCESS_TOKEN',
        'INSTAGRAM_BUSINESS_ACCOUNT_ID',
    ]
    
    missing_vars = []
    for var in required_vars:
        if not getattr(Config, var):
            missing_vars.append(var)

    has_public_base = bool(Config.PUBLIC_IMAGE_BASE_URL)
    has_cloudinary_unsigned = bool(Config.CLOUDINARY_CLOUD_NAME and Config.CLOUDINARY_UPLOAD_PRESET)
    has_cloudinary_signed = bool(
        Config.CLOUDINARY_CLOUD_NAME and Config.CLOUDINARY_API_KEY and Config.CLOUDINARY_API_SECRET
    )

    if not (has_public_base or has_cloudinary_unsigned or has_cloudinary_signed):
        missing_vars.append(
            "PUBLIC_IMAGE_BASE_URL or Cloudinary config "
            "(CLOUDINARY_CLOUD_NAME + CLOUDINARY_UPLOAD_PRESET or API_KEY/API_SECRET)"
        )

    if missing_vars:
        raise ValueError(f"Missing required configuration variables: {', '.join(missing_vars)}")
    
    return True
