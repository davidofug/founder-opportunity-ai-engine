from __future__ import annotations

import requests

from donor_agent.config import Settings


def send_message(settings: Settings, text: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required for send")

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    chunks = _split_message(text, limit=3900)
    for chunk in chunks:
        payload: dict[str, object] = {
            "chat_id": settings.telegram_chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        response = requests.post(url, json=payload, timeout=30)
        if response.ok:
            continue

        detail = _extract_error_detail(response)

        # Common formatting issue: Telegram could reject HTML entities.
        if response.status_code == 400 and "can't parse entities" in detail.lower():
            plain_payload: dict[str, object] = {
                "chat_id": settings.telegram_chat_id,
                "text": chunk,
                "disable_web_page_preview": True,
            }
            retry = requests.post(url, json=plain_payload, timeout=30)
            if retry.ok:
                continue
            detail = _extract_error_detail(retry)

        raise RuntimeError(f"Telegram send failed ({response.status_code}): {detail}")


def send_plain_message(settings: Settings, text: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required for send")

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    chunks = _split_message(text, limit=3900)
    for chunk in chunks:
        payload = {
            "chat_id": settings.telegram_chat_id,
            "text": chunk,
            "disable_web_page_preview": True,
        }
        response = requests.post(url, json=payload, timeout=30)
        if response.ok:
            continue
        detail = _extract_error_detail(response)
        raise RuntimeError(f"Telegram send failed ({response.status_code}): {detail}")


def send_failure_alert(settings: Settings, source: str, error_text: str) -> None:
    message = (
        f"[Ablestate Agent Alert]\n"
        f"Source: {source}\n"
        f"Error: {error_text[:1200]}\n"
        "Action: check logs and rerun healthcheck."
    )
    send_plain_message(settings, message)


def validate_telegram_config(settings: Settings, timeout_seconds: int = 20) -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")
    if not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID is missing")

    base = f"https://api.telegram.org/bot{settings.telegram_bot_token}"
    me_resp = requests.get(f"{base}/getMe", timeout=timeout_seconds)
    if not me_resp.ok:
        raise RuntimeError(f"Telegram getMe failed: {_extract_error_detail(me_resp)}")

    chat_resp = requests.get(
        f"{base}/getChat",
        params={"chat_id": settings.telegram_chat_id},
        timeout=timeout_seconds,
    )
    if not chat_resp.ok:
        raise RuntimeError(f"Telegram getChat failed: {_extract_error_detail(chat_resp)}")


def _split_message(text: str, limit: int = 3900) -> list[str]:
    if len(text) <= limit:
        return [text]

    parts: list[str] = []
    current = text
    while len(current) > limit:
        split_at = current.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        parts.append(current[:split_at].strip())
        current = current[split_at:].strip()

    if current:
        parts.append(current)
    return parts


def _extract_error_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:400] or "Unknown Telegram error"

    if isinstance(payload, dict):
        desc = payload.get("description")
        if desc:
            return str(desc)
        if payload.get("error_code"):
            return f"error_code={payload['error_code']}"
    return "Unknown Telegram error"
