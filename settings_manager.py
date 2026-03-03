from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR
DATA_DIR = APP_DIR / "data"
SETTINGS_PATH = DATA_DIR / "settings.json"
APP_ENV_PATH = APP_DIR / ".env"


def _parse_bool(value: str | bool | None, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def parse_time_list(raw: str | List[str] | None) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        items = raw
    else:
        items = [part.strip() for part in str(raw).split(",")]

    cleaned: List[str] = []
    for value in items:
        if not value:
            continue
        if len(value) != 5 or value[2] != ":":
            continue
        hh, mm = value.split(":", 1)
        if not (hh.isdigit() and mm.isdigit()):
            continue
        hour = int(hh)
        minute = int(mm)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            cleaned.append(f"{hour:02d}:{minute:02d}")
    # keep order, de-duplicate
    deduped: List[str] = []
    seen = set()
    for value in cleaned:
        if value not in seen:
            seen.add(value)
            deduped.append(value)
    return deduped


@dataclass
class AppSettings:
    gemini_api_key: str = ""
    instagram_access_token: str = ""
    instagram_business_account_id: str = ""
    instagram_graph_api_version: str = "v22.0"

    public_image_base_url: str = ""
    cloudinary_cloud_name: str = ""
    cloudinary_upload_preset: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""
    cloudinary_folder: str = "autopublisher"

    content_style: str = "story"
    quote_context: str = ""
    slides_count: int = 0

    require_upload_approval: bool = False
    schedule_times: List[str] = field(default_factory=lambda: ["09:00", "15:00", "21:00"])
    timezone: str = "Asia/Kolkata"
    python_executable: str = ""

    @classmethod
    def from_env(cls, environ: Dict[str, str]) -> "AppSettings":
        raw_slides = environ.get("SLIDES_COUNT", "0")
        try:
            slides_count = int(str(raw_slides).strip() or 0)
        except ValueError:
            slides_count = 0
        return cls(
            gemini_api_key=environ.get("GEMINI_API_KEY", ""),
            instagram_access_token=environ.get("INSTAGRAM_ACCESS_TOKEN", ""),
            instagram_business_account_id=environ.get("INSTAGRAM_BUSINESS_ACCOUNT_ID", ""),
            instagram_graph_api_version=environ.get("INSTAGRAM_GRAPH_API_VERSION", "v22.0"),
            public_image_base_url=environ.get("PUBLIC_IMAGE_BASE_URL", ""),
            cloudinary_cloud_name=environ.get("CLOUDINARY_CLOUD_NAME", ""),
            cloudinary_upload_preset=environ.get("CLOUDINARY_UPLOAD_PRESET", ""),
            cloudinary_api_key=environ.get("CLOUDINARY_API_KEY", ""),
            cloudinary_api_secret=environ.get("CLOUDINARY_API_SECRET", ""),
            cloudinary_folder=environ.get("CLOUDINARY_FOLDER", "autopublisher"),
            content_style=environ.get("CONTENT_STYLE", "story"),
            quote_context=environ.get("QUOTE_CONTEXT", environ.get("POST_SCHEDULE_TOPIC", "")),
            slides_count=slides_count,
            require_upload_approval=_parse_bool(environ.get("REQUIRE_UPLOAD_APPROVAL"), default=False),
            schedule_times=parse_time_list(environ.get("POST_SCHEDULE_TIMES", "09:00,15:00,21:00")) or ["09:00", "15:00", "21:00"],
            timezone=environ.get("TIMEZONE", "Asia/Kolkata"),
            python_executable=environ.get("PYTHON_EXECUTABLE", ""),
        )

    def to_env_map(self) -> Dict[str, str]:
        mapping = {
            "GEMINI_API_KEY": self.gemini_api_key,
            "INSTAGRAM_ACCESS_TOKEN": self.instagram_access_token,
            "INSTAGRAM_BUSINESS_ACCOUNT_ID": self.instagram_business_account_id,
            "INSTAGRAM_GRAPH_API_VERSION": self.instagram_graph_api_version,
            "PUBLIC_IMAGE_BASE_URL": self.public_image_base_url,
            "CLOUDINARY_CLOUD_NAME": self.cloudinary_cloud_name,
            "CLOUDINARY_UPLOAD_PRESET": self.cloudinary_upload_preset,
            "CLOUDINARY_API_KEY": self.cloudinary_api_key,
            "CLOUDINARY_API_SECRET": self.cloudinary_api_secret,
            "CLOUDINARY_FOLDER": self.cloudinary_folder,
            "CONTENT_STYLE": self.content_style,
            "QUOTE_CONTEXT": self.quote_context,
            "SLIDES_COUNT": str(int(self.slides_count or 0)),
            "REQUIRE_UPLOAD_APPROVAL": str(bool(self.require_upload_approval)),
            "POST_SCHEDULE_TIMES": ",".join(self.schedule_times),
            "TIMEZONE": self.timezone,
        }
        if self.python_executable:
            mapping["PYTHON_EXECUTABLE"] = self.python_executable
        return mapping

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Dict[str, object]) -> "AppSettings":
        schedule_times = parse_time_list(payload.get("schedule_times")) or ["09:00", "15:00", "21:00"]
        try:
            slides_count = int(payload.get("slides_count", 0) or 0)
        except Exception:
            slides_count = 0
        return cls(
            gemini_api_key=str(payload.get("gemini_api_key", "")),
            instagram_access_token=str(payload.get("instagram_access_token", "")),
            instagram_business_account_id=str(payload.get("instagram_business_account_id", "")),
            instagram_graph_api_version=str(payload.get("instagram_graph_api_version", "v22.0")),
            public_image_base_url=str(payload.get("public_image_base_url", "")),
            cloudinary_cloud_name=str(payload.get("cloudinary_cloud_name", "")),
            cloudinary_upload_preset=str(payload.get("cloudinary_upload_preset", "")),
            cloudinary_api_key=str(payload.get("cloudinary_api_key", "")),
            cloudinary_api_secret=str(payload.get("cloudinary_api_secret", "")),
            cloudinary_folder=str(payload.get("cloudinary_folder", "autopublisher")),
            content_style=str(payload.get("content_style", "story")),
            quote_context=str(payload.get("quote_context", payload.get("schedule_topic", ""))),
            slides_count=slides_count,
            require_upload_approval=_parse_bool(payload.get("require_upload_approval"), default=False),
            schedule_times=schedule_times,
            timezone=str(payload.get("timezone", "Asia/Kolkata")),
            python_executable=str(payload.get("python_executable", "")),
        )


