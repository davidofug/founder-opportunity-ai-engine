from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from donor_agent.config import Settings
from donor_agent.db import connect, init_db
from donor_agent.scheduler import DAY_MAP
from donor_agent.telegram_bot import validate_telegram_config

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def run_healthcheck(settings: Settings, network: bool = False) -> list[CheckResult]:
    results: list[CheckResult] = []

    results.append(_check_timezone(settings))
    results.append(_check_schedule(settings))
    results.append(_check_db(settings))
    results.append(_check_provider_config(settings))
    results.append(_check_source_filters(settings))
    results.append(_check_telegram_presence(settings))

    if network:
        results.append(_check_search_network(settings))
        results.append(_check_telegram_network(settings))

    return results


def _check_timezone(settings: Settings) -> CheckResult:
    try:
        ZoneInfo(settings.timezone)
        return CheckResult("timezone", True, f"timezone '{settings.timezone}' is valid")
    except Exception as exc:  # noqa: BLE001
        return CheckResult("timezone", False, f"invalid timezone '{settings.timezone}': {exc}")


def _check_schedule(settings: Settings) -> CheckResult:
    try:
        _parse_clock(settings.morning_report_time)
        _parse_clock(settings.afternoon_report_time)
        _parse_clock(settings.evening_report_time)
        _parse_clock(settings.weekly_report_time)
        if settings.weekly_report_day not in DAY_MAP:
            raise ValueError(f"invalid WEEKLY_REPORT_DAY '{settings.weekly_report_day}'")
        return CheckResult("schedule", True, "daily/weekly schedules are valid")
    except Exception as exc:  # noqa: BLE001
        return CheckResult("schedule", False, str(exc))


def _check_db(settings: Settings) -> CheckResult:
    try:
        with connect(settings.db_path) as conn:
            init_db(conn)
            conn.execute("SELECT 1").fetchone()
        return CheckResult("database", True, f"db reachable at '{settings.db_path}'")
    except Exception as exc:  # noqa: BLE001
        return CheckResult("database", False, str(exc))


def _check_provider_config(settings: Settings) -> CheckResult:
    provider = settings.search_provider
    if provider not in {"auto", "tavily", "google"}:
        return CheckResult("search_provider", False, f"invalid SEARCH_PROVIDER '{provider}'")

    if provider == "tavily" and not settings.tavily_api_key:
        return CheckResult("search_provider", False, "TAVILY_API_KEY is required for SEARCH_PROVIDER=tavily")

    if provider == "google" and (not settings.google_api_key or not settings.google_cse_cx):
        return CheckResult(
            "search_provider",
            False,
            "GOOGLE_API_KEY and GOOGLE_CSE_CX are required for SEARCH_PROVIDER=google",
        )

    if provider == "auto" and not (
        settings.tavily_api_key or (settings.google_api_key and settings.google_cse_cx)
    ):
        return CheckResult(
            "search_provider",
            False,
            "auto mode needs TAVILY_API_KEY or GOOGLE_API_KEY+GOOGLE_CSE_CX",
        )

    return CheckResult("search_provider", True, f"provider '{provider}' configuration is present")


def _check_source_filters(settings: Settings) -> CheckResult:
    allowlist = set(settings.source_allowlist_domains)
    blocklist = set(settings.source_blocklist_domains)
    overlap = sorted(allowlist & blocklist)
    if overlap:
        return CheckResult(
            "source_filters",
            False,
            f"domains present in both allowlist and blocklist: {', '.join(overlap)}",
        )

    if allowlist:
        return CheckResult(
            "source_filters",
            True,
            f"allowlist active ({len(allowlist)} domains), blocklist ({len(blocklist)} domains)",
        )
    return CheckResult(
        "source_filters",
        True,
        f"allowlist inactive, blocklist ({len(blocklist)} domains)",
    )


def _check_telegram_presence(settings: Settings) -> CheckResult:
    if not settings.telegram_bot_token:
        return CheckResult("telegram_config", False, "TELEGRAM_BOT_TOKEN is missing")
    if not settings.telegram_chat_id:
        return CheckResult("telegram_config", False, "TELEGRAM_CHAT_ID is missing")
    return CheckResult("telegram_config", True, "telegram credentials are present")


def _check_search_network(settings: Settings) -> CheckResult:
    provider = settings.search_provider
    if provider == "auto":
        provider = "tavily" if settings.tavily_api_key else "google"

    try:
        if provider == "tavily":
            _ping_tavily(settings)
        else:
            _ping_google(settings)
        return CheckResult("search_api_network", True, f"{provider} API reachable")
    except Exception as exc:  # noqa: BLE001
        return CheckResult("search_api_network", False, str(exc))


def _check_telegram_network(settings: Settings) -> CheckResult:
    try:
        validate_telegram_config(settings)
        return CheckResult("telegram_network", True, "getMe/getChat succeeded")
    except Exception as exc:  # noqa: BLE001
        return CheckResult("telegram_network", False, str(exc))


def _ping_tavily(settings: Settings) -> None:
    if not settings.tavily_api_key:
        raise RuntimeError("TAVILY_API_KEY is missing")

    body = {
        "query": "uganda education funding opportunities",
        "search_depth": "basic",
        "max_results": 1,
        "include_answer": False,
        "include_images": False,
        "topic": "general",
    }
    headers = {
        "Authorization": f"Bearer {settings.tavily_api_key}",
        "Content-Type": "application/json",
    }
    resp = requests.post(TAVILY_SEARCH_URL, json=body, headers=headers, timeout=20)
    if not resp.ok:
        raise RuntimeError(f"Tavily API failed ({resp.status_code}): {_extract_error_detail(resp)}")


def _ping_google(settings: Settings) -> None:
    if not settings.google_api_key or not settings.google_cse_cx:
        raise RuntimeError("GOOGLE_API_KEY and GOOGLE_CSE_CX are missing")

    resp = requests.get(
        GOOGLE_CSE_URL,
        params={
            "key": settings.google_api_key,
            "cx": settings.google_cse_cx,
            "q": "uganda education grant",
            "num": 1,
        },
        timeout=20,
    )
    if not resp.ok:
        raise RuntimeError(f"Google CSE failed ({resp.status_code}): {_extract_error_detail(resp)}")


def _parse_clock(value: str) -> tuple[int, int]:
    hh, mm = value.split(":", 1)
    hour = int(hh)
    minute = int(mm)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"invalid time '{value}'")
    return hour, minute


def _extract_error_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:300] or "Unknown API error"

    if isinstance(payload, dict):
        if payload.get("description"):
            return str(payload["description"])
        err = payload.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if err:
            return str(err)
        if payload.get("message"):
            return str(payload["message"])
    return "Unknown API error"


def format_healthcheck_report(results: list[CheckResult]) -> str:
    lines = []
    for r in results:
        prefix = "PASS" if r.ok else "FAIL"
        lines.append(f"{prefix} [{r.name}] {r.detail}")
    lines.append(f"Checked at {datetime.now().isoformat(timespec='seconds')}")
    return "\n".join(lines)
