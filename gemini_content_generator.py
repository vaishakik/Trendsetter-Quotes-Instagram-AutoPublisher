import json
import random
import re
import time
import warnings
from typing import Any, Dict, List, Optional

from config import Config
from loguru import logger

# Gemini Python SDK:
# - Preferred: `google-genai` (new) => `from google import genai`
# - Legacy fallback: `google-generativeai` (deprecated) => lazy import in __init__
try:
    from google import genai as genai_new  # type: ignore
    from google.genai import types as genai_types  # type: ignore

    GENAI_NEW_AVAILABLE = True
except ImportError:
    genai_new = None  # type: ignore
    genai_types = None  # type: ignore
    GENAI_NEW_AVAILABLE = False


def _import_legacy_genai():
    # Import only when needed. The legacy package emits a FutureWarning on import.
    with warnings.catch_warnings():
        warnings.simplefilter("default")
        import google.generativeai as genai_legacy  # type: ignore

    return genai_legacy


class GeminiContentGenerator:
    """Generate carousel content using Google Gemini API."""

    STORY_ANGLE_POOL = [
        "a difficult conversation",
        "a conversation with a friend",
        "mistaking control for love",
        "ego vs vulnerability in conflict",
        "expectation vs acceptance",
        "attachment vs devotion",
        "silent reaction instead of argument",
        "pain becoming clarity",
        "fear of loss vs trust",
        "self-respect after heartbreak",
        "a public moment that triggers private pain",
        "a family expectation clash",
        "comparison after social media scrolling",
    ]
    PROMPT_SAMPLE_STORY_TITLES = {
        "late night spiral",
        "the breaking point",
        "a quiet realization",
        "one step today",
    }

    def __init__(self):
        # New SDK uses a Client; legacy uses a GenerativeModel.
        self.client = None
        self.model = None
        self.model_name = "gemini-2.5-flash"

        if not Config.GEMINI_API_KEY:
            logger.warning("GEMINI_API_KEY not set - will use fallback content")
            return

        try:
            if GENAI_NEW_AVAILABLE:
                # google-genai: https://github.com/googleapis/python-genai
                self.client = genai_new.Client(api_key=Config.GEMINI_API_KEY)  # type: ignore[attr-defined]
                logger.info("Gemini client initialized successfully (google-genai)")
            else:
                # google-generativeai (deprecated).
                genai_legacy = _import_legacy_genai()
                logger.warning(
                    "Using deprecated Gemini SDK `google-generativeai`. "
                    "Install `google-genai` to remove deprecation warnings."
                )
                genai_legacy.configure(api_key=Config.GEMINI_API_KEY)
                self.model = genai_legacy.GenerativeModel(self.model_name)
                logger.info("Gemini model initialized successfully (legacy SDK)")
        except Exception as e:
            logger.error(f"Failed to init Gemini: {e}")
            self.client = None
            self.model = None

    def generate_content(
        self,
        topic: Optional[str] = None,
        uniqueness_context: Optional[Dict[str, Any]] = None,
        attempt_index: int = 1,
        desired_slides: Optional[int] = None,
    ) -> Dict:
        """Generate carousel content for a topic, honoring configured style."""
        if not topic:
            topic = random.choice(Config.CONTENT_TOPICS)

        style = (Config.CONTENT_STYLE or "classic").strip().lower()
        logger.info(f"Generating content for: {topic} ({style})")

        if style == "story":
            return self._generate_story_content(topic, uniqueness_context, attempt_index, desired_slides)
        if style == "impact":
            logger.warning("CONTENT_STYLE=impact is deprecated, using story style")
            return self._generate_story_content(topic, uniqueness_context, attempt_index, desired_slides)
        return self._generate_classic_content(topic, uniqueness_context, attempt_index)

    def _generate_classic_content(
        self,
        topic: str,
        uniqueness_context: Optional[Dict[str, Any]] = None,
        attempt_index: int = 1,
    ) -> Dict:
        if not self.client and not self.model:
            return self._finalize_generated_content(self._get_fallback_content(topic), topic, "classic")

        try:
            prompt = Config.GEMINI_PROMPT_TEMPLATE.format(topic=topic)
            prompt += "\n\nIMPORTANT: Return ONLY valid JSON. No markdown, no backticks, no explanation."
            prompt += self._build_uniqueness_instructions(topic, uniqueness_context, attempt_index, style="classic")

            raw = ""
            if self.client:
                response = self.client.models.generate_content(model=self.model_name, contents=prompt)  # type: ignore[union-attr]
                raw = getattr(response, "text", "") or ""
            else:
                response = self.model.generate_content(prompt)  # type: ignore[union-attr]
                raw = getattr(response, "text", "") or ""
            logger.debug(f"Gemini response: {len(raw)} chars")

            content = self._parse_json(raw)

            if not all(k in content for k in ["slide1", "slide2", "slide3", "slide4"]):
                logger.error("Gemini response missing slides, using fallback")
                return self._finalize_generated_content(self._get_fallback_content(topic), topic, "classic")

            normalized = self._normalize_content(content, topic)
            return self._finalize_generated_content(normalized, topic, "classic")

        except Exception as e:
            logger.error(f"Gemini API error: {e}")
            return self._finalize_generated_content(self._get_fallback_content(topic), topic, "classic")

    def _generate_story_content(
        self,
        topic: str,
        uniqueness_context: Optional[Dict[str, Any]] = None,
        attempt_index: int = 1,
        desired_slides: Optional[int] = None,
    ) -> Dict:
        if not self.client and not self.model:
            fallback = self._normalize_story_content(self._get_story_fallback_content(topic), topic, desired_slides)
            return self._finalize_generated_content(fallback, topic, "story")

        dynamic_context = dict(uniqueness_context or {})
        for model_try in range(1, 4):
            try:
                prompt = Config.GEMINI_STORY_PROMPT_TEMPLATE.format(topic=topic)
                target = desired_slides if desired_slides is not None else int(getattr(Config, "SLIDES_COUNT", 0) or 0)
                if target and int(target) > 0:
                    target = max(1, min(int(target), 12))
                    prompt += f"\n\nCRITICAL: Return exactly {int(target)} slides in story_slides.\n"
                prompt += self._build_uniqueness_instructions(
                    topic,
                    dynamic_context,
                    attempt_index + model_try - 1,
                    style="story",
                )
                raw = ""
                if self.client:
                    response = self.client.models.generate_content(model=self.model_name, contents=prompt)  # type: ignore[union-attr]
                    raw = getattr(response, "text", "") or ""
                else:
                    response = self.model.generate_content(prompt)  # type: ignore[union-attr]
                    raw = getattr(response, "text", "") or ""

                content = self._parse_json(raw)
                normalized = self._normalize_story_content(content, topic, desired_slides)
                if self._is_sleep_biased_hook(normalized, topic):
                    logger.warning("Story output overused sleep/late-night hook; regenerating with different opening")
                    dynamic_context["avoid_sleep_hook"] = True
                    self._append_generated_to_context(dynamic_context, normalized)
                    continue
                if self._is_content_too_similar(normalized, dynamic_context):
                    logger.warning("Story output still too similar to recent posts; regenerating with stronger variation")
                    self._append_generated_to_context(dynamic_context, normalized)
                    continue
                return self._finalize_generated_content(normalized, topic, "story")
            except Exception as e:
                logger.error(f"Gemini API error (story style, try {model_try}): {e}")

        fallback = self._normalize_story_content(self._get_story_fallback_content(topic), topic, desired_slides)
        return self._finalize_generated_content(fallback, topic, "story")

    def _normalize_content(self, content: Dict, topic: str) -> Dict:
        """Normalize classic 4-slide response for downstream processors."""
        slide1 = content.get("slide1", {}) or {}
        slide2 = content.get("slide2", {}) or {}
        slide3 = content.get("slide3", {}) or {}
        slide4 = content.get("slide4", {}) or {}

        title = slide1.get("headline") or content.get("caption_hook") or content.get("topic_label") or topic

        verse_ref = content.get("shloka_ref") or slide2.get("shloka_ref") or ""

        breakdown: List[str] = []
        if slide1:
            parts = [slide1.get("headline", ""), slide1.get("subtext", ""), slide1.get("bridge", "")]
            breakdown.append(" ".join(p for p in parts if p))
        if slide2:
            parts = [slide2.get("translation", ""), slide2.get("context") or slide2.get("what_krishna_says", "")]
            breakdown.append(" ".join(p for p in parts if p))
        if slide3:
            points = slide3.get("points", []) or []
            body = " ".join(f"{pt.get('heading', '')}: {pt.get('body', '')}" for pt in points)
            parts = [slide3.get("title", ""), body]
            breakdown.append(" ".join(p for p in parts if p))
        if slide4:
            parts = [slide4.get("title", ""), slide4.get("action", ""), slide4.get("closing_quote", "")]
            breakdown.append(" ".join(p for p in parts if p))

        content["topic"] = topic
        content["title"] = title
        content["verse_reference"] = verse_ref
        content["slides_needed"] = 4
        if breakdown:
            content["slide_breakdown"] = breakdown
            content.setdefault("content", " ".join(breakdown))

        return content

    def _normalize_story_content(self, content: Dict, topic: str, desired_slides: Optional[int] = None) -> Dict:
        """Normalize story response into variable-length slides."""
        raw_slides = content.get("story_slides") or content.get("slides") or []
        normalized_slides: List[Dict[str, str]] = []

        target = desired_slides if desired_slides is not None else int(getattr(Config, "SLIDES_COUNT", 0) or 0)
        if target and target > 0:
            target = max(1, min(int(target), 12))
        else:
            target = 0

        for slide in raw_slides:
            title = ""
            text = ""
            if isinstance(slide, str):
                text = slide
            elif isinstance(slide, dict):
                title = slide.get("title") or slide.get("heading") or ""
                text = (
                    slide.get("text")
                    or slide.get("body")
                    or slide.get("content")
                    or slide.get("copy")
                    or ""
                )
                if isinstance(text, list):
                    text = " ".join(str(p) for p in text)

            title = self._clean_story_text(title)
            text = self._clean_story_text(text)
            if self._is_structural_story_title(title):
                title = self._derive_story_title(text)
            if title or text:
                normalized_slides.append({"title": title, "text": text})

        normalized_slides = self._enforce_story_flow(normalized_slides, content, topic, target=target)

        shloka_ref = self._clean_story_text(content.get("shloka_ref", ""))
        shloka_text = self._clean_story_text(content.get("shloka_text", ""))

        closing = self._clean_story_text(content.get("closing_statement", ""))
        if closing:
            # If the caller requested an exact slide count, never add an extra slide.
            # Instead, ensure the closing statement is present within the target budget.
            if target == 1:
                if not normalized_slides:
                    normalized_slides = [{"title": self._derive_story_title(closing), "text": closing}]
                else:
                    head = normalized_slides[0].get("text", "")
                    if closing not in head:
                        merged = f"{head} {closing}".strip() if head else closing
                        normalized_slides[0]["text"] = self._clean_story_text(merged)
            elif target and target > 1:
                if len(normalized_slides) < target:
                    if not normalized_slides or normalized_slides[-1].get("text") != closing:
                        normalized_slides.append({"title": self._derive_story_title(closing), "text": closing})
                else:
                    # Replace last slide to keep a clear ending.
                    normalized_slides[-1] = {"title": self._derive_story_title(closing), "text": closing}
            else:
                if not normalized_slides or normalized_slides[-1].get("text") != closing:
                    normalized_slides.append({"title": self._derive_story_title(closing), "text": closing})

        if not normalized_slides:
            fallback_text = self._clean_story_text(content.get("caption_hook") or content.get("topic_label") or topic)
            normalized_slides = [{"title": "", "text": fallback_text}]

        if target and target > 0:
            if len(normalized_slides) > target:
                normalized_slides = normalized_slides[:target]
            while len(normalized_slides) < target:
                filler = "Take one small action today. Then repeat tomorrow."
                normalized_slides.append({"title": self._derive_story_title(filler), "text": filler})

        breakdown: List[str] = []
        for slide in normalized_slides:
            title = slide.get("title", "")
            text = slide.get("text", "")
            parts = [p for p in [title, text] if p]
            if parts:
                breakdown.append(". ".join(parts))

        # Only mark a slide for a manuscript panel if a verse/reference is actually present.
        # This keeps hint overlays consistent for non-scripture, context-driven content.
        if (shloka_ref or shloka_text) and normalized_slides:
            include_index = min(3, len(normalized_slides) - 1)
            normalized_slides[include_index]["include_shloka"] = True

        content["story_slides"] = normalized_slides
        content["slide_breakdown"] = breakdown
        content["slides_needed"] = len(normalized_slides)
        content["title"] = content.get("story_title") or content.get("caption_hook") or content.get("topic_label") or topic
        content["verse_reference"] = (
            content.get("verse_reference")
            or content.get("shloka_ref")
            or ""
        )
        content["shloka_ref"] = shloka_ref or content.get("shloka_ref", "")
        content["shloka_text"] = shloka_text or content.get("shloka_text", "")
        if content.get("shloka_text"):
            content["sanskrit_verse"] = content.get("shloka_text")
        content["topic"] = topic
        if breakdown:
            content.setdefault("content", " ".join(breakdown))

        return content

    def _clean_story_text(self, text: str) -> str:
        return " ".join(str(text).replace("\n", " ").split()).strip()

    def _is_structural_story_title(self, title: str) -> bool:
        structural = {
            "hook",
            "story",
            "turning point",
            "gita lens",
            "action",
            "reflection",
            "setup",
            "conflict",
            "realization",
            "shift",
        }
        normalized = self._clean_story_text(title).lower().strip(":- ")
        return (
            normalized in structural
            or normalized in self.PROMPT_SAMPLE_STORY_TITLES
            or normalized.startswith("slide ")
        )

    def _derive_story_title(self, text: str) -> str:
        words = re.findall(r"[A-Za-z0-9']+", self._clean_story_text(text))
        if not words:
            return ""
        return " ".join(words[:4]).title()

    def _enforce_story_flow(
        self,
        slides: List[Dict[str, str]],
        content: Dict,
        topic: str,
        *,
        target: int = 0,
    ) -> List[Dict[str, str]]:
        """
        Guardrail for weak model output:
        - Ensure 4-6 readable story slides.
        - Rebuild from sentences when model returns too few/too vague slides.
        """
        cleaned = []
        for slide in slides:
            title = self._clean_story_text(slide.get("title", ""))
            text = self._clean_story_text(slide.get("text", ""))
            if title or text:
                cleaned.append({"title": title, "text": text})

        # If an exact target is requested, do not force the default 4-6 story flow.
        # We'll still rebuild if the model returns nothing.
        if target and target > 0:
            if cleaned:
                return cleaned
            source_parts: List[str] = []
            if content.get("caption_hook"):
                source_parts.append(str(content["caption_hook"]))
            if content.get("closing_statement"):
                source_parts.append(str(content["closing_statement"]))
            raw_text = " ".join(source_parts).strip()
            fallback = self._clean_story_text(raw_text or topic)
            return [{"title": self._derive_story_title(fallback), "text": fallback}]

        if len(cleaned) >= 4:
            return cleaned[:6]

        source_parts: List[str] = []
        if content.get("caption_hook"):
            source_parts.append(str(content["caption_hook"]))
        for slide in slides:
            source_parts.append(slide.get("title", ""))
            source_parts.append(slide.get("text", ""))
        if content.get("closing_statement"):
            source_parts.append(str(content["closing_statement"]))

        raw_text = " ".join(source_parts).strip()
        sentences = [
            self._clean_story_text(s)
            for s in re.split(r"(?<=[.!?])\s+", raw_text)
            if self._clean_story_text(s)
        ]

        if not sentences:
            sentences = [self._clean_story_text(content.get("caption_hook") or topic)]

        rebuilt: List[Dict[str, str]] = []
        for idx, sentence in enumerate(sentences[:6]):
            rebuilt.append({"title": self._derive_story_title(sentence), "text": sentence})

        while len(rebuilt) < 4:
            if len(rebuilt) == 1:
                sentence = "Then life tested that belief in a painful way."
                rebuilt.append({"title": self._derive_story_title(sentence), "text": sentence})
            elif len(rebuilt) == 2:
                sentence = "Act with clarity, not emotional attachment."
                rebuilt.append({"title": self._derive_story_title(sentence), "text": sentence})
            else:
                sentence = "Today, choose one response rooted in calm, not ego."
                rebuilt.append({"title": self._derive_story_title(sentence), "text": sentence})

        return rebuilt[:6]

    def _finalize_generated_content(self, content: Dict, topic: str, style_label: str) -> Dict:
        content["generated_at"] = time.time()
        content["generator_version"] = f"2.0_gemini_{style_label}"
        content.setdefault("topic", topic)
        content.setdefault("topic_label", topic)

        tags = content.get("hashtags") or []
        if not isinstance(tags, list):
            tags = [tags]

        normalized_tags: List[str] = []
        for tag in Config.HASHTAGS_BASE + tags:
            tag_str = str(tag).strip()
            if not tag_str:
                continue
            if not tag_str.startswith("#"):
                tag_str = f"#{tag_str.lstrip('#')}"
            if tag_str not in normalized_tags:
                normalized_tags.append(tag_str)

        content["hashtags"] = normalized_tags[:15]
        return content

    def _build_uniqueness_instructions(
        self,
        topic: str,
        uniqueness_context: Optional[Dict[str, Any]],
        attempt_index: int,
        style: str,
    ) -> str:
        context = uniqueness_context or {}
        recent_titles = [self._clean_story_text(x) for x in context.get("recent_titles", []) if x]
        recent_verses = [self._clean_story_text(x) for x in context.get("recent_verses", []) if x]
        recent_hooks = [self._clean_story_text(x) for x in context.get("recent_hooks", []) if x]
        attempted_titles = [self._clean_story_text(x) for x in context.get("attempted_titles", []) if x]
        attempted_verses = [self._clean_story_text(x) for x in context.get("attempted_verses", []) if x]
        previous_reason = self._clean_story_text(context.get("duplicate_reason", ""))

        angle = random.choice(self.STORY_ANGLE_POOL)
        banned_titles = (recent_titles + attempted_titles)[:12]
        banned_verses = (recent_verses + attempted_verses)[:12]
        banned_hooks = recent_hooks[:10]

        instructions = [
            "",
            "",
            "STRICT UNIQUENESS REQUIREMENTS:",
            f"- This is generation attempt #{attempt_index}.",
            f"- Use a fresh narrative angle focused on: {angle}.",
            "- Create substantially different wording, flow, and hook from recent posts.",
        ]
        if previous_reason:
            instructions.append(f"- Previous duplicate reason to avoid now: {previous_reason}.")
        if banned_titles:
            instructions.append("- NEVER reuse or closely paraphrase these recent titles:")
            for title in banned_titles:
                instructions.append(f"  * {title}")
        if banned_verses:
            instructions.append("- DO NOT use these verse references:")
            for verse in banned_verses:
                instructions.append(f"  * {verse}")
        if banned_hooks:
            instructions.append("- DO NOT reuse these opening hooks:")
            for hook in banned_hooks:
                instructions.append(f"  * {hook}")
        if style == "story":
            instructions.append("- Make the first slide a new curiosity line not used before.")
            if context.get("avoid_sleep_hook") or not self._topic_allows_sleep_hooks(topic):
                instructions.append(
                    "- IMPORTANT: Do NOT use sleep/late-night/2AM/bed/insomnia framing in first slide."
                )
        else:
            instructions.append("- Ensure slide1.headline is new and not semantically repeated.")

        return "\n".join(instructions)

    def _normalize_key(self, value: str) -> str:
        cleaned = self._clean_story_text(value).lower()
        return re.sub(r"[^a-z0-9]+", " ", cleaned).strip()

    def _is_content_too_similar(self, content: Dict, context: Dict[str, Any]) -> bool:
        title_key = self._normalize_key(content.get("title", ""))
        verse_key = self._normalize_key(content.get("verse_reference", "") or content.get("shloka_ref", ""))

        hook = ""
        story_slides = content.get("story_slides") or []
        if story_slides and isinstance(story_slides[0], dict):
            hook = story_slides[0].get("text", "")
        if not hook:
            hook = content.get("caption_hook", "")
        hook_key = self._normalize_key(hook)

        blocked_titles = {self._normalize_key(x) for x in context.get("recent_titles", []) + context.get("attempted_titles", []) if x}
        blocked_verses = {self._normalize_key(x) for x in context.get("recent_verses", []) + context.get("attempted_verses", []) if x}
        blocked_hooks = {self._normalize_key(x) for x in context.get("recent_hooks", []) if x}

        if title_key and title_key in blocked_titles:
            return True
        if verse_key and verse_key in blocked_verses:
            return True
        if hook_key and hook_key in blocked_hooks:
            return True
        return False

    def _append_generated_to_context(self, context: Dict[str, Any], generated: Dict[str, Any]) -> None:
        context.setdefault("attempted_titles", [])
        context.setdefault("attempted_verses", [])
        title = self._clean_story_text(generated.get("title", ""))
        verse = self._clean_story_text(generated.get("verse_reference", "") or generated.get("shloka_ref", ""))
        if title:
            context["attempted_titles"].append(title)
        if verse:
            context["attempted_verses"].append(verse)

    def _topic_allows_sleep_hooks(self, topic: str) -> bool:
        normalized = self._normalize_key(topic)
        sleep_tokens = {"sleep", "insomnia", "night", "2am", "anxiety at night"}
        return any(token in normalized for token in sleep_tokens)

    def _is_sleep_biased_hook(self, content: Dict[str, Any], topic: str) -> bool:
        if self._topic_allows_sleep_hooks(topic):
            return False
        hook_text = ""
        slides = content.get("story_slides") or []
        if slides and isinstance(slides[0], dict):
            hook_text = f"{slides[0].get('title', '')} {slides[0].get('text', '')}"
        if not hook_text:
            hook_text = content.get("caption_hook", "")
        normalized = self._normalize_key(hook_text)
        sleep_tokens = {
            "sleep",
            "late night",
            "night",
            "2am",
            "bed",
            "insomnia",
            "cant sleep",
            "cannot sleep",
        }
        return any(token in normalized for token in sleep_tokens)

    def _parse_json(self, raw: str) -> Dict:
        """Extract and parse JSON from Gemini response."""
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            lines = [l for l in lines if not l.strip().startswith("```")]
            cleaned = "\n".join(lines)
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                pass

        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(raw[start:end])
            except json.JSONDecodeError:
                pass

        raise ValueError(f"Could not parse JSON: {raw[:200]}...")

    def _get_fallback_content(self, topic: str) -> Dict:
        """Fallback content when API is unavailable."""
        logger.info("Using fallback content")

        fallback_contents = {
            "love and relationships": {
                "topic_label": "love and relationships",
                "shloka_ref": "",
                "hashtags": [
                    "#love",
                    "#relationships",
                    "#attachment",
                    "#letgo",
                    "#spirituality",
                    "#wisdom",
                    "#peace",
                    "#selflove",
                ],
                "caption_hook": "You think holding on is love. But what if letting go is the real answer?",
                "slide1": {
                    "type": "hook",
                    "headline": "Love is not clinging.",
                    "subtext": "We hold on so tight that we suffocate the people we love most.",
                    "bridge": "Letting go can be the most loving act.",
                },
                "slide2": {
                    "type": "shloka",
                    "shloka_ref": "",
                    "sanskrit": "",
                    "translation": "Attachment turns love into fear.",
                    "context": "",
                },
                "slide3": {
                    "type": "explanation",
                    "title": "Detach to love",
                    "points": [
                        {
                            "icon": "🌱",
                            "heading": "Let go",
                            "body": "Clinging will poison even the purest love.",
                        },
                        {
                            "icon": "🧘",
                            "heading": "Be steady",
                            "body": "Stand in your armor of values, not their behavior.",
                        },
                        {
                            "icon": "🕊️",
                            "heading": "Align",
                            "body": "Choose peace instead of performance.",
                        },
                    ],
                },
                "slide4": {
                    "type": "takeaway",
                    "title": "Action",
                    "action": "Commit to one act that proves love without expecting a return.",
                    "closing_quote": "Attachment is the thief of joy.",
                    "cta": "Save + follow for more",
                },
            }
        }

        return fallback_contents.get(topic, fallback_contents["love and relationships"])

    def _get_story_fallback_content(self, topic: str) -> Dict:
        """Fallback story content when API is unavailable."""
        logger.info("Using story-style fallback content")
        topic_l = topic.lower()
        if any(key in topic_l for key in ["love", "relationship", "heart", "break"]):
            slides = [
                {"title": "Love Or Control?", "text": "Riya said, 'I love him,' but she checked his last-seen every 5 minutes. What was that really?"},
                {"title": "The Panic", "text": "When he replied late, her chest tightened. Not because of love. Because she feared losing control."},
                {"title": "The Real Question", "text": "She asked herself: do I want connection, or certainty?"},
                {"title": "The Shift", "text": "Attachment creates fear. Love creates trust. The difference shows up in your behavior."},
                {"title": "Try This Today", "text": "Before texting in panic, pause for 10 breaths. Name the fear. Then choose one calm action."},
            ]
            caption_hook = "If your love creates panic, it might be fear, not love."
            closing = "Love gives space. Attachment demands control."
            shloka_ref = ""
            shloka_text = ""
        else:
            slides = [
                {"title": "2 AM Ceiling", "text": "At 2 AM, Aarav stared at the ceiling, replaying every mistake. He thought overthinking was responsibility."},
                {"title": "Heavy Morning", "text": "By morning, he was exhausted before the day even began. His mind was busy, but his life was stuck."},
                {"title": "The Mirror", "text": "A mentor told him: 'You are not confused. You are attached to every possible outcome.'"},
                {"title": "The Shift", "text": "Focus on the next action, not every possible outcome. Clarity comes from movement, not mental noise."},
                {"title": "One Step", "text": "Write one priority for today. Finish it fully before checking others' progress."},
            ]
            caption_hook = "Overthinking feels deep. Most times, it's just fear wearing a smart mask."
            closing = "Peace begins when attention returns to action."
            shloka_ref = ""
            shloka_text = ""

        return {
            "topic_label": topic,
            "story_title": "A short story carousel",
            "caption_hook": caption_hook,
            "shloka_ref": shloka_ref,
            "shloka_text": shloka_text,
            "story_slides": slides,
            "closing_statement": closing,
            "slides_needed": len(slides),
            "slide_breakdown": [f"{s['title']}. {s['text']}" for s in slides],
            "hashtags": ["#story", "#clarity", "#mindfulness", "#innerpeace"],
        }