def load_settings() -> AppSettings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    load_dotenv(APP_ENV_PATH, override=False)

    settings = AppSettings.from_env(dict(os.environ))
    if SETTINGS_PATH.exists():
        try:
            payload = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            settings = AppSettings.from_dict(payload)
        except Exception:
            pass
    return settings


def save_settings(settings: AppSettings) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


def export_env_file(settings: AppSettings, output_path: Path | None = None) -> Path:
    target = output_path or (APP_DIR / ".env")
    lines = ["# Generated by TrendSetter Quotes Autopublisher", ""]
    for key, value in settings.to_env_map().items():
        lines.append(f"{key}={value}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def validate_settings(settings: AppSettings) -> Tuple[bool, List[str]]:
    missing: List[str] = []
    if not settings.gemini_api_key:
        missing.append("GEMINI_API_KEY")
    if not settings.instagram_access_token:
        missing.append("INSTAGRAM_ACCESS_TOKEN")
    if not settings.instagram_business_account_id:
        missing.append("INSTAGRAM_BUSINESS_ACCOUNT_ID")

    has_public = bool(settings.public_image_base_url)
    has_cloudinary_unsigned = bool(settings.cloudinary_cloud_name and settings.cloudinary_upload_preset)
    has_cloudinary_signed = bool(settings.cloudinary_cloud_name and settings.cloudinary_api_key and settings.cloudinary_api_secret)

    if not (has_public or has_cloudinary_unsigned or has_cloudinary_signed):
        missing.append(
            "One image-hosting config: PUBLIC_IMAGE_BASE_URL OR Cloudinary"
        )

    times = parse_time_list(settings.schedule_times)
    if not times:
        missing.append("At least one valid schedule time (HH:MM)")

    return (len(missing) == 0, missing)


def mask_secret(value: str, visible: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= visible:
        return "*" * len(value)
    return ("*" * max(0, len(value) - visible)) + value[-visible:]
