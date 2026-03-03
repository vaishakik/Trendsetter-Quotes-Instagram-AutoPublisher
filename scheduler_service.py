from __future__ import annotations

import threading
from datetime import datetime
from typing import Dict, List, Optional

from apscheduler.schedulers.background import BackgroundScheduler

try:
    from .runner import CommandResult, post_now
    from .settings_manager import AppSettings, parse_time_list
except ImportError:
    from runner import CommandResult, post_now
    from settings_manager import AppSettings, parse_time_list


class PostScheduler:
    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.scheduler: Optional[BackgroundScheduler] = None
        self._lock = threading.Lock()
        self._history: List[Dict[str, str]] = []

    @property
    def running(self) -> bool:
        return self.scheduler is not None and self.scheduler.running

    @property
    def history(self) -> List[Dict[str, str]]:
        return list(self._history)

    def start(self, times: Optional[List[str]] = None, topic: str = "") -> None:
        with self._lock:
            if self.running:
                return

            schedule_times = parse_time_list(times or self.settings.schedule_times)
            if not schedule_times:
                raise ValueError("No valid schedule times configured")

            self.scheduler = BackgroundScheduler(timezone=self.settings.timezone)
            selected_topic = (topic or self.settings.quote_context).strip()

            for idx, value in enumerate(schedule_times, start=1):
                hh, mm = value.split(":", 1)
                self.scheduler.add_job(
                    self._run_post_job,
                    trigger="cron",
                    hour=int(hh),
                    minute=int(mm),
                    id=f"daily_post_{idx}",
                    replace_existing=True,
                    kwargs={"topic": selected_topic},
                )

            self.scheduler.start()

    def stop(self) -> None:
        with self._lock:
            if self.scheduler:
                self.scheduler.shutdown(wait=False)
                self.scheduler = None

    def run_once_now(self, topic: str = "") -> CommandResult:
        return self._run_post_job(topic=topic)

    def list_jobs(self) -> List[Dict[str, str]]:
        if not self.running or not self.scheduler:
            return []

        jobs = []
        for job in self.scheduler.get_jobs():
            next_run = ""
            if job.next_run_time:
                next_run = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S %Z")
            jobs.append({"id": job.id, "next_run": next_run})
        return jobs

    def _run_post_job(self, topic: str = "") -> CommandResult:
        effective_topic = (topic or self.settings.quote_context).strip()
        result = post_now(self.settings, topic=effective_topic)
        self._history.append(
            {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "success" if result.ok else "failed",
                "topic": effective_topic or "(random)",
                "command": result.command,
            }
        )
        self._history = self._history[-50:]
        return result
