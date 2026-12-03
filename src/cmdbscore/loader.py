"""Read CSV and JSON exports of configuration items and relationships."""

from __future__ import annotations

import csv
import io
import json
import os
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .config import norm_key
from .errors import LoadError

csv.field_size_limit(2**30)

TABLE_EXTENSIONS = (".csv", ".json")
LIST_KEYS = ("result", "records", "items", "data", "rows")


def cell_value(value: Any) -> str:
    """Turn a CSV cell or JSON value into the trimmed string the checks work on."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        inner = cell_value(value.get("value"))
        return inner if inner else cell_value(value.get("display_value"))
    return ""


def parse_csv(text: str) -> list[dict[str, str]]:
    """Parse CSV text into rows keyed by normalised header. Blank rows are skipped."""
    text = text.removeprefix("\ufeff")
    reader = csv.reader(io.StringIO(text, newline=""))
    header: list[str] | None = None
    rows: list[dict[str, str]] = []
    for cells in reader:
        if not any(cell.strip() for cell in cells):
            continue
        if header is None:
            header = [norm_key(c) for c in cells]
            continue
        row: dict[str, str] = {}
        for i, key in enumerate(header):
            if key and key not in row:
                row[key] = cells[i].strip() if i < len(cells) else ""
        rows.append(row)
    return rows


def parse_json_records(text: str) -> list[dict[str, str]]:
    """Parse a JSON list of objects, or an object wrapping one (such as the Table API result)."""
    text = text.removeprefix("\ufeff")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LoadError(f"not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        for key in LIST_KEYS:
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise LoadError("JSON object has no list under result, records, items, data or rows")
    if not isinstance(data, list):
        raise LoadError("JSON must be a list of objects")
    rows: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            raise LoadError("JSON list must contain objects only")
        row: dict[str, str] = {}
        for key, value in item.items():
            nk = norm_key(key)
            if nk and nk not in row:
                row[nk] = cell_value(value)
        if any(row.values()):
            rows.append(row)
    return rows


def parse_table(name: str, text: str) -> list[dict[str, str]]:
    """Parse one export by its extension; unknown extensions are sniffed."""
    lower = name.lower()
    if lower.endswith(".json"):
        return parse_json_records(text)
    if lower.endswith(".csv"):
        return parse_csv(text)
    first = text.lstrip("\ufeff \r\n\t")[:1]
    return parse_json_records(text) if first in ("[", "{") else parse_csv(text)


def stem_of(name: str) -> str:
    base = os.path.basename(name)
    dot = base.rfind(".")
    return base[:dot] if dot > 0 else base


def _column_union(rows: Sequence[dict[str, str]]) -> list[str]:
    seen: dict[str, bool] = {}
    for row in rows:
        for key in row:
            seen[key] = True
    return list(seen)


def build_inventory(files: Sequence[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    """Build the inventory from files given as ``{"name", "text", "kind"?}``.

    ``kind`` is ``"ci"`` or ``"rel"``; without it the kind is detected from the file name and
    columns. Returns ``cis``, ``rels``, ``has_relationships``, ``warnings`` and ``columns``
    (the column names seen per class).
    """
    rc = cfg["relationship_columns"]
    parent_col, child_col, type_col = (norm_key(rc[k]) for k in ("parent", "child", "type"))
    colmap = {k: norm_key(v) for k, v in cfg["columns"].items()}

    def col(field: str) -> str:
        return colmap.get(field, norm_key(field))

    warnings: list[str] = []
    cis: list[dict[str, Any]] = []
    rels: list[dict[str, str]] = []
    columns: dict[str, dict[str, bool]] = {}
    seen_ids: dict[str, bool] = {}
    has_rel = False

    for entry in files:
        name = entry["name"]
        base = os.path.basename(name)
        try:
            rows = parse_table(name, entry["text"])
        except LoadError as exc:
            raise LoadError(f"{base}: {exc}") from exc
        cols = _column_union(rows)
        kind = entry.get("kind")
        if kind is None:
            is_rel = stem_of(name).lower().startswith("cmdb_rel") or (
                parent_col in cols and child_col in cols and col("name") not in cols
            )
            kind = "rel" if is_rel else "ci"
        if kind == "rel":
            has_rel = True
            for row in rows:
                rels.append(
                    {
                        "parent": row.get(parent_col, ""),
                        "child": row.get(child_col, ""),
                        "type": row.get(type_col, ""),
                    }
                )
            continue
        stem = stem_of(name)
        for number, row in enumerate(rows, 1):
            cls = row.get(col("sys_class_name"), "") or stem
            cid = row.get(col("sys_id"), "")
            cname = row.get(col("name"), "")
            if cid:
                if cid in seen_ids:
                    warnings.append(f"Duplicate sys_id '{cid}' in {base}; kept the first record")
                    continue
                seen_ids[cid] = True
            key = cid or cname or f"{base}#{number}"
            cis.append({"idx": len(cis), "id": key, "name": cname or key, "cls": cls, "row": row})
            seen = columns.setdefault(cls.lower(), {})
            for c in cols:
                seen[c] = True
    return {
        "cis": cis,
        "rels": rels,
        "has_relationships": has_rel,
        "warnings": warnings,
        "columns": {k: list(v) for k, v in columns.items()},
    }


def collect_paths(paths: Iterable[str]) -> list[str]:
    """Expand folders into their CSV and JSON files (sorted, not recursive)."""
    out: list[str] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            found = sorted(
                (c for c in p.iterdir() if c.is_file() and c.suffix.lower() in TABLE_EXTENSIONS),
                key=lambda c: c.name,
            )
            if not found:
                raise LoadError(f"{raw}: no .csv or .json files found")
            out.extend(str(c) for c in found)
        elif p.is_file():
            out.append(str(p))
        else:
            raise LoadError(f"{raw}: no such file or folder")
    return out


def read_files(paths: Iterable[str], kind: str | None = None) -> list[dict[str, Any]]:
    files = []
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise LoadError(f"{path}: cannot read file ({exc})") from exc
        entry: dict[str, Any] = {"name": path, "text": text}
        if kind:
            entry["kind"] = kind
        files.append(entry)
    return files


def load_inventory(
    paths: Sequence[str],
    cfg: dict[str, Any],
    relationships: Sequence[str] = (),
) -> tuple[dict[str, Any], int]:
    """Read CI exports (files or folders) and optional relationship exports from disk."""
    files = read_files(collect_paths(paths))
    files += read_files(collect_paths(relationships), kind="rel")
    inventory = build_inventory(files, cfg)
    return inventory, len(files)
