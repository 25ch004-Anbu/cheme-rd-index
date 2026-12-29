"""Tests for cheme-rd-index registry, parser, hygiene audit, and reporting."""

from __future__ import annotations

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

PLANNING_DIR = Path(__file__).resolve().parents[3]


def test_load_all_72_projects_and_verify_weights() -> None:
    if not (PLANNING_DIR / "PROJECT_PRIORITY_MATRIX.md").exists():
        return
    projects = load_projects(PLANNING_DIR)
    assert len(projects) == 72
    tiers = {}
    for p in projects:
        tiers[p.tier] = tiers.get(p.tier, 0) + 1
    assert tiers == {
        "Foundational": 10,
        "Intermediate": 20,
        "Advanced": 20,
        "Experimental": 10,
        "Backlog": 12,
    }


def test_db_roundtrip_and_dashboard(tmp_path: Path) -> None:
    if not (PLANNING_DIR / "PROJECT_PRIORITY_MATRIX.md").exists():
        return
    db = tmp_path / "test.db"
    conn = connect_db(db)
    n = sync_projects(conn, load_projects(PLANNING_DIR))
    assert n == 72

    update_project_status(conn, "A-01", "verified", "cheme-core")
    lid = add_daily_log(
        conn, "A-01", "Test obj", "Built module", "src/a.py",
        "pytest", "all pass", "Next step", "2026-12-29",
    )
    assert lid == 1

    summary = fetch_summary(conn)
    assert summary["total"] == 72
    assert summary["log_count"] == 1
    assert summary["by_status"]["verified"] == 1

    log_md = tmp_path / "DAILY_LOG.md"
    export_daily_log_markdown(conn, log_md)
    assert "A-01" in log_md.read_text(encoding="utf-8")

    dash_md = tmp_path / "DASH.md"
    fig = tmp_path / "overview.png"
    info = generate_portfolio_dashboard(conn, dash_md, fig)
    assert info["active_count"] == 1
    assert fig.exists() and fig.stat().st_size > 10_000


def test_repo_hygiene_audit_catches_missing_and_secrets(tmp_path: Path) -> None:
    good = tmp_path / "good-repo"
    (good / "tests").mkdir(parents=True)
    (good / ".github" / "workflows").mkdir(parents=True)
    for rel in ["README.md", "LICENSE", "CITATION.cff", ".gitignore", "pyproject.toml", ".github/workflows/ci.yml"]:
        (good / rel).write_text("clean\n", encoding="utf-8")
    (good / "tests" / "test_ok.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

    bad = tmp_path / "bad-repo"
    bad.mkdir()
    (bad / ".env").write_text("DUMMY=1\n", encoding="utf-8")
    fake_tok = "ghp_" + "A" * 24
    (bad / "notes.txt").write_text(fake_tok, encoding="utf-8")

    res = {r["repo"]: r for r in audit_repositories(tmp_path)}
    assert res["good-repo"]["passed"] is True
    assert res["bad-repo"]["passed"] is False
    assert res["bad-repo"]["env_present"] is True
    assert "notes.txt" in res["bad-repo"]["secret_hits"]
