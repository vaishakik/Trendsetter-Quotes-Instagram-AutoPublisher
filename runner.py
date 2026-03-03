from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

try:
    from .settings_manager import AppSettings
except ImportError:
    from settings_manager import AppSettings

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR


@dataclass
class CommandResult:
    command: str
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _python_executable(settings: AppSettings) -> str:
    if settings.python_executable:
        return settings.python_executable
    env_python = os.environ.get("PYTHON_EXECUTABLE")
    if env_python:
        return env_python
    return sys.executable or "python3"


def _build_env(settings: AppSettings) -> dict:
    env = os.environ.copy()
    env.update(settings.to_env_map())
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def run_script(script_name: str, args: Optional[List[str]], settings: AppSettings, timeout: int = 900) -> CommandResult:
    args = args or []
    cmd = [_python_executable(settings), str(PROJECT_ROOT / script_name), *args]
    process = subprocess.run(
        cmd,
        cwd=str(PROJECT_ROOT),
        env=_build_env(settings),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return CommandResult(
        command=" ".join(cmd),
        returncode=process.returncode,
        stdout=process.stdout.strip(),
        stderr=process.stderr.strip(),
    )


def generate_only(settings: AppSettings, topic: str = "") -> CommandResult:
    args: List[str] = []
    effective_topic = (topic or settings.quote_context).strip()
    if effective_topic:
        args.append(effective_topic)
    return run_script("create_post.py", args, settings)


def post_now(settings: AppSettings, topic: str = "") -> CommandResult:
    args: List[str] = ["--now", "--log-level", "INFO"]
    effective_topic = (topic or settings.quote_context).strip()
    if effective_topic:
        args.extend(["--topic", effective_topic])
    return run_script("main.py", args, settings)
