"""Render a result as a terminal table, JSON, Markdown, self-contained HTML or CSV."""

from __future__ import annotations

import csv
import html
import io
import json
from typing import Any

from .config import DIMENSION_LABELS, DIMENSIONS, load_codes

CSV_COLUMNS = [
    "subject_type",
    "ci_id",
    "name",
    "class",
    "ci_score",
    "dimension",
    "severity",
    "code",
    "reason",
    "remediation",
]


def to_json(result: dict[str, Any]) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False) + "\n"


def _safe_cell(text: str) -> str:
    """Neutralise values a spreadsheet would run as a formula."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def failing_rows(result: dict[str, Any]) -> list[list[str]]:
    codes = load_codes()
    rows = []
    for item in result["failing"]:
        score = "" if item["score"] is None else f"{item['score']:.1f}"
        for issue in item["issues"]:
            rows.append(
                [
                    item["subject_type"],
                    _safe_cell(item["ci_id"]),
                    _safe_cell(item["name"]),
                    _safe_cell(item["class"]),
                    score,
                    issue["dimension"],
                    issue["severity"],
                    issue["code"],
                    _safe_cell(issue["message"]),
                    codes[issue["code"]]["remediation"],
                ]
            )
    return rows


def to_failing_csv(result: dict[str, Any]) -> str:
    """One row per issue, worst CIs first, for working through remediation in a spreadsheet."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    writer.writerows(failing_rows(result))
    return buffer.getvalue()


def _fmt(score: float) -> str:
    return f"{score:.1f}"


def _table(headers: list[str], rows: list[list[str]], right: set[int]) -> list[str]:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: list[str]) -> str:
        parts = [
            c.rjust(widths[i]) if i in right else c.ljust(widths[i]) for i, c in enumerate(cells)
        ]
        return "  ".join(parts).rstrip()

    return [line(headers)] + [line(r) for r in rows]


