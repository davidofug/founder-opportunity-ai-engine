from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from donor_agent.models import ACTIVE_STATUSES, ALL_STATUSES, Opportunity


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    source TEXT NOT NULL,
    snippet TEXT NOT NULL,
    query_text TEXT NOT NULL,
    discovered_at TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    fit_score INTEGER NOT NULL,
    fit_label TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    deadline_hint TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    inserted_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    error_text TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS bot_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def upsert_opportunity(conn: sqlite3.Connection, opp: Opportunity) -> str:
    now = datetime.now(timezone.utc).isoformat()
    row = conn.execute("SELECT id FROM opportunities WHERE url = ?", (opp.url,)).fetchone()

    payload = (
        opp.title,
        opp.source,
        opp.snippet,
        opp.query,
        opp.discovered_at.isoformat(),
        now,
        opp.fit_score,
        opp.fit_label,
        json.dumps(opp.reasons),
        opp.deadline_hint,
        opp.url,
    )

    if row:
        conn.execute(
            """
            UPDATE opportunities
            SET title = ?,
                source = ?,
                snippet = ?,
                query_text = ?,
                discovered_at = ?,
                last_seen_at = ?,
                fit_score = ?,
                fit_label = ?,
                reasons_json = ?,
                deadline_hint = ?
            WHERE url = ?
            """,
            payload,
        )
        conn.commit()
        return "updated"

    conn.execute(
        """
        INSERT INTO opportunities (
            url, title, source, snippet, query_text, discovered_at,
            first_seen_at, last_seen_at, fit_score, fit_label, reasons_json, deadline_hint
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            opp.url,
            opp.title,
            opp.source,
            opp.snippet,
            opp.query,
            opp.discovered_at.isoformat(),
            now,
            now,
            opp.fit_score,
            opp.fit_label,
            json.dumps(opp.reasons),
            opp.deadline_hint,
        ),
    )
    conn.commit()
    return "inserted"


def set_status(conn: sqlite3.Connection, url: str, status: str, notes: str = "") -> None:
    if status not in ALL_STATUSES:
        allowed = ", ".join(sorted(ALL_STATUSES))
        raise ValueError(f"Invalid status '{status}'. Allowed: {allowed}")

    if notes:
        conn.execute(
            "UPDATE opportunities SET status = ?, notes = ? WHERE url = ?",
            (status, notes, url),
        )
    else:
        conn.execute("UPDATE opportunities SET status = ? WHERE url = ?", (status, url))
    conn.commit()


def set_status_by_id(conn: sqlite3.Connection, opportunity_id: int, status: str, notes: str = "") -> None:
    row = conn.execute("SELECT id FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()
    if not row:
        raise ValueError(f"Opportunity id {opportunity_id} was not found")

    if status not in ALL_STATUSES:
        allowed = ", ".join(sorted(ALL_STATUSES))
        raise ValueError(f"Invalid status '{status}'. Allowed: {allowed}")

    if notes:
        conn.execute(
            "UPDATE opportunities SET status = ?, notes = ? WHERE id = ?",
            (status, notes, opportunity_id),
        )
    else:
        conn.execute("UPDATE opportunities SET status = ? WHERE id = ?", (status, opportunity_id))
    conn.commit()


def get_opportunity_by_id(conn: sqlite3.Connection, opportunity_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()


def get_opportunity_by_url(conn: sqlite3.Connection, url: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM opportunities WHERE url = ?", (url,)).fetchone()


def list_report_candidates(conn: sqlite3.Connection, limit: int = 15) -> list[sqlite3.Row]:
    qmarks = ",".join("?" for _ in ACTIVE_STATUSES)
    query = f"""
        SELECT *
        FROM opportunities
        WHERE status IN ({qmarks})
        ORDER BY fit_score DESC, last_seen_at DESC
        LIMIT ?
    """
    return conn.execute(query, (*sorted(ACTIVE_STATUSES), limit)).fetchall()


def list_recent(conn: sqlite3.Connection, hours: int = 24, limit: int = 200) -> list[sqlite3.Row]:
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    return conn.execute(
        """
        SELECT *
        FROM opportunities
        WHERE discovered_at >= ?
        ORDER BY discovered_at DESC
        LIMIT ?
        """,
        (since, limit),
    ).fetchall()


def start_scan_run(conn: sqlite3.Connection) -> int:
    started_at = datetime.now(timezone.utc).isoformat()
    cur = conn.execute("INSERT INTO scan_runs (started_at) VALUES (?)", (started_at,))
    conn.commit()
    return int(cur.lastrowid)


def finish_scan_run(
    conn: sqlite3.Connection,
    run_id: int,
    discovered_count: int,
    inserted_count: int,
    updated_count: int,
    error_text: str = "",
) -> None:
    finished_at = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE scan_runs
        SET finished_at = ?,
            discovered_count = ?,
            inserted_count = ?,
            updated_count = ?,
            error_text = ?
        WHERE id = ?
        """,
        (finished_at, discovered_count, inserted_count, updated_count, error_text, run_id),
    )
    conn.commit()


def get_state(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    return str(row["value"])


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO bot_state (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )
    conn.commit()
