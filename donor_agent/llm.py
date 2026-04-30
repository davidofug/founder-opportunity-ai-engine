from __future__ import annotations

import json
import logging
import re
from typing import Any

import requests

from donor_agent.config import Settings
from donor_agent.profile import profile_text

logger = logging.getLogger(__name__)


def rerank_with_gemini(settings: Settings, candidates: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """
    Returns map by URL:
      {
        "url": {
          "fit_delta": int,
          "ai_reason": str
        }
      }
    """
    if not settings.gemini_api_key or not candidates:
        return {}

    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    )

    prompt = _build_prompt(candidates)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }

    try:
        resp = requests.post(endpoint, params={"key": settings.gemini_api_key}, json=body, timeout=60)
        if resp.status_code == 429:
            logger.warning("Gemini reranking skipped due to rate limit (429)")
            return {}
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        logger.warning("Gemini reranking skipped due to API error: %s", exc)
        return {}

    text = _extract_text(payload)
    if not text:
        return {}

    parsed = _parse_json_block(text)
    if not isinstance(parsed, list):
        return {}

    output: dict[str, dict[str, Any]] = {}
    for item in parsed:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url", "")).strip()
        if not url:
            continue

        raw_delta = item.get("fit_delta", 0)
        try:
            delta = int(raw_delta)
        except (TypeError, ValueError):
            delta = 0
        delta = max(-20, min(20, delta))

        reason = str(item.get("ai_reason", "")).strip()
        output[url] = {"fit_delta": delta, "ai_reason": reason}

    return output


def _build_prompt(candidates: list[dict[str, Any]]) -> str:
    return (
        "You are a grant-fit evaluator.\n"
        "Ablestate profile:\n"
        f"{profile_text()}\n"
        "Rules:\n"
        "- Favor opportunities likely to accept male Ugandan founder in EdTech/JobTech.\n"
        "- Penalize strict female-only, youth-only, or <=3 year startup rules.\n"
        "- Penalize high-revenue requirements.\n"
        "- Return only JSON array, no markdown.\n"
        "- For each candidate return: url, fit_delta (-20 to +20), ai_reason (max 18 words).\n\n"
        f"Candidates:\n{json.dumps(candidates, ensure_ascii=True)}"
    )


def _extract_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates", [])
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    texts = [p.get("text", "") for p in parts if isinstance(p, dict)]
    return "\n".join(texts).strip()


def _parse_json_block(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*", "", text).strip()
        text = re.sub(r"```$", "", text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    m = re.search(r"\[.*\]", text, flags=re.DOTALL)
    if not m:
        return None

    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
