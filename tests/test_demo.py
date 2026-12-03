"""The browser demo must agree with the Python tool, and its generated data must stay current."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cmdbscore.config import default_config, load_config
from cmdbscore.loader import load_inventory, parse_csv, parse_json_records
from cmdbscore.report import to_failing_csv, to_markdown
from cmdbscore.scoring import score_inventory
from cmdbscore.validate import ip_problem, mac_problem, parse_timestamp
from conftest import EXAMPLES, ROOT

DOCS = ROOT / "docs"
FIXTURES = Path(__file__).parent / "fixtures"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCRIPT = """
const fs = require('fs'), path = require('path');
const C = require(process.argv[1]);
const [dir, asOf, csdm, configPath] = process.argv.slice(2);
const files = fs.readdirSync(dir).filter(f => /\\.(csv|json)$/i.test(f)).sort()
  .map(f => ({ name: f, text: fs.readFileSync(path.join(dir, f), 'utf8') }));
const cfg = C.loadConfig(configPath ? fs.readFileSync(configPath, 'utf8') : '');
if (csdm === '1') cfg.csdm.enabled = true;
const result = C.score(C.buildInventory(files, cfg), cfg, asOf);
console.log(JSON.stringify({ result, markdown: C.toMarkdown(result), csv: C.failingCsv(result) }));
"""


def run_js(folder: Path, as_of: str, csdm: bool = False, config: Path | None = None):
    proc = subprocess.run(
        [NODE, "-e", SCRIPT, str(DOCS / "cmdbscore.js"), str(folder), as_of, "1" if csdm else "0",
         str(config) if config else ""],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return json.loads(proc.stdout)


def run_py(folder: Path, as_of: str, csdm: bool = False, config: Path | None = None):
    cfg = load_config(str(config) if config else None)
    if csdm:
        cfg["csdm"]["enabled"] = True
    inv, _ = load_inventory([str(folder)], cfg)
    return score_inventory(inv, cfg, as_of)


def test_data_js_matches_the_python_sources():
    spec = importlib.util.spec_from_file_location(
        "build_samples", ROOT / "scripts" / "build_samples.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_samples"] = module
    spec.loader.exec_module(module)
    assert (DOCS / "data.js").read_text(encoding="utf-8") == module.render(), (
        "docs/data.js is stale; run python scripts/build_samples.py"
    )


@needs_node
@pytest.mark.parametrize("csdm", [False, True])
def test_sample_scores_are_identical(csdm):
    js = run_js(EXAMPLES, "2026-12-01", csdm)
    py = run_py(EXAMPLES, "2026-12-01", csdm)
    assert js["result"] == json.loads(json.dumps(py))
    assert js["markdown"] == to_markdown(py)
    assert js["csv"] == to_failing_csv(py)


@needs_node
@pytest.mark.parametrize("as_of", ["2026-12-01", "2026-03-15", "2030-01-01"])
def test_other_as_of_dates_agree(as_of):
    js = run_js(EXAMPLES, as_of, True)
    assert js["result"] == json.loads(json.dumps(run_py(EXAMPLES, as_of, True)))


@needs_node
def test_custom_columns_and_config_agree():
    folder, config = FIXTURES / "custom", FIXTURES / "custom_config.json"
    js = run_js(folder, "2026-12-01", False, config)
    py = run_py(folder, "2026-12-01", False, config)
    assert js["result"] == json.loads(json.dumps(py))
    assert js["markdown"] == to_markdown(py)
    assert js["csv"] == to_failing_csv(py)
    # the fixture really exercises the interesting paths
    codes = {i["code"] for item in py["failing"] for i in item["issues"]}
    assert {
        "duplicate_name_domain", "similar_name", "duplicate_serial", "invalid_ip", "invalid_mac",
        "stale", "no_timestamp", "invalid_timestamp", "dangling_relationship",
        "self_relationship", "no_owner", "unknown_install_status", "csdm_unlinked",
    } <= codes  # fmt: skip


@needs_node
def test_validators_agree_with_python():
    ips = ["192.0.2.10", "192.0.2.300", "01.2.3.4", "0.0.0.0", "127.0.0.1", "224.1.1.1", "169.254.0.9",
           "::", "::1", "1::", "fe80::1", "ff02::1", "2001:db8::1", "2001:db8::zz", "1::2::3",
           "::ffff:192.0.2.1", "1.2.3.4::", "1:2:3:4:5:6:7:8", "1:2:3:4:5:6:7", "", "abc", " "]  # fmt: skip
    macs = ["00:00:5E:00:53:01", "00-00-5e-00-53-01", "0000.5e00.5301", "00005E005301", "01:00:5e:00:53:01",
            "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:00:5E:00:53", "zz:00:5e:00:53:01", ""]  # fmt: skip
    stamps = ["2026-12-01", "2026-12-01 10:30", "2026-12-01T10:30:15Z", "2026-12-01 10:30:15.5", "2026-02-30",
              "2026-13-01", "1969-12-31", "1970-01-01 00:00:00", "2026-12-01 24:00:00", "12/01/2026", "",
              "2026-12-01 10:30:15+00:00", "2026-12-01 10:30:15+0530", "2024-02-29", "2023-02-29"]  # fmt: skip
    script = (
        "const C = require(process.argv[1]); const d = JSON.parse(process.argv[2]);"
        "console.log(JSON.stringify({ip: d.ips.map(C.ipProblem), mac: d.macs.map(m => m ? C.macProblem(m) : C.macProblem(m)),"
        " ts: d.stamps.map(C.parseTimestamp), lev: d.pairs.map(p => C.levenshtein(p[0], p[1]))}));"
    )
    pairs = [
        ["kitten", "sitting"],
        ["", "abc"],
        ["same", "same"],
        ["flaw", "lawn"],
        ["billing", "biling"],
    ]
    out = subprocess.run(
        [NODE, "-e", script, str(DOCS / "cmdbscore.js"),
         json.dumps({"ips": ips, "macs": macs, "stamps": stamps, "pairs": pairs})],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    js = json.loads(out.stdout)
    from cmdbscore.validate import levenshtein

    assert js["ip"] == [ip_problem(v) for v in ips]
    assert js["mac"] == [mac_problem(v) for v in macs]
    assert js["ts"] == [parse_timestamp(v) for v in stamps]
    assert js["lev"] == [levenshtein(a, b) for a, b in pairs]


CSV_CASES = [
    "a,b\n1,2\n",
    "\ufeffName,Serial Number\r\nx,1\r\ny,2",
    'a,b\n"q ""uoted"" text","line\nbreak"\n',
    'a,b\n"abc"def,gh"ij\n',
    "a,b,c\n1,2\n1,2,3,4\n\n\n,,\n",
    "a,a,b\n1,2,3\n",
    'a\n"x"\r\n"y"\r"z"\n',
    "a,b\n 1 , 2 \n",
    "A B,c-d, \nx,y,z\n",
    'a,b\n"unterminated,1\n',
    "a,b\n1,\n2,\n",
]


@needs_node
@pytest.mark.parametrize("text", CSV_CASES)
def test_csv_parser_agrees(text):
    script = (
        "const C = require(process.argv[1]);"
        "console.log(JSON.stringify(C.parseCsv(process.argv[2]).map(r => Object.assign({}, r))));"
    )
    out = subprocess.run([NODE, "-e", script, str(DOCS / "cmdbscore.js"), text],
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert json.loads(out.stdout) == parse_csv(text)


@needs_node
def test_json_parser_agrees():
    payload = json.dumps({"result": [
        {"Name": "a", "sys_id": 5, "flag": True, "ratio": 2.0, "half": 1.5, "n": None,
         "ref": {"value": "x", "display_value": "X"}, "empty_ref": {"value": "", "display_value": "Y"},
         "lst": [1]},
        {"": "ignored", "Name": "b"},
        {},
    ]})  # fmt: skip
    script = (
        "const C = require(process.argv[1]);"
        "console.log(JSON.stringify(C.parseJsonRecords(process.argv[2]).map(r => Object.assign({}, r))));"
    )
    out = subprocess.run([NODE, "-e", script, str(DOCS / "cmdbscore.js"), payload],
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert json.loads(out.stdout) == parse_json_records(payload)


@needs_node
def test_browser_rejects_bad_input_like_python():
    script = (
        "const C = require(process.argv[1]);"
        "const bad = ['{', '{\"x\": 1}', '[1]', '\"s\"'];"
        "console.log(JSON.stringify(bad.map(t => { try { C.parseJsonRecords(t); return 'accepted'; }"
        " catch (e) { return 'rejected'; } })));"
        "try { C.loadConfig('{\"weights\": {\"nope\": 1}}'); console.log('accepted'); }"
        " catch (e) { console.log('rejected'); }"
        "try { C.score({cis: [], rels: [], has_relationships: false, warnings: [], columns: new Map()},"
        " C.defaultConfig(), '2026-12-01'); console.log('accepted'); } catch (e) { console.log('rejected'); }"
        "try { C.score({cis: [1], rels: []}, C.defaultConfig(), 'June'); console.log('accepted'); }"
        " catch (e) { console.log('rejected'); }"
    )
    out = subprocess.run([NODE, "-e", script, str(DOCS / "cmdbscore.js")],
                         capture_output=True, text=True, check=True).stdout.split("\n")  # fmt: skip
    assert json.loads(out[0]) == ["rejected"] * 4
    assert out[1:4] == ["rejected"] * 3


@needs_node
def test_js_defaults_equal_python_defaults():
    script = "const C = require(process.argv[1]); console.log(JSON.stringify(C.defaultConfig()));"
    out = subprocess.run(
        [NODE, "-e", script, str(DOCS / "cmdbscore.js")], capture_output=True, text=True, check=True
    )
    assert json.loads(out.stdout) == default_config()


def test_demo_page_has_required_files_and_says_it_runs_locally():
    for name in ["index.html", "demo.js", "cmdbscore.js", "data.js", "styles.css"]:
        assert (DOCS / name).is_file()
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    for name in ["data.js", "cmdbscore.js", "demo.js"]:
        assert name in html
    assert "never uploaded" in html and "All processing happens in this page" in html
    assert "fetch(" not in (DOCS / "demo.js").read_text(encoding="utf-8")
    assert "XMLHttpRequest" not in (DOCS / "cmdbscore.js").read_text(encoding="utf-8")
