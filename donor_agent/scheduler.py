from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from donor_agent.config import Settings
from donor_agent.db import connect
from donor_agent.runner import run_report, run_scan, run_weekly_summary
from donor_agent.telegram_commands import sync_telegram_commands
from donor_agent.telegram_bot import send_failure_alert

logger = logging.getLogger(__name__)


DAY_MAP = {
    "mon": "mon",
    "tue": "tue",
    "wed": "wed",
    "thu": "thu",
    "fri": "fri",
    "sat": "sat",
    "sun": "sun",
}


@dataclass(frozen=True)
class ClockTime:
    hour: int
    minute: int


def start_scheduler(settings: Settings) -> None:
    scheduler = BackgroundScheduler(timezone=settings.timezone)
    last_alert_sent_at: dict[str, float] = {}

    def hourly_scan_job() -> None:
        with connect(settings.db_path) as conn:
            stats = run_scan(settings, conn)
            logger.info("hourly scan complete: %s", stats)

    def morning_report_job() -> None:
        with connect(settings.db_path) as conn:
            run_report(settings, conn, period="morning", send=True)
            logger.info("morning report sent")

    def afternoon_report_job() -> None:
        with connect(settings.db_path) as conn:
            run_report(settings, conn, period="afternoon", send=True)
            logger.info("afternoon report sent")

    def evening_report_job() -> None:
        with connect(settings.db_path) as conn:
            run_report(settings, conn, period="evening", send=True)
            logger.info("evening report sent")

    def weekly_report_job() -> None:
        with connect(settings.db_path) as conn:
            run_weekly_summary(settings, conn, send=True)
            logger.info("weekly summary sent")

    def sync_commands_job() -> None:
        with connect(settings.db_path) as conn:
            result = sync_telegram_commands(settings, conn)
            if result.commands_seen:
                logger.info("telegram command sync: %s", result)

    def guarded(job_name: str, fn) -> None:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            logger.exception("%s failed", job_name)
            _maybe_send_failure_alert(settings, last_alert_sent_at, job_name, str(exc))

    morning = _parse_clock(settings.morning_report_time)
    afternoon = _parse_clock(settings.afternoon_report_time)
    evening = _parse_clock(settings.evening_report_time)
    weekly = _parse_clock(settings.weekly_report_time)

    scheduler.add_job(lambda: guarded("hourly_scan", hourly_scan_job), CronTrigger(minute=0))
    scheduler.add_job(
        lambda: guarded("morning_report", morning_report_job),
        CronTrigger(hour=morning.hour, minute=morning.minute),
    )
    scheduler.add_job(
        lambda: guarded("afternoon_report", afternoon_report_job),
        CronTrigger(hour=afternoon.hour, minute=afternoon.minute),
    )
    scheduler.add_job(
        lambda: guarded("evening_report", evening_report_job),
        CronTrigger(hour=evening.hour, minute=evening.minute),
    )

    weekly_day = DAY_MAP.get(settings.weekly_report_day, "sun")
    scheduler.add_job(
        lambda: guarded("weekly_report", weekly_report_job),
        CronTrigger(day_of_week=weekly_day, hour=weekly.hour, minute=weekly.minute),
    )
    if settings.enable_telegram_commands:
        scheduler.add_job(
            lambda: guarded("telegram_command_sync", sync_commands_job),
            "interval",
            seconds=settings.telegram_command_poll_seconds,
        )

    # Warm start so first run has data.
    with connect(settings.db_path) as conn:
        try:
            stats = run_scan(settings, conn)
            logger.info("startup scan complete: %s", stats)
        except Exception as exc:  # noqa: BLE001
            logger.exception("startup scan failed")
            _maybe_send_failure_alert(settings, last_alert_sent_at, "startup_scan", str(exc))
        if settings.enable_telegram_commands:
            try:
                result = sync_telegram_commands(settings, conn)
                if result.commands_seen:
                    logger.info("startup telegram command sync: %s", result)
            except Exception as exc:  # noqa: BLE001
                logger.exception("startup telegram command sync failed")
                _maybe_send_failure_alert(settings, last_alert_sent_at, "startup_command_sync", str(exc))

    scheduler.start()
    logger.info("scheduler started in timezone %s", settings.timezone)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("scheduler stopped")
        scheduler.shutdown(wait=False)


def _parse_clock(value: str) -> ClockTime:
    hh, mm = value.split(":", 1)
    hour = int(hh)
    minute = int(mm)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid HH:MM time: {value}")
    return ClockTime(hour=hour, minute=minute)


def _maybe_send_failure_alert(
    settings: Settings,
    last_alert_sent_at: dict[str, float],
    source: str,
    error_text: str,
) -> None:
    if not settings.enable_failure_alerts:
        return

    cooldown_seconds = settings.failure_alert_cooldown_minutes * 60
    now = time.time()
    last = last_alert_sent_at.get(source, 0.0)
    if cooldown_seconds > 0 and (now - last) < cooldown_seconds:
        logger.warning("alert suppressed by cooldown for source=%s", source)
        return

    stamped_error = f"{error_text}\nTime: {datetime.now(timezone.utc).isoformat()}"
    try:
        send_failure_alert(settings, source=source, error_text=stamped_error)
        last_alert_sent_at[source] = now
        logger.info("failure alert sent for source=%s", source)
    except Exception:  # noqa: BLE001
        logger.exception("failed to send failure alert for source=%s", source)
