"""Parse the planning markdown database and priority matrix into validated records."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

DOMAIN_NAMES: dict[str, str] = {
    "A": "Process Design & Optimization",
    "B": "Reaction Engineering & Reactors",
    "C": "Biochemical & Bioprocess",
    "D": "Environmental & Wastewater",
    "E": "Renewable Energy & Fuels",
    "F": "Materials & Corrosion",
    "G": "Separations & Membranes",
    "H": "CFD & Transport Phenomena",
    "I": "Process Control & Automation",
    "J": "Waste Recovery & Circular Economy",
    "K": "Process Safety & Risk",
    "L": "ChemE Data Science & AI",
}

WEIGHTS: dict[str, float] = {
    "sd": 0.12,
    "er": 0.14,
    "op": 0.10,
    "pf": 0.12,
    "af": 0.10,
    "ap": 0.08,
    "rp": 0.12,
    "pv": 0.10,
    "sc": 0.06,
    "lv": 0.06,
}


class ProjectRecord(BaseModel):
    """Typed Chemical Engineering project specification record."""

    id: str
    domain_code: str
    domain_name: str
    title: str
    tier: str
    rank: int
    weighted_score: float = Field(ge=0.0, le=10.0)
    sd: int
    er: int
    op: int
    pf: int
    af: int
    ap: int
    rp: int
    pv: int
    sc: int
    lv: int
    cost_inr_text: str = "₹0"
    duration_text: str = ""
    status: str = "planned"
    repo_name: str = ""


def parse_idea_database(path: Path) -> dict[str, dict[str, str]]:
    """Extract titles, INR costs, and durations from PROJECT_IDEA_DATABASE.md."""
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r"^### `([A-L]-\d{2})` — (.+?) `\[Tier: ([^\]]+)\]`$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    extracted: dict[str, dict[str, str]] = {}
    for idx, match in enumerate(matches):
        pid, title, tier = match.group(1), match.group(2).strip(), match.group(3).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[start:end]
        cost_m = re.search(r"^- \*\*Estimated Cost \(INR\):\*\* (.+)$", block, re.MULTILINE)
        dur_m = re.search(r"^- \*\*Estimated Duration:\*\* (.+)$", block, re.MULTILINE)
        extracted[pid] = {
            "title": title,
            "tier_db": tier,
            "cost_inr_text": cost_m.group(1).strip().rstrip(".") if cost_m else "₹0",
            "duration_text": dur_m.group(1).strip().rstrip(".") if dur_m else "",
        }
    return extracted


def parse_priority_matrix(path: Path) -> list[dict[str, object]]:
    """Parse exact scored rows from PROJECT_PRIORITY_MATRIX.md and verify dot-product weights."""
    text = path.read_text(encoding="utf-8")
    row_re = re.compile(
        r"^\|\s*(\d+)\s*\|\s*`([A-L]-\d{2})`\s*\|\s*([A-Za-z]+)\s*\|"
        r"\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|"
        r"\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|"
        r"\s*\*\*(\d+\.\d{2})\*\*\s*\|$",
        re.MULTILINE,
    )
    rows: list[dict[str, object]] = []
    keys = list(WEIGHTS.keys())
    for m in row_re.finditer(text):
        rank = int(m.group(1))
        pid = m.group(2)
        tier = m.group(3)
        scores = [int(m.group(i)) for i in range(4, 14)]
        reported = float(m.group(14))
        recomputed = round(sum(WEIGHTS[k] * s for k, s in zip(keys, scores, strict=True)), 2)
        if abs(recomputed - reported) > 1e-6:
            raise ValueError(
                f"Weight check failed for {pid}: reported {reported} vs recomputed {recomputed}"
            )
        row: dict[str, object] = {
            "rank": rank,
            "id": pid,
            "tier": tier,
            "weighted_score": recomputed,
        }
        for k, s in zip(keys, scores, strict=True):
            row[k] = s
        rows.append(row)
    return rows


def load_projects(planning_dir: Path) -> list[ProjectRecord]:
    """Load and cross-validate all 72 projects from the planning markdown files."""
    ideas = parse_idea_database(planning_dir / "PROJECT_IDEA_DATABASE.md")
    matrix = parse_priority_matrix(planning_dir / "PROJECT_PRIORITY_MATRIX.md")
    records: list[ProjectRecord] = []
    for row in matrix:
        pid = str(row["id"])
        if pid not in ideas:
            raise ValueError(f"Project {pid} in priority matrix missing from idea database")
        domain_code = pid.split("-")[0]
        records.append(
            ProjectRecord(
                id=pid,
                domain_code=domain_code,
                domain_name=DOMAIN_NAMES[domain_code],
                title=ideas[pid]["title"],
                tier=str(row["tier"]),
                rank=int(row["rank"]),
                weighted_score=float(row["weighted_score"]),
                sd=int(row["sd"]),
                er=int(row["er"]),
                op=int(row["op"]),
                pf=int(row["pf"]),
                af=int(row["af"]),
                ap=int(row["ap"]),
                rp=int(row["rp"]),
                pv=int(row["pv"]),
                sc=int(row["sc"]),
                lv=int(row["lv"]),
                cost_inr_text=ideas[pid]["cost_inr_text"],
                duration_text=ideas[pid]["duration_text"],
            )
        )
    return records
