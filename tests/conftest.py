from __future__ import annotations

import csv
import io
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cmdbscore.config import default_config  # noqa: E402
from cmdbscore.loader import build_inventory  # noqa: E402
from cmdbscore.scoring import score_inventory  # noqa: E402

EXAMPLES = ROOT / "examples"
AS_OF = "2026-12-01"
FRESH = "2026-11-20 10:00:00"


def csv_text(rows: list[dict[str, str]]) -> str:
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return buffer.getvalue()


def ci(name: str, **fields: str) -> dict[str, str]:
    """A healthy server row; keyword arguments override or add fields."""
    row = {
        "sys_id": f"id-{name}",
        "name": name,
        "sys_class_name": "cmdb_ci_server",
        "install_status": "Installed",
        "owned_by": "Avery Stone",
        "last_discovered": FRESH,
        "ip_address": "192.0.2.10",
        "serial_number": f"SN-{name}",
        "os": "Linux",
        "manufacturer": "Acme Compute",
        "model_id": "AC-1",
        "location": "DC-East",
        "dns_domain": "example.com",
        "environment": "Production",
    }
    row.update(fields)
    return row


def make_config(**overrides: Any) -> dict[str, Any]:
    from cmdbscore.config import merge_config

    return merge_config(default_config(), overrides)


def run(
    rows: list[dict[str, str]],
    rels: list[tuple[str, str]] | None = None,
    cfg: dict[str, Any] | None = None,
    as_of: str = AS_OF,
    filename: str = "cmdb_ci_server.csv",
) -> dict[str, Any]:
    cfg = cfg or default_config()
    files = [{"name": filename, "text": csv_text(rows)}]
    if rels is not None:
        text = csv_text([{"parent": p, "child": c, "type": "Depends on::Used by"} for p, c in rels])
        if not rels:
            text = "parent,child,type\n"
        files.append({"name": "cmdb_rel_ci.csv", "text": text})
    return score_inventory(build_inventory(files, cfg), cfg, as_of)


def dim(result: dict[str, Any], name: str) -> dict[str, Any]:
    return next(d for d in result["dimensions"] if d["id"] == name)


def codes_for(result: dict[str, Any], name: str, dimension: str | None = None) -> list[str]:
    for item in result["failing"]:
        if item["name"] == name:
            return [
                i["code"]
                for i in item["issues"]
                if dimension is None or i["dimension"] == dimension
            ]
    return []


ONLY = {
    "completeness": 0,
    "duplicates": 0,
    "staleness": 0,
    "orphans": 0,
    "correctness": 0,
    "csdm": 0,
}


def only(dimension: str) -> dict[str, Any]:
    weights = dict(ONLY)
    weights[dimension] = 1
    return make_config(weights=weights)


@pytest.fixture
def examples() -> Path:
    return EXAMPLES
