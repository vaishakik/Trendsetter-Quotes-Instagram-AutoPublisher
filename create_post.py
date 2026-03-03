#!/usr/bin/env python3
"""
Standalone script: Call Gemini API -> Generate carousel images
No Instagram posting. Just content generation + image creation.

Usage:
    python create_post.py                          # Random topic
    python create_post.py "love and relationships"  # Specific topic
    python create_post.py --all                     # All 3 daily posts
"""

import sys
import os
import json
import random
from datetime import datetime
from gemini_content_generator import GeminiContentGenerator
from image_processor import ImageProcessor
from config import Config

def create_single_post(topic=None):
    """Generate content via Gemini and create carousel images for one post."""
    
    generator = GeminiContentGenerator()
    processor = ImageProcessor()
    
    if not topic:
        topic = random.choice(Config.CONTENT_TOPICS)
    
    print(f"\n{'='*60}")
    print(f"  Topic: {topic}")
    print(f"  Time:  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}\n")
    
    # Step 1: Generate content
    print("[1/2] Generating content via Gemini...")
    desired_slides = int(getattr(Config, "SLIDES_COUNT", 0) or 0)
    content = generator.generate_content(topic, desired_slides=desired_slides if desired_slides > 0 else None)
    
    # Show what was generated
    print(f"  Caption: {content.get('caption_hook', 'N/A')}")
    print(f"  Reference:  {content.get('shloka_ref', 'N/A')}")
    print(f"  Hashtags: {len(content.get('hashtags', []))} tags")
    print()
    
    # Step 2: Create images (style-aware: classic or story)
    print("[2/2] Creating carousel images...")
    images = processor.create_post_images(content)
    
    print()
    for i, path in enumerate(images, 1):
        print(f"  Slide {i}: {path}")
    
    print(f"\n  Done! {len(images)} slides saved to {Config.OUTPUT_DIR}/")
    
    # Save caption + hashtags to a text file alongside images
    caption_file = os.path.join(Config.OUTPUT_DIR, f"caption_{int(datetime.now().timestamp())}.txt")
    with open(caption_file, 'w') as f:
        f.write(f"{content.get('caption_hook', '')}\n\n")
        f.write(f".\n.\n.\n\n")
        f.write(' '.join(content.get('hashtags', [])))
    print(f"  Caption: {caption_file}")
    
    return images, content


def create_daily_posts():
    """Generate all 3 daily posts with different topics."""
    topics = random.sample(Config.CONTENT_TOPICS, min(3, len(Config.CONTENT_TOPICS)))
    
    print(f"\nGenerating {len(topics)} daily posts...")
    
    all_images = []
    for i, topic in enumerate(topics, 1):
        print(f"\n--- Post {i}/3 ---")
        images, _ = create_single_post(topic)
        all_images.extend(images)
    
    print(f"\n{'='*60}")
    print(f"  All done! {len(all_images)} total slides created.")
    print(f"{'='*60}")


if __name__ == "__main__":
    # Clean old output
    os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
    for f in os.listdir(Config.OUTPUT_DIR):
        if f.endswith('.png') or f.endswith('.txt'):
            os.remove(os.path.join(Config.OUTPUT_DIR, f))
    
    if len(sys.argv) > 1:
        if sys.argv[1] == '--all':
            create_daily_posts()
        else:
            create_single_post(sys.argv[1])
    else:
        create_single_post()
