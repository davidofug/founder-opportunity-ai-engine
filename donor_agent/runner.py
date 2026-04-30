from __future__ import annotations

import logging

from donor_agent.config import Settings
from donor_agent.db import (
    finish_scan_run,
    init_db,
    list_recent,
    list_report_candidates,
    set_status,
    start_scan_run,
    upsert_opportunity,
)
from donor_agent.discovery import discover_opportunities
from donor_agent.llm import rerank_with_gemini
from donor_agent.report import render_report, render_weekly_summary
from donor_agent.scoring import score_opportunity
from donor_agent.telegram_bot import send_message

logger = logging.getLogger(__name__)


def run_scan(settings: Settings, conn) -> dict[str, int]:
    init_db(conn)
    run_id = start_scan_run(conn)

    discovered = inserted = updated = 0
    error_text = ""

    try:
        opportunities = discover_opportunities(settings)
        discovered = len(opportunities)

        # First-pass heuristic scoring
        for i in range(len(opportunities)):
            opportunities[i] = score_opportunity(opportunities[i])

        # Optional AI reranking
        ai_input = [
            {
                "url": o.url,
                "title": o.title,
                "snippet": o.snippet,
                "fit_score": o.fit_score,
            }
            for o in opportunities
        ]
        try:
            ai_adjustments = rerank_with_gemini(settings, ai_input)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gemini reranking skipped: %s", exc)
            ai_adjustments = {}

        for opp in opportunities:
            adj = ai_adjustments.get(opp.url)
            if adj:
                opp.fit_score = max(0, min(100, opp.fit_score + int(adj.get("fit_delta", 0))))
                ai_reason = str(adj.get("ai_reason", "")).strip()
                if ai_reason:
                    opp.reasons.append(f"AI: {ai_reason}")

            result = upsert_opportunity(conn, opp)
            if result == "inserted":
                inserted += 1
            else:
                updated += 1

    except Exception as exc:  # noqa: BLE001
        error_text = str(exc)
        logger.error("scan failed: %s", exc)
        raise
    finally:
        finish_scan_run(
            conn,
            run_id=run_id,
            discovered_count=discovered,
            inserted_count=inserted,
            updated_count=updated,
            error_text=error_text,
        )

    return {
        "discovered": discovered,
        "inserted": inserted,
        "updated": updated,
    }


def run_report(settings: Settings, conn, period: str = "daily", send: bool = False) -> str:
    init_db(conn)
    rows = list_report_candidates(conn)

    if period == "weekly":
        message = render_weekly_summary(rows, timezone=settings.timezone)
    else:
        message = render_report(rows, period=period, timezone=settings.timezone)

    if send:
        send_message(settings, message)

    return message


def run_weekly_summary(settings: Settings, conn, send: bool = False) -> str:
    return run_report(settings, conn, period="weekly", send=send)


def update_opportunity_status(conn, url: str, status: str, notes: str = "") -> None:
    set_status(conn, url=url, status=status, notes=notes)


def quick_recent_snapshot(conn, hours: int = 24) -> list:
    return list_recent(conn, hours=hours)
