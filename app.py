from __future__ import annotations

import re
import textwrap
from pathlib import Path

import streamlit as st

try:
    from .runner import generate_only, post_now
    from .settings_manager import (
        AppSettings,
        export_env_file,
        load_settings,
        parse_time_list,
        save_settings,
        validate_settings,
    )
except ImportError:
    from runner import generate_only, post_now
    from settings_manager import (
        AppSettings,
        export_env_file,
        load_settings,
        parse_time_list,
        save_settings,
        validate_settings,
    )

try:
    try:
        from .scheduler_service import PostScheduler
    except ImportError:
        from scheduler_service import PostScheduler
    SCHEDULER_AVAILABLE = True
except ModuleNotFoundError:
    PostScheduler = None  # type: ignore
    SCHEDULER_AVAILABLE = False


st.set_page_config(page_title="Trendsetter Instagram Autopublisher", page_icon="📝", layout="wide")

OUTPUT_DIR = Path(__file__).resolve().parent / "output"


def _latest_output_bundle() -> tuple[list[Path], Path | None]:
    """
    Best-effort mapping from the latest caption file to its slide images.
    create_post/main save caption_<ts>.txt and slide_<n>_<ts>.png.
    """
    if not OUTPUT_DIR.exists():
        return ([], None)

    captions = sorted(OUTPUT_DIR.glob("caption_*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not captions:
        return ([], None)

    caption_path = captions[0]
    m = re.match(r"caption_(\d+)\.txt$", caption_path.name)
    if not m:
        # Fall back to showing any recent slides.
        slides = sorted(OUTPUT_DIR.glob("slide_*.png"), key=lambda p: p.stat().st_mtime, reverse=True)[:12]
        return (sorted(slides, key=lambda p: p.name), caption_path)

    ts = m.group(1)
    slides: list[Path] = []
    for ext in ("png", "jpg", "jpeg"):
        slides.extend(sorted(OUTPUT_DIR.glob(f"slide_*_{ts}.{ext}"), key=lambda p: p.name))

    # Some pipelines write slides and caption with slightly different timestamps.
    # If we don't find an exact match, fall back to most recent slide images by mtime.
    if not slides:
        recent: list[Path] = []
        for ext in ("png", "jpg", "jpeg"):
            recent.extend(list(OUTPUT_DIR.glob(f"slide_*.{ext}")))
        recent = sorted(recent, key=lambda p: p.stat().st_mtime, reverse=True)[:12]
        slides = sorted(recent, key=lambda p: p.name)

    return (slides, caption_path)


def _render_latest_output_preview() -> None:
    slides, caption_path = _latest_output_bundle()
    if not slides and not caption_path:
        return

    st.subheader("Latest Output Preview")
    st.caption(f"Found {len(slides)} slide(s) in {OUTPUT_DIR}")

    if slides:
        cols = st.columns(min(3, len(slides)))
        for idx, path in enumerate(slides):
            with cols[idx % len(cols)]:
                st.image(str(path), caption=path.name, width="stretch")

    if caption_path and caption_path.exists():
        try:
            caption_text = caption_path.read_text(encoding="utf-8").strip()
        except Exception:
            caption_text = ""
        if caption_text:
            st.text_area("Caption", value=caption_text, height=180)


def _ensure_settings() -> AppSettings:
    if "settings" not in st.session_state:
        st.session_state.settings = load_settings()
    return st.session_state.settings


def _save_from_form(payload: dict) -> AppSettings:
    settings = AppSettings(
        gemini_api_key=payload["gemini_api_key"].strip(),
        instagram_access_token=payload["instagram_access_token"].strip(),
        instagram_business_account_id=payload["instagram_business_account_id"].strip(),
        instagram_graph_api_version=payload["instagram_graph_api_version"].strip() or "v22.0",
        public_image_base_url=payload["public_image_base_url"].strip(),
        cloudinary_cloud_name=payload["cloudinary_cloud_name"].strip(),
        cloudinary_upload_preset=payload["cloudinary_upload_preset"].strip(),
        cloudinary_api_key=payload["cloudinary_api_key"].strip(),
        cloudinary_api_secret=payload["cloudinary_api_secret"].strip(),
        cloudinary_folder=payload["cloudinary_folder"].strip() or "autopublisher",
        content_style=payload["content_style"],
        quote_context=payload["quote_context"].strip(),
        slides_count=int(payload.get("slides_count", 0) or 0),
        require_upload_approval=payload["require_upload_approval"],
        schedule_times=parse_time_list(payload["schedule_times_text"]),
        timezone=payload["timezone"].strip() or "Asia/Kolkata",
        python_executable=payload["python_executable"].strip(),
    )
    if not settings.schedule_times:
        settings.schedule_times = ["09:00", "15:00", "21:00"]

    save_settings(settings)
    st.session_state.settings = settings
    return settings


def _run_result_panel(label: str, result) -> None:
    if result.ok:
        st.success(f"{label} succeeded")
    else:
        st.error(f"{label} failed (exit code: {result.returncode})")

    st.caption(result.command)
    if result.stdout:
        st.code(result.stdout, language="bash")
    if result.stderr:
        st.code(result.stderr, language="bash")


def main() -> None:
    settings = _ensure_settings()
    st.title("Trendsetter Instagram Autopublisher")
    st.write(
        "Generate carousel content from a single context prompt, "
        "and publish to Instagram via Graph API (optional scheduling)."
    )

    with st.expander("Setup (API Keys + Hosting)", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            gemini_api_key = st.text_input("Gemini API Key", value=settings.gemini_api_key, type="password")
            instagram_access_token = st.text_input("Instagram/Page Access Token", value=settings.instagram_access_token, type="password")
            instagram_business_account_id = st.text_input("Instagram Business Account ID", value=settings.instagram_business_account_id)
            instagram_graph_api_version = st.text_input("Graph API Version", value=settings.instagram_graph_api_version)
            public_image_base_url = st.text_input("PUBLIC_IMAGE_BASE_URL (optional)", value=settings.public_image_base_url)

        with c2:
            cloudinary_cloud_name = st.text_input("Cloudinary Cloud Name", value=settings.cloudinary_cloud_name)
            cloudinary_upload_preset = st.text_input("Cloudinary Upload Preset", value=settings.cloudinary_upload_preset)
            cloudinary_api_key = st.text_input("Cloudinary API Key (optional)", value=settings.cloudinary_api_key, type="password")
            cloudinary_api_secret = st.text_input("Cloudinary API Secret (optional)", value=settings.cloudinary_api_secret, type="password")
            cloudinary_folder = st.text_input("Cloudinary Folder", value=settings.cloudinary_folder)
            python_executable = st.text_input("Python Executable (optional)", value=settings.python_executable, help="Leave empty to use current Python")

        st.markdown("---")
        timezone = st.text_input("Timezone", value=settings.timezone)

        schedule_times_text = st.text_input("Schedule Times (comma separated HH:MM)", value=",".join(settings.schedule_times))

        save_col, validate_col, export_col = st.columns(3)
        with save_col:
            if st.button("Save Settings", type="primary"):
                payload = {
                    "gemini_api_key": gemini_api_key,
                    "instagram_access_token": instagram_access_token,
                    "instagram_business_account_id": instagram_business_account_id,
                    "instagram_graph_api_version": instagram_graph_api_version,
                    "public_image_base_url": public_image_base_url,
                    "cloudinary_cloud_name": cloudinary_cloud_name,
                    "cloudinary_upload_preset": cloudinary_upload_preset,
                    "cloudinary_api_key": cloudinary_api_key,
                    "cloudinary_api_secret": cloudinary_api_secret,
                    "cloudinary_folder": cloudinary_folder,
                    # Keep these internal; the commercial UI should only need context.
                    "content_style": "story",
                    "quote_context": settings.quote_context,
                    "require_upload_approval": False,
                    "schedule_times_text": schedule_times_text,
                    "timezone": timezone,
                    "python_executable": python_executable,
                }
                settings = _save_from_form(payload)
                st.success("Settings saved")

        with validate_col:
            if st.button("Validate Settings"):
                ok, issues = validate_settings(settings)
                if ok:
                    st.success("Configuration looks valid")
                else:
                    st.error("Configuration issues found")
                    for item in issues:
                        st.write(f"- {item}")

        with export_col:
            if st.button("Export .env for this app"):
                path = export_env_file(settings)
                st.success(f"Exported {path}")

    st.markdown("---")
    st.subheader("Run Now")
    topic_input = st.text_area(
        "Context",
        value=settings.quote_context,
        placeholder="Example: minimalist productivity for founders, sharp modern tone, no spirituality, include a practical framework and 8-12 hashtags",
        help="This is the only input you need for generating content.",
        height=100,
    )
    cols = st.columns([3, 1])
    with cols[1]:
        auto_slides = st.checkbox(
            "Auto slides",
            value=int(settings.slides_count or 0) == 0,
            help="If enabled, the model decides slide count (typically 4-6).",
        )
        slides_count = st.number_input(
            "Slides",
            min_value=1,
            max_value=12,
            value=max(1, int(settings.slides_count or 4)),
            step=1,
            disabled=auto_slides,
            help="Exact slide count when Auto slides is off.",
        )
    effective_topic = topic_input.strip()
    if effective_topic != (settings.quote_context or ""):
        settings.quote_context = effective_topic
        save_settings(settings)
    effective_slides = 0 if auto_slides else int(slides_count)
    if int(effective_slides) != int(settings.slides_count or 0):
        settings.slides_count = int(effective_slides)
        save_settings(settings)

    run_col1, run_col2 = st.columns(2)
    with run_col1:
        if st.button("Generate Assets Only"):
            st.info("Generate started. This can take ~30-90 seconds.")
            with st.spinner("Generating assets..."):
                result = generate_only(settings, topic=effective_topic)
            _run_result_panel("Generate", result)

    with run_col2:
        if st.button("Generate + Post to Instagram", type="primary"):
            st.info("Post started. This can take ~1-3 minutes (generation + uploads + Graph publish).")
            with st.spinner("Generating + posting..."):
                result = post_now(settings, topic=effective_topic)
            _run_result_panel("Post", result)

    # Always show last generated assets, even before running.
    st.markdown("---")
    preview_slot = st.empty()
    with preview_slot.container():
        _render_latest_output_preview()

    st.markdown("---")
    st.subheader("Scheduler (UI Session)")
    st.caption("Runs only while this Streamlit app process is alive. For server mode, use CLI `schedule-run`.")
    if not SCHEDULER_AVAILABLE:
        st.warning("Scheduler dependency missing. Install `pip install -r requirements.txt` in this folder.")
        return

    if "scheduler" not in st.session_state:
        st.session_state.scheduler = None

    scheduler: PostScheduler | None = st.session_state.scheduler

    col_start, col_stop, col_run = st.columns(3)
    with col_start:
        if st.button("Start Scheduler"):
            if scheduler and scheduler.running:
                st.info("Scheduler already running")
            else:
                scheduler = PostScheduler(settings)
                scheduler.start(settings.schedule_times, topic=settings.quote_context)
                st.session_state.scheduler = scheduler
                st.success("Scheduler started")

    with col_stop:
        if st.button("Stop Scheduler"):
            if scheduler and scheduler.running:
                scheduler.stop()
                st.session_state.scheduler = None
                st.success("Scheduler stopped")
            else:
                st.info("Scheduler is not running")

    with col_run:
        if st.button("Run Scheduled Job Now"):
            if not scheduler:
                scheduler = PostScheduler(settings)
                st.session_state.scheduler = scheduler
            result = scheduler.run_once_now(topic=settings.quote_context)
            _run_result_panel("Scheduled run", result)

    if scheduler and scheduler.running:
        jobs = scheduler.list_jobs()
        if jobs:
            st.write("Active jobs:")
            for job in jobs:
                st.write(f"- `{job['id']}` next: `{job['next_run']}`")

        if scheduler.history:
            st.write("Recent scheduler history:")
            for item in reversed(scheduler.history[-10:]):
                st.write(f"- {item['timestamp']} | {item['status']} | topic={item['topic']}")

    st.markdown("---")
    st.info(
        textwrap.dedent(
            """
            Security note: store real keys in `.env` or `data/settings.json` on your server.
            Never commit secrets to GitHub.
            """
        ).strip()
    )


if __name__ == "__main__":
    main()
