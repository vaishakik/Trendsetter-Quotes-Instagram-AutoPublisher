from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

try:
    from .runner import generate_only, post_now
    from .settings_manager import (
        AppSettings,
        export_env_file,
        load_settings,
        mask_secret,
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
        mask_secret,
        parse_time_list,
        save_settings,
        validate_settings,
    )


def _parse_value(value: str):
    lowered = value.strip().lower()
    if lowered in {"true", "yes", "on", "1"}:
        return True
    if lowered in {"false", "no", "off", "0"}:
        return False
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _show_config(settings: AppSettings) -> None:
    payload = settings.to_dict()
    for secret_key in [
        "gemini_api_key",
        "instagram_access_token",
        "cloudinary_api_key",
        "cloudinary_api_secret",
    ]:
        payload[secret_key] = mask_secret(str(payload.get(secret_key, "")))
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def cmd_config_show(_: argparse.Namespace) -> int:
    settings = load_settings()
    _show_config(settings)
    return 0


def cmd_config_set(args: argparse.Namespace) -> int:
    settings = load_settings()
    key = args.key.strip()
    if not hasattr(settings, key):
        print(f"Unknown setting key: {key}")
        return 1

    value = _parse_value(args.value)
    if key == "schedule_times":
        value = parse_time_list(args.value)
    setattr(settings, key, value)
    save_settings(settings)
    print(f"Updated {key}")
    return 0


def cmd_config_import_env(_: argparse.Namespace) -> int:
    settings = AppSettings.from_env(dict(__import__("os").environ))
    save_settings(settings)
    print("Imported current environment values into settings.json")
    return 0


def cmd_config_export_env(args: argparse.Namespace) -> int:
    settings = load_settings()
    output_path = Path(args.path).resolve() if args.path else None
    out = export_env_file(settings, output_path)
    print(f"Exported env file: {out}")
    return 0


def cmd_validate(_: argparse.Namespace) -> int:
    settings = load_settings()
    ok, issues = validate_settings(settings)
    if ok:
        print("Configuration valid")
        return 0
    print("Configuration invalid:")
    for item in issues:
        print(f"- {item}")
    return 1


def _print_result(result) -> int:
    print(f"$ {result.command}")
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr)
    return 0 if result.ok else 1


def cmd_generate(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.slides is not None:
        settings.slides_count = int(args.slides)
    result = generate_only(settings, topic=(args.topic or "").strip())
    return _print_result(result)


def cmd_post_now(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.slides is not None:
        settings.slides_count = int(args.slides)
    result = post_now(settings, topic=(args.topic or "").strip())
    return _print_result(result)


def cmd_schedule_list(_: argparse.Namespace) -> int:
    settings = load_settings()
    print("Configured schedule times:")
    for value in settings.schedule_times:
        print(f"- {value}")
    print(f"Timezone: {settings.timezone}")
    print(f"Default quote context: {settings.quote_context or '(random)'}")
    return 0


def cmd_schedule_run(args: argparse.Namespace) -> int:
    try:
        try:
            from .scheduler_service import PostScheduler
        except ImportError:
            from scheduler_service import PostScheduler
    except ModuleNotFoundError as exc:
        print(f"Missing dependency for scheduler: {exc}")
        print("Install app requirements: pip install -r requirements.txt")
        return 1

    settings = load_settings()
    if args.times:
        settings.schedule_times = parse_time_list(args.times)
    if args.topic is not None:
        settings.quote_context = args.topic
    if args.slides is not None:
        settings.slides_count = int(args.slides)

    ok, issues = validate_settings(settings)
    if not ok:
        print("Cannot start scheduler. Fix configuration first:")
        for item in issues:
            print(f"- {item}")
        return 1

    scheduler = PostScheduler(settings)
    scheduler.start(settings.schedule_times, topic=settings.quote_context)
    print("Scheduler running. Press Ctrl+C to stop.")
    for job in scheduler.list_jobs():
        print(f"- {job['id']} => next run {job['next_run']}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        scheduler.stop()
        print("Scheduler stopped")
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="TrendSetter Quotes Autopublisher")
    sub = parser.add_subparsers(dest="command", required=True)

    config_show = sub.add_parser("config-show", help="Show saved settings (masked)")
    config_show.set_defaults(func=cmd_config_show)

    config_set = sub.add_parser("config-set", help="Set one setting key/value")
    config_set.add_argument("key")
    config_set.add_argument("value")
    config_set.set_defaults(func=cmd_config_set)

    config_import = sub.add_parser("config-import-env", help="Import current env into settings.json")
    config_import.set_defaults(func=cmd_config_import_env)

    config_export = sub.add_parser("config-export-env", help="Export settings to env file")
    config_export.add_argument("--path", default="", help="Output .env path")
    config_export.set_defaults(func=cmd_config_export_env)

    validate = sub.add_parser("validate", help="Validate current settings")
    validate.set_defaults(func=cmd_validate)

    generate = sub.add_parser("generate", help="Generate carousel assets only")
    generate.add_argument("--topic", default="", help="Optional topic/context (falls back to QUOTE_CONTEXT)")
    generate.add_argument("--slides", type=int, default=None, help="Number of slides (story style). 0=auto")
    generate.set_defaults(func=cmd_generate)

    post = sub.add_parser("post-now", help="Generate and post now")
    post.add_argument("--topic", default="", help="Optional topic/context (falls back to QUOTE_CONTEXT)")
    post.add_argument("--slides", type=int, default=None, help="Number of slides (story style). 0=auto")
    post.set_defaults(func=cmd_post_now)

    schedule_list = sub.add_parser("schedule-list", help="Show schedule settings")
    schedule_list.set_defaults(func=cmd_schedule_list)

    schedule_run = sub.add_parser("schedule-run", help="Run scheduler daemon")
    schedule_run.add_argument("--times", default="", help="Comma-separated HH:MM list")
    schedule_run.add_argument("--topic", default=None, help="Optional fixed topic/context override")
    schedule_run.add_argument("--slides", type=int, default=None, help="Number of slides (story style). 0=auto")
    schedule_run.set_defaults(func=cmd_schedule_run)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
