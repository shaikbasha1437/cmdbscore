from __future__ import annotations

import json

import pytest

from cmdbscore.config import (
    default_config,
    default_config_yaml,
    load_codes,
    load_config,
    merge_config,
    norm_key,
    validate_config,
)
from cmdbscore.errors import ConfigError


def test_norm_key():
    assert norm_key(" Serial Number ") == "serial_number"
    assert norm_key("__proto__") == "proto"
    assert norm_key("IP-Address") == "ip_address"
    assert norm_key("a  b--c") == "a_b_c"


def test_merge_replaces_lists_and_merges_mappings():
    base = {"a": {"x": 1, "y": [1, 2]}, "b": 1}
    merged = merge_config(base, {"a": {"y": [3]}, "b": {"z": 1}})
    assert merged == {"a": {"x": 1, "y": [3]}, "b": {"z": 1}}
    assert base["a"]["y"] == [1, 2]  # the base is not modified


def test_defaults_validate_and_codes_cover_every_dimension():
    validate_config(default_config())
    codes = load_codes()
    assert {c["dimension"] for c in codes.values()} == set(default_config()["weights"])
    assert all(c["severity"] in ("high", "medium", "low") for c in codes.values())


def test_load_yaml_file(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text(
        "columns:\n  name: hostname\nstaleness:\n  days:\n    default: 10\nweights:\n  orphans: 0\n"
    )
    cfg = load_config(str(path))
    assert cfg["columns"] == {"name": "hostname"}
    assert cfg["staleness"]["days"] == {"default": 10, "cmdb_ci_computer": 90}
    assert cfg["weights"]["orphans"] == 0 and cfg["weights"]["staleness"] == 20


def test_load_json_and_empty_files(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"duplicates": {"fuzzy_threshold": 0.8}}))
    assert load_config(str(path))["duplicates"]["fuzzy_threshold"] == 0.8
    path.write_text("")
    assert load_config(str(path)) == default_config()
    assert load_config(None) == default_config()


@pytest.mark.parametrize(
    "text,message",
    [
        ("- a\n- b\n", "mapping at the top level"),
        ("nonsense: 1\n", "unknown configuration key"),
        ("weights: {nonsense: 1}\n", "unknown dimension"),
        ("weights: {orphans: -1}\n", "at least 0"),
        ("weights: {orphans: yes}\n", "at least 0"),
        ("duplicates: {fuzzy_threshold: 1.5}\n", "above 0 and at most 1"),
        ("duplicates: {fuzzy_threshold: high}\n", "must be a number"),
        ("duplicates: {rules: [serial_number, vibes]}\n", "unknown rule"),
        ("staleness: {days: {default: soon}}\n", "number of days"),
        ("staleness: {fields: last_discovered}\n", "must be a list"),
        ("completeness: {classes: {cmdb_ci_server: {required: [name]}}}\n", None),
        ("completeness: {classes: {default: 3}}\n", "must be a mapping"),
        ("completeness: {classes: {default: {required: name}}}\n", "must be a list"),
        ("columns: [a]\n", "mapping of field name"),
        ("a: [unclosed\n", "not valid YAML"),
    ],
)
def test_bad_configs(tmp_path, text, message):
    path = tmp_path / "c.yml"
    path.write_text(text)
    if message is None:
        # a class map that omits "default" still has the built-in default merged in
        assert "default" in load_config(str(path))["completeness"]["classes"]
        return
    with pytest.raises(ConfigError, match=message):
        load_config(str(path))


def test_validate_requires_default_entries():
    cfg = default_config()
    del cfg["staleness"]["days"]["default"]
    with pytest.raises(ConfigError, match="'default' entry"):
        validate_config(cfg)
    cfg = default_config()
    del cfg["completeness"]["classes"]["default"]
    with pytest.raises(ConfigError, match="'default' entry"):
        validate_config(cfg)


def test_missing_config_file():
    with pytest.raises(ConfigError, match="cannot read config"):
        load_config("/nonexistent/config.yml")


def test_init_config_round_trips(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text(default_config_yaml())
    assert load_config(str(path)) == default_config()
