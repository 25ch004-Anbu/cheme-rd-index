"""SQLite registry for Chemical Engineering projects and daily progress logs."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from cheme_rd.parser import ProjectRecord

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    domain_code TEXT NOT NULL,
    domain_name TEXT NOT NULL,
    title TEXT NOT NULL,
    tier TEXT NOT NULL,
    rank INTEGER NOT NULL,
    weighted_score REAL NOT NULL,
    sd INTEGER NOT NULL, er INTEGER NOT NULL, op INTEGER NOT NULL,
    pf INTEGER NOT NULL, af INTEGER NOT NULL, ap INTEGER NOT NULL,
    rp INTEGER NOT NULL, pv INTEGER NOT NULL, sc INTEGER NOT NULL, lv INTEGER NOT NULL,
    cost_inr_text TEXT NOT NULL,
    duration_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned',
    repo_name TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS daily_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_date TEXT NOT NULL,
    project_id TEXT NOT NULL,
    objective TEXT NOT NULL,
    work_completed TEXT NOT NULL,
    files_changed TEXT NOT NULL,
    tests_performed TEXT NOT NULL,
    results TEXT NOT NULL,
    next_task TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);
"""


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Open SQLite connection and initialize schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def sync_projects(conn: sqlite3.Connection, projects: list[ProjectRecord]) -> int:
    """Upsert parsed projects while preserving existing status and repo_name fields."""
    count = 0
    with conn:
        for p in projects:
            conn.execute(
                """
                INSERT INTO projects (
                    id, domain_code, domain_name, title, tier, rank, weighted_score,
                    sd, er, op, pf, af, ap, rp, pv, sc, lv,
                    cost_inr_text, duration_text, status, repo_name
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?
                )
                ON CONFLICT(id) DO UPDATE SET
                    domain_code=excluded.domain_code,
                    domain_name=excluded.domain_name,
                    title=excluded.title,
                    tier=excluded.tier,
                    rank=excluded.rank,
                    weighted_score=excluded.weighted_score,
                    sd=excluded.sd, er=excluded.er, op=excluded.op,
                    pf=excluded.pf, af=excluded.af, ap=excluded.ap,
                    rp=excluded.rp, pv=excluded.pv, sc=excluded.sc, lv=excluded.lv,
                    cost_inr_text=excluded.cost_inr_text,
                    duration_text=excluded.duration_text
                """,
                (
                    p.id, p.domain_code, p.domain_name, p.title, p.tier, p.rank, p.weighted_score,
                    p.sd, p.er, p.op, p.pf, p.af, p.ap, p.rp, p.pv, p.sc, p.lv,
                    p.cost_inr_text, p.duration_text, p.status, p.repo_name,
                ),
            )
            count += 1
    return count


def update_project_status(
    conn: sqlite3.Connection, project_id: str, status: str, repo_name: str | None = None
) -> None:
    """Update status (planned|in_progress|verified|backlog) and optional repository mapping."""
    valid = {"planned", "in_progress", "verified", "released", "backlog"}
    if status not in valid:
        raise ValueError(f"Invalid status '{status}'. Allowed: {sorted(valid)}")
    with conn:
        if repo_name is not None:
            cur = conn.execute(
                "UPDATE projects SET status=?, repo_name=? WHERE id=?",
                (status, repo_name, project_id),
            )
        else:
            cur = conn.execute("UPDATE projects SET status=? WHERE id=?", (status, project_id))
        if cur.rowcount == 0:
            raise KeyError(f"Unknown project_id '{project_id}'")


def add_daily_log(
    conn: sqlite3.Connection,
    project_id: str,
    objective: str,
    work_completed: str,
    files_changed: str,
    tests_performed: str,
    results: str,
    next_task: str,
    log_date: str | None = None,
) -> int:
    """Record a verifiable daily engineering entry in SQLite."""
    entry_date = log_date or date.today().isoformat()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO daily_logs (
                log_date, project_id, objective, work_completed,
                files_changed, tests_performed, results, next_task
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_date, project_id, objective, work_completed,
                files_changed, tests_performed, results, next_task,
            ),
        )
        return int(cur.lastrowid)


def fetch_summary(conn: sqlite3.Connection) -> dict[str, object]:
    """Compute portfolio completion statistics by tier and status."""
    total = int(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
    by_tier = {
        r["tier"]: int(r["n"])
        for r in conn.execute("SELECT tier, COUNT(*) AS n FROM projects GROUP BY tier").fetchall()
    }
    by_status = {
        r["status"]: int(r["n"])
        for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM projects GROUP BY status"
        ).fetchall()
    }
    mean_score = float(conn.execute("SELECT AVG(weighted_score) FROM projects").fetchone()[0] or 0)
    log_count = int(conn.execute("SELECT COUNT(*) FROM daily_logs").fetchone()[0])
    return {
        "total": total,
        "mean_score": round(mean_score, 3),
        "by_tier": by_tier,
        "by_status": by_status,
        "log_count": log_count,
    }
