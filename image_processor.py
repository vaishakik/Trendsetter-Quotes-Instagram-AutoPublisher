import os
import time
from PIL import Image, ImageDraw, ImageFont
from typing import Any, Dict, List, Optional, Set, Tuple
from config import Config
from loguru import logger


class ImageProcessor:
    """Create professional Instagram carousel images."""

    # ── Colors ───────────────────────────────────────────────────────
    WHITE = (255, 255, 255)
    GOLD = (245, 210, 122)
    LIGHT_GOLD = (255, 223, 140)
    SOFT_WHITE = (220, 220, 225)

    def __init__(self):
        self.w = Config.IMAGE_SIZE[0]
        self.h = Config.IMAGE_SIZE[1]
        self.max_tw = int(self.w * 0.80)   # 80% width for text
        self._m = Image.new('RGB', (1, 1))
        self._md = ImageDraw.Draw(self._m)
        # Template safe zones (header ends ~150, footer starts ~840)
        self.content_top = 160
        self.content_bottom = 830
        self._setup_fonts()
        logger.info("Image processor initialized")

    # ── Fonts ────────────────────────────────────────────────────────

    def _setup_fonts(self):
        """Load Montserrat fonts at various sizes"""
        base = os.path.join(Config.BASE_DIR, 'fonts')
        eb = os.path.join(base, 'Montserrat-ExtraBold.ttf')
        bd = os.path.join(base, 'Montserrat-Bold.ttf')
        sb = os.path.join(base, 'Montserrat-SemiBold.ttf')
        md = os.path.join(base, 'Montserrat-Medium.ttf')
        self._font_paths = {'eb': eb, 'bd': bd, 'sb': sb, 'md': md}

        self.f = {
            'h1': self._lf(eb, 70),    # Main headlines
            'h2': self._lf(eb, 60),    # Section titles
            'h3': self._lf(bd, 50),    # Sub-headlines
            'b1': self._lf(sb, 50),    # Primary body
            'b2': self._lf(md, 40),    # Secondary body
            'b3': self._lf(md, 40),    # Small text
            'cap': self._lf(md, 30),   # Captions / CTA
        }

    def _lf(self, path: str, size: int):
        """Load font from path with fallbacks"""
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
        # Fallback chain
        for fb in [
            '/System/Library/Fonts/Supplemental/Arial Bold.ttf',
            '/System/Library/Fonts/Supplemental/Arial.ttf',
            '/System/Library/Fonts/SFNS.ttf',
        ]:
            if os.path.exists(fb):
                return ImageFont.truetype(fb, size)
        return ImageFont.load_default()

    def _mf(self, size: int):
        """Load medium font with dynamic size."""
        return self._lf(self._font_paths['md'], size)

    # ── Text Helpers ─────────────────────────────────────────────────

    def _tw(self, text: str, font) -> Tuple[int, int]:
        """Measure text width and height"""
        bb = self._md.textbbox((0, 0), text, font=font)
        return bb[2] - bb[0], bb[3] - bb[1]

    def _wrap(self, text: str, font, max_w: int) -> List[str]:
        """Pixel-accurate word wrapping"""
        words, lines, cur = text.split(), [], ""
        for word in words:
            t = f"{cur} {word}".strip() if cur else word
            if self._tw(t, font)[0] <= max_w:
                cur = t
            else:
                if cur: lines.append(cur)
                cur = word
        if cur: lines.append(cur)
        return lines

    def _center(self, draw, text, y, font, color, max_w=None, spacing=1.4) -> int:
        """Draw centered wrapped text. Returns y after block."""
        mw = max_w or self.max_tw
        for line in self._wrap(text, font, mw):
            w, h = self._tw(line, font)
            draw.text(((self.w - w) // 2, y), line, font=font, fill=color)
            y += int(h * spacing)
        return y

    def _left(self, draw, text, x, y, font, color, max_w, spacing=1.4) -> int:
        """Draw left-aligned wrapped text. Returns y after block."""
        for line in self._wrap(text, font, max_w):
            _, h = self._tw(line, font)
            draw.text((x, y), line, font=font, fill=color)
            y += int(h * spacing)
        return y

    def _fit_centered_text_block(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        start_y: int,
        max_bottom: int,
        *,
        preferred_sizes: Tuple[int, ...] = (50, 46, 42, 38, 34, 30),
        color: Tuple[int, int, int] = (255, 255, 255),
        spacing: float = 1.35,
    ) -> int:
        """
        Draw centered wrapped text constrained by vertical bounds.
        Shrinks font first; if still overflowing, truncates final line with ellipsis.
        Returns y after rendered text.
        """
        content = " ".join(str(text).replace("\n", " ").split()).strip()
        if not content:
            return start_y

        max_w = self.max_tw
        for size in preferred_sizes:
            font = self._mf(size)
            lines = self._wrap(content, font, max_w)
            line_h = int(self._tw("Ag", font)[1] * spacing)
            required_h = len(lines) * line_h
            if start_y + required_h <= max_bottom:
                y = start_y
                for line in lines:
                    w, _ = self._tw(line, font)
                    draw.text(((self.w - w) // 2, y), line, font=font, fill=color)
                    y += line_h
                return y

        # Last fallback: smallest font with clipped lines.
        font = self._mf(preferred_sizes[-1])
        lines = self._wrap(content, font, max_w)
        line_h = int(self._tw("Ag", font)[1] * spacing)
        max_lines = max(1, (max_bottom - start_y) // max(1, line_h))
        visible = lines[:max_lines]
        if lines and len(visible) < len(lines):
            last = visible[-1].rstrip(". ")
            clipped = f"{last}..."
            while self._tw(clipped, font)[0] > max_w and len(last) > 5:
                last = last[:-1].rstrip()
                clipped = f"{last}..."
            visible[-1] = clipped

        y = start_y
        for line in visible:
            w, _ = self._tw(line, font)
            draw.text(((self.w - w) // 2, y), line, font=font, fill=color)
            y += line_h
        return y

    def _draw_manuscript_panel(self, img: Image.Image, y: int, shloka_ref: str, shloka_text: str) -> int:
        """
        Draw an ancient-manuscript style panel and render chapter/verse + shloka on it.
        Returns the y-position after the panel.
        """
        draw = ImageDraw.Draw(img)
        panel_text_w = int(self.w * 0.68)
        ref_text = f"Reference: {shloka_ref}".strip() if shloka_ref else ""
        pad_x = 30
        pad_y = 22
        available_h = max(120, (self.content_bottom - 12) - y)
        gap = 8

        ref_font = self.f['cap']
        shloka_font = self.f['b3']
        ref_lines: List[str] = self._wrap(ref_text, ref_font, panel_text_w) if ref_text else []
        shloka_lines: List[str] = self._wrap(shloka_text, shloka_font, panel_text_w) if shloka_text else []

        # Try progressively smaller fonts so long shlokas fit in manuscript panel.
        fit_found = False
        for ref_size in (30, 28, 26, 24, 22):
            test_ref_font = self._mf(ref_size)
            test_ref_lines = self._wrap(ref_text, test_ref_font, panel_text_w) if ref_text else []
            for shloka_size in (40, 36, 34, 32, 30, 28, 26, 24):
                test_shloka_font = self._mf(shloka_size)
                test_shloka_lines = self._wrap(shloka_text, test_shloka_font, panel_text_w) if shloka_text else []
                ref_h = int(self._tw("Ag", test_ref_font)[1] * 1.2)
                shloka_h = int(self._tw("Ag", test_shloka_font)[1] * 1.3)
                used_h = len(test_ref_lines) * ref_h
                if test_ref_lines and test_shloka_lines:
                    used_h += gap
                used_h += len(test_shloka_lines) * shloka_h
                needed_h = used_h + (pad_y * 2)
                if needed_h <= available_h:
                    ref_font = test_ref_font
                    shloka_font = test_shloka_font
                    ref_lines = test_ref_lines
                    shloka_lines = test_shloka_lines
                    fit_found = True
                    break
            if fit_found:
                break

        ref_h = int(self._tw("Ag", ref_font)[1] * 1.2)
        shloka_h = int(self._tw("Ag", shloka_font)[1] * 1.3)

        # If still too long, clip shloka lines safely with ellipsis.
        max_text_h = max(0, available_h - (pad_y * 2))
        used_h = len(ref_lines) * ref_h
        if ref_lines and shloka_lines:
            used_h += gap
        visible_shloka: List[str] = []
        for line in shloka_lines:
            if used_h + shloka_h > max_text_h:
                break
            visible_shloka.append(line)
            used_h += shloka_h
        if not visible_shloka and shloka_lines and max_text_h >= shloka_h:
            visible_shloka = [shloka_lines[0]]
            used_h = len(ref_lines) * ref_h + (gap if (ref_lines and shloka_lines) else 0) + shloka_h
        if len(visible_shloka) < len(shloka_lines) and visible_shloka:
            last = visible_shloka[-1].rstrip(". ")
            ellipsis_line = f"{last}..."
            while self._tw(ellipsis_line, shloka_font)[0] > panel_text_w and len(last) > 5:
                last = last[:-1].rstrip()
                ellipsis_line = f"{last}..."
            visible_shloka[-1] = ellipsis_line

        panel_w = panel_text_w + (pad_x * 2)
        panel_h = max(90, used_h + (pad_y * 2))
        x1 = (self.w - panel_w) // 2
        y1 = y
        x2 = x1 + panel_w
        y2 = min(self.content_bottom - 12, y1 + panel_h)

        # Parchment base and worn edges.
        draw.rounded_rectangle(
            [x1, y1, x2, y2],
            radius=26,
            fill=(226, 204, 164),
            outline=(140, 95, 54),
            width=3,
        )
        draw.rounded_rectangle(
            [x1 + 8, y1 + 8, x2 - 8, y2 - 8],
            radius=20,
            outline=(176, 132, 88),
            width=1,
        )

        # Subtle paper texture lines.
        for ty in range(y1 + 18, y2 - 18, 18):
            draw.line([(x1 + 18, ty), (x2 - 18, ty)], fill=(235, 220, 190), width=1)
        for tx in range(x1 + 24, x2 - 24, 30):
            draw.line([(tx, y1 + 16), (tx + 8, y2 - 16)], fill=(214, 189, 150), width=1)

        # Render text on parchment.
        text_y = y1 + pad_y
        for line in ref_lines:
            w, _ = self._tw(line, ref_font)
            draw.text(((self.w - w) // 2, text_y), line, font=ref_font, fill=(88, 56, 34))
            text_y += ref_h
        if ref_lines and visible_shloka:
            text_y += gap
        for line in visible_shloka:
            w, _ = self._tw(line, shloka_font)
            draw.text(((self.w - w) // 2, text_y), line, font=shloka_font, fill=(70, 43, 25))
            text_y += shloka_h

        return y2

    # ── Template ─────────────────────────────────────────────────────

    def _bg(self) -> Image.Image:
        p = os.path.join(Config.TEMPLATE_DIR, '1.jpeg')
        if os.path.exists(p):
            return Image.open(p).copy().resize((self.w, self.h), Image.Resampling.LANCZOS)
        return Image.new('RGB', (self.w, self.h), (35, 15, 55))

    def _save(self, img, n) -> str:
        os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
        p = os.path.join(Config.OUTPUT_DIR, f"slide_{n}_{int(time.time())}.png")
        img.save(p, 'PNG', quality=95)
        logger.debug(f"Saved: {p}")
        return p

    def _annotate_slide_hint(self, path: str, hint_text: str) -> None:
        """Overlay a small CTA hint like 'Swipe ->' on an existing slide image."""
        if not hint_text:
            return
        try:
            with Image.open(path) as img:
                canvas = img.convert("RGB")
                draw = ImageDraw.Draw(canvas)
                font = self.f['b2']
                w, h = self._tw(hint_text, font)
                x = max(24, (self.w - w) // 2)
                # Place CTA above template footer band (footer starts around y~840).
                y = max(24, self.content_bottom - h - 8)
                draw.text((x + 2, y + 2), hint_text, font=font, fill=(0, 0, 0))
                draw.text((x, y), hint_text, font=font, fill=self.LIGHT_GOLD)
                canvas.save(path, 'PNG', quality=95)
        except Exception as e:
            logger.warning(f"Failed to annotate slide hint on {path}: {e}")

    def _short_hint(self, text: str, max_words: int = 4) -> str:
        cleaned = " ".join(str(text).replace("\n", " ").split()).strip()
        if not cleaned:
            return ""
        words = cleaned.split()
        if len(words) <= max_words:
            return cleaned
        return " ".join(words[:max_words]) + "..."

    def _apply_slide_hints(
        self,
        paths: List[str],
        hints: List[str],
        final_hint: str,
        skip_indices: Optional[Set[int]] = None,
    ) -> None:
        """Apply per-slide prompts; if missing, fallback to generic next/final hints."""
        total = len(paths)
        if total <= 0:
            return
        skip = skip_indices or set()
        for idx, path in enumerate(paths):
            if idx in skip:
                continue
            if idx < len(hints) and hints[idx]:
                hint = hints[idx]
            else:
                hint = "Next ->" if idx < total - 1 else final_hint
            self._annotate_slide_hint(path, hint)

    def _build_classic_hints(self, content: Dict, total: int) -> List[str]:
        hints = [""] * total
        if total <= 0:
            return hints

        slide2 = content.get("slide2", {}) or {}
        slide3 = content.get("slide3", {}) or {}
        slide4 = content.get("slide4", {}) or {}

        next_for_1 = (
            slide2.get("translation")
            or slide2.get("shloka_ref")
            or "Key insight"
        )
        next_for_2 = (
            slide3.get("title")
            or (slide3.get("points", [{}])[0] or {}).get("heading")
            or "Practical clarity"
        )
        next_for_3 = (
            slide4.get("title")
            or slide4.get("closing_quote")
            or "Action step"
        )

        if total > 1:
            hints[0] = f"Next: {self._short_hint(next_for_1)}"
        if total > 2:
            hints[1] = f"Next: {self._short_hint(next_for_2)}"
        if total > 3:
            hints[2] = f"Next: {self._short_hint(next_for_3)}"
        return hints

    def _build_story_hints(self, slides: List[Any]) -> List[str]:
        hints = [""] * len(slides)
        for idx in range(len(slides) - 1):
            nxt = slides[idx + 1]
            title = ""
            text = ""
            if isinstance(nxt, dict):
                title = nxt.get("title", "")
                text = nxt.get("text", "")
            elif isinstance(nxt, str):
                text = nxt
            hook = self._short_hint(title or text)
            if hook:
                hints[idx] = f"Next: {hook}"
        return hints

    def create_template_images(self):
        """
        Backwards-compatible no-op.
        Older code expects this to prepare templates; in the current
        design we use a static background at templates/1.jpeg.
        """
        logger.info("create_template_images() called - using existing template 'templates/1.jpeg'")

    # ── Slide 1: Hook ────────────────────────────────────────────────

    def _slide1(self, d: Dict) -> str:
        img = self._bg()
        draw = ImageDraw.Draw(img)

        # Vertically center content in safe zone
        y = self.content_top + 60
        y = self._center(draw, d.get('headline', ''), y, self.f['h1'], self.WHITE, spacing=1.18)
        y += 45
        y = self._center(draw, d.get('subtext', ''), y, self.f['b1'], self.SOFT_WHITE, spacing=1.45)
        y += 35
        if y < self.content_bottom - 60:
            self._center(draw, d.get('bridge', ''), y, self.f['b2'], self.GOLD, spacing=1.45)

        return self._save(img, 1)

    # ── Slide 2: Shloka ─────────────────────────────────────────────

    def _slide2(self, d: Dict) -> str:
        img = self._bg()
        draw = ImageDraw.Draw(img)

        y = self.content_top + 40
        # Reference label
        y = self._center(draw, d.get('shloka_ref', ''), y, self.f['cap'], self.GOLD)
        y += 20
        # Sanskrit - smaller to save space
        y = self._center(draw, d.get('sanskrit', ''), y, self.f['b2'], self.LIGHT_GOLD, spacing=1.4)
        y += 30
        # Translation - the hero text
        y = self._center(draw, d.get('translation', ''), y, self.f['h3'], self.WHITE, spacing=1.22)
        y += 35
        # Context - only if it fits
        if y < self.content_bottom - 100:
            remaining = self.content_bottom - y - 20
            context_text = d.get('context', '') or d.get('what_krishna_says', '')
            self._center(draw, context_text, y, self.f['b3'], self.SOFT_WHITE, spacing=1.45)

        return self._save(img, 2)

    # ── Slide 3: Explanation ─────────────────────────────────────────

    def _slide3(self, d: Dict) -> str:
        img = self._bg()
        draw = ImageDraw.Draw(img)

        y = self.content_top + 50
        y = self._center(draw, d.get('title', ''), y, self.f['h2'], self.WHITE, spacing=1.18)
        y += 45

        lx = 110       # left margin for bullets
        tx = 155       # text start after bullet
        pw = self.w - tx - 80  # max width for point text

        for pt in d.get('points', [])[:3]:
            if y > self.content_bottom - 60:
                break
            # Gold dash
            draw.text((lx, y), "-", font=self.f['b1'], fill=self.GOLD)
            # Heading
            _, hh = self._tw(pt.get('heading', ''), self.f['b1'])
            draw.text((tx, y), pt.get('heading', ''), font=self.f['b1'], fill=self.GOLD)
            y += hh + 8
            # Body
            y = self._left(draw, pt.get('body', ''), tx, y, self.f['b3'], self.SOFT_WHITE, pw, spacing=1.4)
            y += 28

        return self._save(img, 3)

    # ── Slide 4: Takeaway ────────────────────────────────────────────

    def _slide4(self, d: Dict) -> str:
        img = self._bg()
        draw = ImageDraw.Draw(img)

        y = self.content_top + 60
        y = self._center(draw, d.get('title', ''), y, self.f['h2'], self.GOLD, spacing=1.18)
        y += 40
        y = self._center(draw, d.get('action', ''), y, self.f['b1'], self.WHITE, spacing=1.45)
        y += 45
        if y < self.content_bottom - 120:
            y = self._center(draw, d.get('closing_quote', ''), y, self.f['h3'], self.SOFT_WHITE, spacing=1.25)
            y += 35
        if y < self.content_bottom - 50:
            self._center(draw, d.get('cta', ''), y, self.f['cap'], self.GOLD, spacing=1.4)

        return self._save(img, 4)

    # ── Public API ───────────────────────────────────────────────────

    def create_carousel(self, content: Dict) -> List[str]:
        logger.info(f"Creating carousel: {content.get('topic_label', '?')}")
        paths = [
            self._slide1(content.get('slide1', {})),
            self._slide2(content.get('slide2', {})),
            self._slide3(content.get('slide3', {})),
            self._slide4(content.get('slide4', {})),
        ]
        self._apply_slide_hints(paths, self._build_classic_hints(content, len(paths)), final_hint="Save this post")
        logger.info(f"Done: {len(paths)} slides")
        return paths

    def create_post_images(self, content: Dict) -> List[str]:
        if Config.CONTENT_STYLE == 'story':
            return self.create_story_carousel(content)
        return self.create_carousel(content)

    def create_story_carousel(self, content: Dict) -> List[str]:
        slides = content.get('story_slides') or []
        if not slides:
            logger.warning("Story style requested but no story_slides provided; falling back to classic carousel")
            return self.create_carousel(content)

        shloka_ref = (
            content.get('verse_reference')
            or content.get('shloka_ref')
            or ''
        )
        shloka_text = (
            content.get('sanskrit_verse')
            or content.get('shloka_text')
            or ''
        )

        paths = []
        for idx, slide in enumerate(slides, start=1):
            paths.append(self._story_slide(slide, idx, shloka_ref=shloka_ref, shloka_text=shloka_text))

        shloka_panel_indices: Set[int] = set()
        for idx, slide in enumerate(slides):
            if isinstance(slide, dict) and slide.get('include_shloka'):
                shloka_panel_indices.add(idx)

        self._apply_slide_hints(
            paths,
            self._build_story_hints(slides),
            final_hint="Share this story",
            skip_indices=shloka_panel_indices,
        )
        logger.info(f"Created {len(paths)} story slides")
        return paths

    def _story_slide(self, slide_data: Any, index: int, shloka_ref: str = "", shloka_text: str = "") -> str:
        title = ''
        text = ''
        include_shloka = False
        if isinstance(slide_data, str):
            text = slide_data
        elif isinstance(slide_data, dict):
            title = slide_data.get('title', '')
            text = slide_data.get('text', '')
            include_shloka = bool(slide_data.get('include_shloka'))

        img = self._bg()
        draw = ImageDraw.Draw(img)

        y = self.content_top + 70
        if title.strip():
            y = self._center(draw, title.strip(), y, self.f['h2'], self.GOLD, spacing=1.18)
            y += 30

        text_block = " ".join(text.replace('\r', '\n').split()).strip()
        if text_block:
            if include_shloka and (shloka_ref or shloka_text):
                # Reserve enough vertical room so manuscript can carry full shloka content.
                reserved_panel_height = 270
                text_bottom = max(self.content_top + 220, self.content_bottom - reserved_panel_height)
                y = self._fit_centered_text_block(
                    draw,
                    text_block,
                    y,
                    text_bottom,
                    preferred_sizes=(50, 46, 42, 38, 34, 30, 28),
                    color=self.WHITE,
                    spacing=1.3,
                )
            else:
                y = self._center(draw, text_block, y, self.f['b1'], self.WHITE, spacing=1.35)

        if include_shloka and (shloka_ref or shloka_text):
            y += 14
            self._draw_manuscript_panel(img, y, shloka_ref, shloka_text)

        return self._save(img, index)