def _clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def to_table(result: dict[str, Any], top: int = 15) -> str:
    s = result["summary"]
    out = [
        f"CMDB health {_fmt(s['overall'])} / 100 (grade {s['grade']}), as of {result['as_of']}",
        f"{s['ci_count']} CIs in {s['class_count']} classes, {s['relationship_count']} "
        f"relationships; {s['failing_cis']} CIs have issues ({s['issue_count']} issues in all)",
        "",
    ]
    rows = [
        [d["label"], f"{d['weight']:g}", _fmt(d["score"]), str(d["items"]), str(d["failing"])]
        for d in result["dimensions"]
    ]
    out += _table(["DIMENSION", "WEIGHT", "SCORE", "ITEMS", "FAILING"], rows, {1, 2, 3, 4})
    out.append("")
    present = [d["id"] for d in result["dimensions"]]
    headers = ["CLASS", "CIS", "OVERALL"] + [
        DIMENSION_LABELS[d].split()[0].upper() for d in present
    ]
    rows = []
    for c in result["classes"]:
        row = [c["class"], str(c["ci_count"]), _fmt(c["overall"])]
        row += [_fmt(c["scores"][d]) if d in c["scores"] else "-" for d in present]
        rows.append(row)
    out += _table(headers, rows, set(range(1, len(headers))))
    failing = result["failing"]
    if failing:
        out += ["", f"Lowest-scoring items (showing {min(top, len(failing))} of {len(failing)}):"]
        rows = []
        for item in failing[:top]:
            first = item["issues"][0]["message"]
            extra = len(item["issues"]) - 1
            note = _clip(first, 70) + (f" (+{extra} more)" if extra else "")
            score = "-" if item["score"] is None else _fmt(item["score"])
            rows.append([score, _clip(item["name"] or item["ci_id"], 28), item["class"], note])
        out += _table(["SCORE", "NAME", "CLASS", "FIRST ISSUE"], rows, {0})
    if result["warnings"]:
        out += ["", "Warnings:"] + [f"  - {w}" for w in result["warnings"]]
    return "\n".join(out) + "\n"


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def to_markdown(result: dict[str, Any], top: int = 25) -> str:
    s = result["summary"]
    lines = [
        "## CMDB health report",
        "",
        f"**Overall score: {_fmt(s['overall'])} / 100 (grade {s['grade']})**, as of {result['as_of']}.",
        f"{s['ci_count']} CIs in {s['class_count']} classes and {s['relationship_count']} "
        f"relationships; {s['failing_cis']} CIs have issues ({s['issue_count']} issues in all).",
        "",
        "### Dimensions",
        "",
        "| Dimension | Weight | Score | Items | Failing |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for d in result["dimensions"]:
        lines.append(
            f"| {d['label']} | {d['weight']:g} | {_fmt(d['score'])} | {d['items']} | {d['failing']} |"
        )
    present = [d["id"] for d in result["dimensions"]]
    lines += [
        "",
        "### Classes",
        "",
        "| Class | CIs | Overall | " + " | ".join(DIMENSION_LABELS[d] for d in present) + " |",
        "| --- | ---: | ---: |" + " ---: |" * len(present),
    ]
    for c in result["classes"]:
        cells = [_fmt(c["scores"][d]) if d in c["scores"] else "-" for d in present]
        lines.append(
            f"| {_md(c['class'])} | {c['ci_count']} | {_fmt(c['overall'])} | "
            + " | ".join(cells)
            + " |"
        )
    failing = result["failing"]
    if failing:
        shown = min(top, len(failing))
        lines += [
            "",
            f"### Lowest-scoring items ({shown} of {len(failing)})",
            "",
            "| Score | Name | Class | Issues |",
            "| ---: | --- | --- | --- |",
        ]
        for item in failing[:top]:
            score = "-" if item["score"] is None else _fmt(item["score"])
            messages = "; ".join(i["message"] for i in item["issues"][:3])
            extra = len(item["issues"]) - 3
            if extra > 0:
                messages += f"; and {extra} more"
            lines.append(
                f"| {score} | {_md(item['name'] or item['ci_id'])} | {_md(item['class'])} | "
                f"{_md(messages)} |"
            )
    if result["warnings"]:
        lines += ["", "### Warnings", ""] + [f"- {_md(w)}" for w in result["warnings"]]
    lines.append("")
    return "\n".join(lines)


_HTML_CSS = """
:root{color-scheme:light dark;--bg:#fff;--ink:#1c2430;--muted:#5b6778;--line:#d9dee6;
--panel:#f5f7fa;--good:#2e8b57;--mid:#c98a0a;--bad:#c4402f}
@media (prefers-color-scheme:dark){:root{--bg:#11151c;--ink:#e9edf3;--muted:#94a0b2;
--line:#2a3340;--panel:#181e28;--good:#4caf6a;--mid:#e8a317;--bad:#e5604d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:28px 20px 60px}
h1{margin:0 0 4px;font-size:1.7rem}h2{margin:30px 0 10px;font-size:1.1rem}
.muted{color:var(--muted)}.score{font-size:3rem;font-weight:700;line-height:1}
.hero{display:flex;gap:24px;align-items:center;flex-wrap:wrap;background:var(--panel);
border:1px solid var(--line);border-radius:12px;padding:18px 22px}
table{width:100%;border-collapse:collapse;font-size:.92rem}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-size:.74rem;text-transform:uppercase;letter-spacing:.05em}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.bar{height:8px;border-radius:4px;background:var(--line);min-width:90px}
.bar i{display:block;height:100%;border-radius:4px}
.good{color:var(--good)}.mid{color:var(--mid)}.bad{color:var(--bad)}
.tag{display:inline-block;padding:0 7px;border-radius:9px;font-size:.75rem;border:1px solid var(--line)}
.sev-high{color:var(--bad)}.sev-medium{color:var(--mid)}
.wrap{overflow-x:auto}
"""


def _tone(score: float) -> str:
    return "good" if score >= 80 else "mid" if score >= 60 else "bad"


def _bar(score: float) -> str:
    colour = {"good": "var(--good)", "mid": "var(--mid)", "bad": "var(--bad)"}[_tone(score)]
    return f'<div class="bar"><i style="width:{score:.1f}%;background:{colour}"></i></div>'


def to_html(result: dict[str, Any], max_rows: int = 500) -> str:
    esc = html.escape
    s = result["summary"]
    present = [d["id"] for d in result["dimensions"]]
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>CMDB health report</title>",
        f"<style>{_HTML_CSS}</style></head><body><main>",
        "<h1>CMDB health report</h1>",
        f'<p class="muted">As of {esc(result["as_of"])}. Generated by cmdbscore {esc(result["version"])}. '
        "Everything in this file was computed locally.</p>",
        '<div class="hero">',
        f'<div><div class="score {_tone(s["overall"])}">{_fmt(s["overall"])}</div>'
        f'<div class="muted">out of 100, grade {esc(s["grade"])}</div></div>',
        f'<div class="muted">{s["ci_count"]} CIs in {s["class_count"]} classes<br>'
        f"{s['relationship_count']} relationships<br>"
        f"{s['failing_cis']} CIs with issues ({s['issue_count']} issues)</div></div>",
        "<h2>Dimensions</h2>",
        '<div class="wrap"><table><thead><tr><th>Dimension</th><th class="n">Weight</th>'
        '<th class="n">Score</th><th></th><th class="n">Items</th><th class="n">Failing</th></tr>'
        "</thead><tbody>",
    ]
    for d in result["dimensions"]:
        parts.append(
            f'<tr><td>{esc(d["label"])}</td><td class="n">{d["weight"]:g}</td>'
            f'<td class="n {_tone(d["score"])}">{_fmt(d["score"])}</td><td>{_bar(d["score"])}</td>'
            f'<td class="n">{d["items"]}</td><td class="n">{d["failing"]}</td></tr>'
        )
    parts.append("</tbody></table></div><h2>Classes</h2>")
    parts.append(
        '<div class="wrap"><table><thead><tr><th>Class</th><th class="n">CIs</th>'
        '<th class="n">Overall</th>'
        + "".join(f'<th class="n">{esc(DIMENSION_LABELS[d])}</th>' for d in present)
        + "</tr></thead><tbody>"
    )
    for c in result["classes"]:
        cells = "".join(
            f'<td class="n {_tone(c["scores"][d])}">{_fmt(c["scores"][d])}</td>'
            if d in c["scores"]
            else '<td class="n muted">-</td>'
            for d in present
        )
        parts.append(
            f'<tr><td>{esc(c["class"])}</td><td class="n">{c["ci_count"]}</td>'
            f'<td class="n {_tone(c["overall"])}">{_fmt(c["overall"])}</td>{cells}</tr>'
        )
    parts.append("</tbody></table></div>")
    failing = result["failing"]
    parts.append(f"<h2>Failing items ({len(failing)})</h2>")
    if failing:
        parts.append(
            '<div class="wrap"><table><thead><tr><th class="n">Score</th><th>Name</th>'
            "<th>Class</th><th>Issues</th></tr></thead><tbody>"
        )
        for item in failing[:max_rows]:
            score = "-" if item["score"] is None else _fmt(item["score"])
            issues = "".join(
                f'<div><span class="tag sev-{esc(i["severity"])}">{esc(i["dimension"])}</span> '
                f"{esc(i['message'])}</div>"
                for i in item["issues"]
            )
            parts.append(
                f'<tr><td class="n">{score}</td><td>{esc(item["name"] or item["ci_id"])}</td>'
                f"<td>{esc(item['class'])}</td><td>{issues}</td></tr>"
            )
        parts.append("</tbody></table></div>")
        if len(failing) > max_rows:
            parts.append(
                f'<p class="muted">Showing the first {max_rows}. Use the CSV output for the full list.</p>'
            )
    else:
        parts.append('<p class="muted">Nothing failed.</p>')
    if result["warnings"]:
        parts.append("<h2>Warnings</h2><ul>")
        parts += [f"<li>{esc(w)}</li>" for w in result["warnings"]]
        parts.append("</ul>")
    parts.append("</main></body></html>\n")
    return "\n".join(parts)


__all__ = [
    "DIMENSIONS",
    "failing_rows",
    "to_failing_csv",
    "to_html",
    "to_json",
    "to_markdown",
    "to_table",
]
