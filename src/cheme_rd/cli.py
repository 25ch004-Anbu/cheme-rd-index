"""Command-line interface for the Chemical Engineering R&D automation hub."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cheme_rd.audit import (
    audit_repositories,
    export_daily_log_markdown,
    generate_portfolio_dashboard,
)
from cheme_rd.db import (
    add_daily_log,
    connect_db,
    fetch_summary,
    sync_projects,
    update_project_status,
)
from cheme_rd.parser import load_projects


def _default_paths() -> tuple[Path, Path, Path]:
    repo_root = Path(__file__).resolve().parents[2]
    workspace_root = repo_root.parents[1]
    return workspace_root, repo_root / "data" / "rd_ecosystem.db", repo_root


def main(argv: list[str] | None = None) -> int:
    workspace_root, default_db, repo_root = _default_paths()
    parser = argparse.ArgumentParser(prog="cheme-rd", description="ChemE R&D Portfolio Hub")
    parser.add_argument("--db", type=Path, default=default_db)
    parser.add_argument("--planning-dir", type=Path, default=workspace_root)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sync", help="Sync 72 projects from planning markdown into SQLite")
    sub.add_parser("status", help="Show JSON portfolio summary")
    p_set = sub.add_parser("set-status", help="Update project status and repo link")
    p_set.add_argument("project_id")
    p_set.add_argument("status")
    p_set.add_argument("--repo", default=None)

    p_log = sub.add_parser("log", help="Append verified daily engineering log entry")
    p_log.add_argument("--project", required=True)
    p_log.add_argument("--objective", required=True)
    p_log.add_argument("--work", required=True)
    p_log.add_argument("--files", required=True)
    p_log.add_argument("--tests", required=True)
    p_log.add_argument("--results", required=True)
    p_log.add_argument("--next", required=True)
    p_log.add_argument("--date", default=None)

    p_audit = sub.add_parser("verify-repos", help="Audit sibling repos for CI, docs & secrets")
    p_audit.add_argument("--repos-root", type=Path, default=workspace_root / "repos")

    sub.add_parser("report", help="Generate PORTFOLIO_DASHBOARD.md, DAILY_LOG.md, and chart")

    args = parser.parse_args(argv)
    conn = connect_db(args.db)

    if args.cmd == "sync":
        projects = load_projects(args.planning_dir)
        n = sync_projects(conn, projects)
        print(json.dumps({"synced_projects": n, "db": str(args.db)}, indent=2))
    elif args.cmd == "status":
        print(json.dumps(fetch_summary(conn), indent=2))
    elif args.cmd == "set-status":
        update_project_status(conn, args.project_id, args.status, args.repo)
        print(json.dumps({"updated": args.project_id, "status": args.status, "repo": args.repo}))
    elif args.cmd == "log":
        row_id = add_daily_log(
            conn, args.project, args.objective, args.work,
            args.files, args.tests, args.results, args.next, args.date,
        )
        export_daily_log_markdown(conn, repo_root / "DAILY_LOG.md")
        print(json.dumps({"log_id": row_id, "project": args.project}))
    elif args.cmd == "verify-repos":
        results = audit_repositories(args.repos_root)
        print(json.dumps(results, indent=2))
        return 0 if all(bool(r["passed"]) for r in results) else 1
    elif args.cmd == "report":
        export_daily_log_markdown(conn, repo_root / "DAILY_LOG.md")
        info = generate_portfolio_dashboard(
            conn, repo_root / "PORTFOLIO_DASHBOARD.md", repo_root / "results" / "portfolio_overview.png"
        )
        print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
