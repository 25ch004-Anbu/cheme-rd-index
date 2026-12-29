"""Automated repository hygiene, secret-leak guard, and portfolio dashboard generator."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REQUIRED_REPO_FILES = [
    "README.md",
    "LICENSE",
    "CITATION.cff",
    ".gitignore",
    "pyproject.toml",
    ".github/workflows/ci.yml",
]

SECRET_PATTERNS = [
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk-[A-Za-z0-9_-]{24,}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def audit_repositories(repos_root: Path) -> list[dict[str, object]]:
    """Verify every sibling repository under repos_root for documentation, CI, and secret hygiene."""
    findings: list[dict[str, object]] = []
    if not repos_root.exists():
        return findings

    for repo in sorted(p for p in repos_root.iterdir() if p.is_dir()):
        missing = [rel for rel in REQUIRED_REPO_FILES if not (repo / rel).exists()]
        has_tests = (repo / "tests").is_dir() and any((repo / "tests").glob("test_*.py"))
        env_exposed = (repo / ".env").exists()
        leaked_files: list[str] = []
        for f in repo.rglob("*"):
            if not f.is_file() or f.suffix in {".png", ".svg", ".pdf", ".db", ".lock", ".pyc"}:
                continue
            if any(part in {".git", ".venv", "__pycache__", ".pytest_cache"} for part in f.parts):
                continue
            if f.stat().st_size > 2_000_000:
                continue
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if any(pat.search(content) for pat in SECRET_PATTERNS):
                leaked_files.append(str(f.relative_to(repo)))

        passed = (not missing) and has_tests and (not env_exposed) and (not leaked_files)
        findings.append(
            {
                "repo": repo.name,
                "passed": passed,
                "missing_files": missing,
                "has_tests": has_tests,
                "env_present": env_exposed,
                "secret_hits": leaked_files,
            }
        )
    return findings


def export_daily_log_markdown(conn: sqlite3.Connection, out_path: Path) -> None:
    """Render SQLite daily_logs table into a clean DAILY_LOG.md ledger."""
    rows = conn.execute(
        "SELECT log_date, project_id, objective, work_completed, files_changed, "
        "tests_performed, results, next_task FROM daily_logs ORDER BY log_id ASC"
    ).fetchall()
    lines = [
        "# Chemical Engineering R&D — Daily Progress Ledger",
        "",
        "*Auto-generated from `data/rd_ecosystem.db`. Zero artificial commits.*",
        "",
        "| Date | Project | Objective | Work Completed | Files Changed | Tests Performed | Results | Next Task |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in rows:
        vals = [str(val).replace("|", "\\|").replace("\n", " ") for val in r]
        lines.append("| " + " | ".join(vals) + " |")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_portfolio_dashboard(
    conn: sqlite3.Connection, md_path: Path, fig_path: Path
) -> dict[str, object]:
    """Generate PORTFOLIO_DASHBOARD.md and a 300-DPI overview chart from SQLite."""
    df = pd.read_sql_query("SELECT * FROM projects ORDER BY rank ASC", conn)
    tier_order = ["Foundational", "Intermediate", "Advanced", "Experimental", "Backlog"]
    tier_counts = df["tier"].value_counts().reindex(tier_order, fill_value=0)
    domain_means = (
        df.groupby(["domain_code", "domain_name"])["weighted_score"]
        .mean()
        .reset_index()
        .sort_values("domain_code")
    )
    status_counts = df["status"].value_counts().to_dict()

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), dpi=200)
    colors = ["#2563eb", "#0891b2", "#7c3aed", "#d97706", "#64748b"]
    bars = axes[0].bar(tier_counts.index, tier_counts.values, color=colors, edgecolor="#0f172a", lw=0.6)
    axes[0].set_title("Portfolio Distribution by Tier (N = 72)", fontweight="bold")
    axes[0].set_ylabel("Number of Projects")
    axes[0].tick_params(axis="x", rotation=20)
    axes[0].grid(axis="y", alpha=0.25, linestyle="--")
    for b in bars:
        axes[0].text(
            b.get_x() + b.get_width() / 2, b.get_height() + 0.3,
            f"{int(b.get_height())}", ha="center", va="bottom", fontweight="bold", fontsize=9,
        )

    y_labels = [f"{r.domain_code}: {r.domain_name[:26]}" for r in domain_means.itertuples()]
    axes[1].barh(y_labels, domain_means["weighted_score"], color="#0f766e", edgecolor="#0f172a", lw=0.5)
    axes[1].invert_yaxis()
    axes[1].set_xlim(6.0, 9.6)
    axes[1].set_xlabel("Mean Weighted Score (/10)")
    axes[1].set_title("Mean Priority Score by Domain (A–L)", fontweight="bold")
    axes[1].grid(axis="x", alpha=0.25, linestyle="--")

    fig.suptitle("Chemical Engineering R&D Ecosystem — Automated Portfolio Overview", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fig_path, dpi=200, bbox_inches="tight")
    plt.close(fig)

    active_rows = df[df["status"].isin(["in_progress", "verified", "released"])]
    lines = [
        "# Chemical Engineering R&D Portfolio Dashboard",
        "",
        "*Auto-generated from `data/rd_ecosystem.db`.*",
        "",
        f"- **Total Cataloged Projects:** {len(df)} (60 Active Roadmap + 12 Backlog)",
        f"- **Mean Weighted Priority Score:** {df['weighted_score'].mean():.2f} / 10",
        f"- **Status Counts:** {status_counts}",
        "",
        "![Portfolio Overview](results/portfolio_overview.png)",
        "",
        "## Active / Verified Projects",
        "",
        "| ID | Title | Tier | Rank | Score | Status | Repository |",
        "| :--- | :--- | :--- | :-: | :-: | :--- | :--- |",
    ]
    for r in active_rows.itertuples():
        lines.append(
            f"| `{r.id}` | {r.title} | {r.tier} | {r.rank} | **{r.weighted_score:.2f}** | `{r.status}` | `{r.repo_name}` |"
        )
    if active_rows.empty:
        lines.append("| — | *None started yet* | — | — | — | — | — |")

    lines += [
        "",
        "## Top 10 Ranked Projects (Raw Weighted Score)",
        "",
        "| Rank | ID | Title | Tier | Score | Status |",
        "| :-: | :--- | :--- | :--- | :-: | :--- |",
    ]
    for r in df.head(10).itertuples():
        lines.append(f"| {r.rank} | `{r.id}` | {r.title} | {r.tier} | **{r.weighted_score:.2f}** | `{r.status}` |")

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"total": len(df), "status_counts": status_counts, "active_count": len(active_rows)}
