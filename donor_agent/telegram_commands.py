from __future__ import annotations

import logging
from dataclasses import dataclass

import requests

from donor_agent.config import Settings
from donor_agent.db import (
    get_opportunity_by_id,
    get_opportunity_by_url,
    get_state,
    init_db,
    set_state,
    set_status,
    set_status_by_id,
)
from donor_agent.models import ALL_STATUSES
from donor_agent.telegram_bot import send_plain_message

logger = logging.getLogger(__name__)

BOT_OFFSET_KEY = "telegram_update_offset"


@dataclass(frozen=True)
class CommandSyncResult:
    updates_seen: int
    commands_seen: int
    commands_applied: int
    replies_sent: int


def sync_telegram_commands(settings: Settings, conn) -> CommandSyncResult:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return CommandSyncResult(0, 0, 0, 0)

    init_db(conn)

    offset_text = get_state(conn, BOT_OFFSET_KEY, default="0")
    try:
        offset = int(offset_text)
    except ValueError:
        offset = 0

    updates = _fetch_updates(settings.telegram_bot_token, offset)
    if not updates:
        return CommandSyncResult(0, 0, 0, 0)

    updates_seen = 0
    commands_seen = 0
    commands_applied = 0
    replies_sent = 0
    max_update_id = offset

    for update in updates:
        updates_seen += 1
        update_id = int(update.get("update_id", 0))
        if update_id >= max_update_id:
            max_update_id = update_id + 1

        message = update.get("message")
        if not isinstance(message, dict):
            continue

        chat = message.get("chat")
        if not isinstance(chat, dict):
            continue

        chat_id = str(chat.get("id", "")).strip()
        if chat_id != settings.telegram_chat_id:
            continue

        text = str(message.get("text", "")).strip()
        if not text.startswith("/"):
            continue

        commands_seen += 1
        result = _handle_command(text, conn)
        if result.applied:
            commands_applied += 1

        if result.reply:
            try:
                send_plain_message(settings, result.reply)
                replies_sent += 1
            except Exception:  # noqa: BLE001
                logger.exception("failed to send Telegram command reply")

    set_state(conn, BOT_OFFSET_KEY, str(max_update_id))
    return CommandSyncResult(updates_seen, commands_seen, commands_applied, replies_sent)


@dataclass(frozen=True)
class _CommandResult:
    applied: bool
    reply: str


def _handle_command(text: str, conn) -> _CommandResult:
    parts = text.strip().split()
    if not parts:
        return _CommandResult(False, "")

    command = parts[0].split("@", 1)[0].lower()

    if command in {"/help", "/commands"}:
        return _CommandResult(
            False,
            (
                "Commands:\n"
                "/applied <id|url> [notes]\n"
                "/waiting <id|url> [notes]\n"
                "/not_interested <id|url> [notes]\n"
                "/reviewing <id|url> [notes]\n"
                "/rejected <id|url> [notes]\n"
                "/funded <id|url> [notes]\n"
                "/new <id|url> [notes]\n"
                "/status <id|url> <status> [notes]"
            ),
        )

    mapped = {
        "/applied": "applied_waiting",
        "/waiting": "applied_waiting",
        "/not_interested": "not_interested",
        "/skip": "not_interested",
        "/reviewing": "reviewing",
        "/review": "reviewing",
        "/rejected": "rejected",
        "/funded": "funded",
        "/new": "new",
    }

    if command in mapped:
        if len(parts) < 2:
            return _CommandResult(False, f"Usage: {command} <id|url> [notes]")
        target = parts[1]
        notes = " ".join(parts[2:]).strip()
        status = mapped[command]
        return _apply_status(conn, target=target, status=status, notes=notes)

    if command == "/status":
        if len(parts) < 3:
            return _CommandResult(False, "Usage: /status <id|url> <status> [notes]")
        target = parts[1]
        status = parts[2].strip().lower()
        notes = " ".join(parts[3:]).strip()
        if status not in ALL_STATUSES:
            allowed = ", ".join(sorted(ALL_STATUSES))
            return _CommandResult(False, f"Invalid status '{status}'. Allowed: {allowed}")
        return _apply_status(conn, target=target, status=status, notes=notes)

    return _CommandResult(False, "Unknown command. Send /help")


def _apply_status(conn, target: str, status: str, notes: str) -> _CommandResult:
    row = _resolve_target(conn, target)
    if row is None:
        return _CommandResult(False, f"Target not found: {target}")

    opportunity_id = int(row["id"])
    url = str(row["url"])

    try:
        if target.isdigit() or (target.startswith("id:") and target[3:].isdigit()):
            set_status_by_id(conn, opportunity_id, status=status, notes=notes)
        else:
            set_status(conn, url=url, status=status, notes=notes)
    except Exception as exc:  # noqa: BLE001
        return _CommandResult(False, f"Update failed: {exc}")

    title = str(row["title"])
    return _CommandResult(
        True,
        f"Updated ID {opportunity_id} to '{status}'.\nTitle: {title}\nURL: {url}",
    )


def _resolve_target(conn, target: str):
    token = target.strip()

    if token.startswith("id:") and token[3:].isdigit():
        return get_opportunity_by_id(conn, int(token[3:]))

    if token.isdigit():
        return get_opportunity_by_id(conn, int(token))

    if token.startswith("http://") or token.startswith("https://"):
        return get_opportunity_by_url(conn, token)

    return None


def _fetch_updates(token: str, offset: int) -> list[dict]:
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    params = {
        "offset": offset,
        "timeout": 0,
        "allowed_updates": '["message"]',
    }
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()

    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("ok"):
        return []

    items = payload.get("result", [])
    if not isinstance(items, list):
        return []

    return [u for u in items if isinstance(u, dict)]
