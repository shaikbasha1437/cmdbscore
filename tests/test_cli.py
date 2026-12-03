from __future__ import annotations

import json
import subprocess
import sys

import pytest

from cmdbscore.cli import main
from conftest import ROOT


def test_score_the_sample_in_every_format(examples, capsys, tmp_path):
    out = {k: tmp_path / f"out.{k}" for k in ("json", "md", "html", "csv")}
    code = main([
        "score", str(examples), "--as-of", "2026-12-01", "--csdm",
        "--json", str(out["json"]), "--markdown", str(out["md"]),
        "--html", str(out["html"]), "--failing-csv", str(out["csv"]),
    ])  # fmt: skip
    assert code == 0
    table = capsys.readouterr().out
    assert "CMDB health" in table and "CSDM alignment" in table
    data = json.loads(out["json"].read_text())
    assert data["summary"]["ci_count"] == 104 and data["as_of"] == "2026-12-01"
    assert out["md"].read_text().startswith("## CMDB health report")
    assert out["html"].read_text().startswith("<!DOCTYPE html>")
    assert out["csv"].read_text().startswith("subject_type,ci_id,")


@pytest.mark.parametrize("fmt", ["json", "markdown", "html", "csv", "none"])
def test_stdout_formats(examples, capsys, fmt):
    assert main(["score", str(examples), "--as-of", "2026-12-01", "--format", fmt]) == 0
    out = capsys.readouterr().out
    assert (out == "") == (fmt == "none")
    if fmt == "json":
        assert json.loads(out)["tool"] == "cmdbscore"


def test_explicit_files_and_relationship_option(examples, capsys):
    args = ["score", str(examples / "cmdb_ci_server.csv"), "-r", str(examples / "cmdb_rel_ci.csv")]
    assert main(args + ["--as-of", "2026-12-01", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["relationship_count"] == 89
    assert "orphans" in [d["id"] for d in data["dimensions"]]


def test_fail_under_and_min_dimension(examples, capsys):
    base = ["score", str(examples), "--as-of", "2026-12-01", "--format", "none"]
    assert main(base + ["--fail-under", "50"]) == 0
    assert main(base + ["--fail-under", "99"]) == 1
    assert "overall score" in capsys.readouterr().err
    assert main(base + ["--min-dimension", "staleness=90"]) == 1
    assert "staleness score" in capsys.readouterr().err
    assert main(base + ["--min-dimension", "staleness=10", "--min-dimension", "csdm=99"]) == 0
    assert main(base + ["--fail-under", "99", "--min-dimension", "duplicates=99"]) == 1
    assert capsys.readouterr().err.count("FAIL") == 2


@pytest.mark.parametrize("flag", ["nonsense=1", "staleness", "staleness=high"])
def test_bad_min_dimension(examples, capsys, flag):
    assert main(["score", str(examples), "--min-dimension", flag]) == 2
    assert "--min-dimension" in capsys.readouterr().err


def test_config_file_changes_the_result(examples, capsys, tmp_path):
    config = tmp_path / "c.yml"
    config.write_text("staleness:\n  days:\n    default: 100000\n    cmdb_ci_computer: 100000\n")
    base = ["score", str(examples), "--as-of", "2026-12-01", "--format", "json"]
    main(base)
    default = json.loads(capsys.readouterr().out)
    main(base + ["-c", str(config)])
    relaxed = json.loads(capsys.readouterr().out)
    stale = lambda d: next(x for x in d["dimensions"] if x["id"] == "staleness")["score"]  # noqa: E731
    assert stale(relaxed) > stale(default)


def test_errors_exit_with_status_2(capsys, tmp_path):
    assert main(["score", str(tmp_path / "nope.csv")]) == 2
    assert "no such file" in capsys.readouterr().err
    bad = tmp_path / "bad.yml"
    bad.write_text("weights: {x: 1}")
    (tmp_path / "a.csv").write_text("name\nx\n")
    assert main(["score", str(tmp_path / "a.csv"), "-c", str(bad)]) == 2
    assert main(["score", str(tmp_path / "a.csv"), "--as-of", "June"]) == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err
    (tmp_path / "empty.csv").write_text("name\n")
    assert main(["score", str(tmp_path / "empty.csv")]) == 2
    assert "no configuration items" in capsys.readouterr().err
    assert main(["score", str(tmp_path / "a.csv"), "--json", str(tmp_path / "no" / "x.json")]) == 2
    assert "cannot write" in capsys.readouterr().err


def test_default_as_of_is_today(tmp_path, capsys):
    (tmp_path / "a.csv").write_text("name\nx\n")
    assert main(["score", str(tmp_path / "a.csv"), "--format", "json"]) == 0
    from datetime import datetime, timezone

    assert json.loads(capsys.readouterr().out)["as_of"] == datetime.now(timezone.utc).strftime(
        "%Y-%m-%d"
    )


def test_github_summary(examples, tmp_path, monkeypatch, capsys):
    target = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(target))
    assert (
        main(
            [
                "score",
                str(examples),
                "--as-of",
                "2026-12-01",
                "--format",
                "none",
                "--github-summary",
            ]
        )
        == 0
    )
    assert "## CMDB health report" in target.read_text()
    monkeypatch.delenv("GITHUB_STEP_SUMMARY")
    main(["score", str(examples), "--as-of", "2026-12-01", "--format", "none", "--github-summary"])
    assert "GITHUB_STEP_SUMMARY is not set" in capsys.readouterr().err


def test_init_config_and_sample_commands(tmp_path, capsys):
    assert main(["init-config"]) == 0
    assert "columns:" in capsys.readouterr().out
    target = tmp_path / "cfg.yml"
    assert main(["init-config", "-o", str(target)]) == 0
    assert "weights:" in target.read_text()
    folder = tmp_path / "sample"
    assert main(["sample", str(folder)]) == 0
    assert "cmdbscore score" in capsys.readouterr().out
    assert sorted(p.name for p in folder.iterdir()) == [
        "cmdb_ci_computer.csv", "cmdb_ci_server.csv", "cmdb_ci_service.json", "cmdb_rel_ci.csv",
    ]  # fmt: skip


def test_module_entry_point_and_version():
    proc = subprocess.run(
        [sys.executable, "-m", "cmdbscore", "--version"], capture_output=True, text=True,
        cwd=ROOT, env={"PYTHONPATH": str(ROOT / "src")},
    )  # fmt: skip
    assert proc.returncode == 0 and proc.stdout.startswith("cmdbscore ")
