from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    search_provider: str
    tavily_api_key: str
    google_api_key: str
    google_cse_cx: str
    gemini_api_key: str
    gemini_model: str
    telegram_bot_token: str
    telegram_chat_id: str
    timezone: str
    db_path: Path
    morning_report_time: str
    afternoon_report_time: str
    evening_report_time: str
    weekly_report_day: str
    weekly_report_time: str
    enable_failure_alerts: bool
    failure_alert_cooldown_minutes: int
    enable_telegram_commands: bool
    telegram_command_poll_seconds: int
    source_allowlist_domains: tuple[str, ...]
    source_blocklist_domains: tuple[str, ...]


DEFAULT_SEARCH_QUERIES = [
    '("edtech" OR "jobtech" OR "skills" OR "workforce") (grant OR funding OR accelerator) Africa',
    '("Uganda" OR "East Africa") (startup grant OR innovation fund OR donor call)',
    '(education OR employment OR youth skills) (RFP OR "call for applications" OR "open call") Africa',
    '("social enterprise" OR "impact startup") (grant OR seed funding) Africa',
]


def load_settings(env_file: str | None = None) -> Settings:
    if env_file:
        load_dotenv(env_file)
    else:
        load_dotenv()

    db_path = Path(os.getenv("DB_PATH", "agent/data/donor_agent.db")).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    return Settings(
        search_provider=os.getenv("SEARCH_PROVIDER", "auto").strip().lower(),
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        google_api_key=os.getenv("GOOGLE_API_KEY", "").strip(),
        google_cse_cx=os.getenv("GOOGLE_CSE_CX", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip(),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        timezone=os.getenv("TIMEZONE", "Africa/Kampala").strip(),
        db_path=db_path,
        morning_report_time=os.getenv("MORNING_REPORT_TIME", "08:00").strip(),
        afternoon_report_time=os.getenv("AFTERNOON_REPORT_TIME", "14:00").strip(),
        evening_report_time=os.getenv("EVENING_REPORT_TIME", "20:00").strip(),
        weekly_report_day=os.getenv("WEEKLY_REPORT_DAY", "sun").strip().lower(),
        weekly_report_time=os.getenv("WEEKLY_REPORT_TIME", "18:00").strip(),
        enable_failure_alerts=_as_bool(os.getenv("ENABLE_FAILURE_ALERTS", "true")),
        failure_alert_cooldown_minutes=_as_int(
            os.getenv("FAILURE_ALERT_COOLDOWN_MINUTES", "30"),
            default=30,
            minimum=0,
        ),
        enable_telegram_commands=_as_bool(os.getenv("ENABLE_TELEGRAM_COMMANDS", "true")),
        telegram_command_poll_seconds=_as_int(
            os.getenv("TELEGRAM_COMMAND_POLL_SECONDS", "60"),
            default=60,
            minimum=15,
        ),
        source_allowlist_domains=_parse_domains(os.getenv("SOURCE_ALLOWLIST_DOMAINS", "")),
        source_blocklist_domains=_parse_domains(os.getenv("SOURCE_BLOCKLIST_DOMAINS", "")),
    )


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str, default: int, minimum: int = 0) -> int:
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


def _parse_domains(value: str) -> tuple[str, ...]:
    if not value.strip():
        return ()

    parts: list[str] = []
    for raw in value.split(","):
        domain = raw.strip().lower()
        if not domain:
            continue
        if domain.startswith("www."):
            domain = domain[4:]
        parts.append(domain)
    return tuple(dict.fromkeys(parts))
