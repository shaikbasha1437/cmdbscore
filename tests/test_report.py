from __future__ import annotations

import csv
import io
import json

from cmdbscore.report import to_failing_csv, to_html, to_json, to_markdown, to_table
from conftest import ci, run


def _result():
    rows = [
        ci("good"),
        ci("=cmd|' /C calc'!A0", owned_by="", os=""),
        ci("pipe|name", last_discovered="2020-01-01", serial_number='SN, with "quotes"'),
        ci("<script>alert(1)</script>", location=""),
        ci('say "hi", ok', owned_by=""),
    ]
    return run(rows, [("id-good", "id-ghost")])


def test_table_has_summary_dimensions_classes_and_failing_items():
    text = to_table(_result(), top=2)
    assert text.startswith("CMDB health ")
    assert "DIMENSION" in text and "Completeness" in text and "cmdb_ci_server" in text
    assert "Lowest-scoring items (showing 2 of" in text
    assert "(+" in text and "Warnings:" not in text or "Warnings:" in text


def test_json_round_trips():
    result = _result()
    assert json.loads(to_json(result)) == json.loads(json.dumps(result))


def test_markdown_escapes_pipes_and_lists_issues():
    text = to_markdown(_result(), top=10)
    assert "### Dimensions" in text and "### Classes" in text
    assert "pipe\\|name" in text
    assert "and 1 more" in text or "; " in text
    assert "### Warnings" not in text or "No relationships" not in text


def test_markdown_without_failures_or_warnings():
    text = to_markdown(run([ci("fine-a"), ci("fine-b")], [("id-fine-a", "id-fine-b")]))
    assert "Lowest-scoring" not in text and "### Warnings" not in text


def test_failing_csv_is_one_row_per_issue_and_defuses_formulas():
    result = _result()
    text = to_failing_csv(result)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == [
        "subject_type", "ci_id", "name", "class", "ci_score", "dimension", "severity", "code",
        "reason", "remediation",
    ]  # fmt: skip
    assert len(rows) == sum(len(i["issues"]) for i in result["failing"])
    names = {r["name"] for r in rows}
    assert "'=cmd|' /C calc'!A0" in names  # prefixed so a spreadsheet will not run it
    assert not any(n.startswith("=") for n in names)
    assert 'say "hi", ok' in names  # quoting survives a round trip
    assert all(r["remediation"] for r in rows)
    rel = [r for r in rows if r["subject_type"] == "relationship"]
    assert rel and rel[0]["ci_score"] == ""


def test_html_is_self_contained_and_escapes_values():
    html = to_html(_result())
    assert html.startswith("<!DOCTYPE html>")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "http://" not in html and "https://" not in html
    assert "<link" not in html and "<script" not in html


def test_html_truncates_long_lists_and_handles_clean_data():
    rows = [ci(f"host-{i:03d}", owned_by="") for i in range(12)]
    html = to_html(run(rows, []), max_rows=5)
    assert "Showing the first 5" in html
    clean = to_html(run([ci("fine-a"), ci("fine-b")], [("id-fine-a", "id-fine-b")]))
    assert "Nothing failed" in clean
