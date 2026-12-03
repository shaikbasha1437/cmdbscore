from __future__ import annotations

import json

import pytest

from cmdbscore.config import default_config
from cmdbscore.errors import LoadError
from cmdbscore.loader import (
    build_inventory,
    cell_value,
    collect_paths,
    load_inventory,
    parse_csv,
    parse_json_records,
    parse_table,
)


def test_csv_quotes_blank_rows_bom_and_header_normalisation():
    text = '\ufeffName,Serial Number ,"Short, description"\r\n"a ""x"" b",  S1 ,"line\nbreak"\r\n\r\n,,\r\nplain,S2,\r\n'
    rows = parse_csv(text)
    assert rows == [
        {"name": 'a "x" b', "serial_number": "S1", "short_description": "line\nbreak"},
        {"name": "plain", "serial_number": "S2", "short_description": ""},
    ]


def test_csv_short_rows_and_duplicate_headers():
    rows = parse_csv("name,name,ip\na,b\n")
    assert rows == [{"name": "a", "ip": ""}]


def test_json_shapes():
    plain = [
        {
            "Name": "a",
            "sys_id": 5,
            "flag": True,
            "ratio": 2.0,
            "ref": {"value": "x", "display_value": "X"},
        }
    ]
    for payload in (plain, {"result": plain}, {"records": plain}):
        rows = parse_json_records(json.dumps(payload))
        assert rows == [{"name": "a", "sys_id": "5", "flag": "true", "ratio": "2", "ref": "x"}]
    # a reference with no value falls back to its display value; lists and nulls are empty
    rows = parse_json_records(
        json.dumps([{"a": {"value": "", "display_value": "Shown"}, "b": None, "c": [1]}])
    )
    assert rows == [{"a": "Shown", "b": "", "c": ""}]


@pytest.mark.parametrize("text", ["{", '{"nothing": 1}', '"text"', "[1, 2]"])
def test_bad_json(text):
    with pytest.raises(LoadError):
        parse_json_records(text)


def test_parse_table_sniffs_unknown_extensions():
    assert parse_table("export.txt", '[{"name": "a"}]') == [{"name": "a"}]
    assert parse_table("export.txt", "name\na\n") == [{"name": "a"}]
    assert parse_table("EXPORT.JSON", '[{"name": "a"}]') == [{"name": "a"}]


def test_class_comes_from_column_then_file_name_and_rels_are_detected():
    cfg = default_config()
    files = [
        {
            "name": "cmdb_ci_server.csv",
            "text": "sys_id,name,sys_class_name\ns1,a,cmdb_ci_linux_server\ns2,b,\n",
        },
        {"name": "servers.csv", "text": "name\nc\n"},
        {"name": "links.csv", "text": "parent,child\ns1,s2\n"},
        {
            "name": "cmdb_rel_ci.json",
            "text": json.dumps({"result": [{"parent": "s2", "child": "s1", "type": "T"}]}),
        },
    ]
    inv = build_inventory(files, cfg)
    assert [(c["id"], c["cls"]) for c in inv["cis"]] == [
        ("s1", "cmdb_ci_linux_server"), ("s2", "cmdb_ci_server"), ("c", "servers"),
    ]  # fmt: skip
    assert inv["has_relationships"]
    assert inv["rels"] == [
        {"parent": "s1", "child": "s2", "type": ""},
        {"parent": "s2", "child": "s1", "type": "T"},
    ]


def test_column_mapping_and_fallback_keys_and_duplicate_ids():
    cfg = default_config()
    cfg["columns"] = {"name": "Host Name", "sys_id": "ci_key"}
    text = "ci_key,Host Name,x\nk1,alpha,1\nk1,beta,2\n,gamma,3\n,,4\n"
    inv = build_inventory([{"name": "cmdb_ci_server.csv", "text": text}], cfg)
    assert [(c["id"], c["name"]) for c in inv["cis"]] == [
        ("k1", "alpha"),
        ("gamma", "gamma"),
        ("cmdb_ci_server.csv#4", "cmdb_ci_server.csv#4"),
    ]
    assert inv["warnings"] == ["Duplicate sys_id 'k1' in cmdb_ci_server.csv; kept the first record"]


def test_load_errors_name_the_file():
    with pytest.raises(LoadError, match="bad.json"):
        build_inventory([{"name": "bad.json", "text": "{"}], default_config())


def test_collect_paths_and_load_inventory(tmp_path):
    (tmp_path / "b.csv").write_text("name\nb\n")
    (tmp_path / "a.json").write_text('[{"name": "a"}]')
    (tmp_path / "notes.txt").write_text("ignore me")
    paths = collect_paths([str(tmp_path)])
    assert [p.rsplit("/", 1)[-1] for p in paths] == ["a.json", "b.csv"]
    inv, count = load_inventory([str(tmp_path)], default_config())
    assert count == 2 and [c["name"] for c in inv["cis"]] == ["a", "b"]
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(LoadError, match="no .csv or .json"):
        collect_paths([str(empty)])
    with pytest.raises(LoadError, match="no such file"):
        collect_paths([str(tmp_path / "missing.csv")])


def test_cell_value_scalars():
    assert cell_value(None) == ""
    assert cell_value(" x ") == "x"
    assert cell_value(1.5) == "1.5"
    assert cell_value(False) == "false"
