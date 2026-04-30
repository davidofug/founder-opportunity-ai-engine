from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo


def render_report(rows: list, period: str, timezone: str) -> str:
    now_local = datetime.now(ZoneInfo(timezone))
    header = (
        f"<b>Ablestate Funding Radar - {period.title()} Report</b>\n"
        f"<i>{now_local.strftime('%Y-%m-%d %H:%M %Z')}</i>\n\n"
    )

    if not rows:
        return header + "No active opportunities in the database yet. Run a scan first."

    lines = [header]
    lines.append(
        "Founder action note: prioritize top-fit opportunities today. Fast submissions win.\n"
    )
    lines.append("Quick updates: /applied <ID>, /not_interested <ID>, /reviewing <ID>, /status <ID> <status>\n")

    for idx, row in enumerate(rows, start=1):
        reasons = _safe_reasons(row["reasons_json"])
        reason_text = "; ".join(reasons[:2]) if reasons else "Needs manual review"
        status = row["status"]
        opp_id = row["id"] if "id" in row.keys() else "n/a"

        lines.append(f"<b>{idx}. {escape_html(row['title'])}</b>")
        lines.append(f"ID: <code>{opp_id}</code>")
        lines.append(f"Fit: <b>{row['fit_score']}/100</b> ({row['fit_label']}) | Status: <code>{status}</code>")
        lines.append(f"Why: {escape_html(reason_text)}")
        if row["deadline_hint"]:
            lines.append(f"Deadline: {escape_html(row['deadline_hint'])}")
        lines.append(f"Link: {escape_html(row['url'])}")
        lines.append("")

    lines.append("CTA: Apply quickly for high-fit opportunities before criteria change.")
    return "\n".join(lines).strip()


def render_weekly_summary(rows: list, timezone: str) -> str:
    now_local = datetime.now(ZoneInfo(timezone))
    if not rows:
        return (
            "<b>Ablestate Weekly Funding Summary</b>\n"
            f"<i>{now_local.strftime('%Y-%m-%d %H:%M %Z')}</i>\n\n"
            "No opportunities discovered this week."
        )

    high = sum(1 for r in rows if int(r["fit_score"]) >= 75)
    medium = sum(1 for r in rows if 55 <= int(r["fit_score"]) < 75)
    low = sum(1 for r in rows if int(r["fit_score"]) < 55)

    return (
        "<b>Ablestate Weekly Funding Summary</b>\n"
        f"<i>{now_local.strftime('%Y-%m-%d %H:%M %Z')}</i>\n\n"
        f"Total tracked active opportunities: <b>{len(rows)}</b>\n"
        f"High fit: <b>{high}</b>\n"
        f"Medium fit: <b>{medium}</b>\n"
        f"Low fit: <b>{low}</b>\n\n"
        "Priority: Submit high-fit applications first and keep follow-ups on applied_waiting."
    )


def _safe_reasons(raw: str) -> list[str]:
    try:
        value = json.loads(raw)
        if isinstance(value, list):
            return [str(v) for v in value]
    except Exception:
        pass
    return []


def escape_html(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
