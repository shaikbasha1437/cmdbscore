"""Configuration: built-in defaults merged with an optional YAML or JSON file."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .errors import ConfigError

DATA_DIR = Path(__file__).resolve().parent / "data"

DIMENSIONS = ["completeness", "duplicates", "staleness", "orphans", "correctness", "csdm"]

DIMENSION_LABELS = {
    "completeness": "Completeness",
    "duplicates": "Duplicates",
    "staleness": "Staleness",
    "orphans": "Orphans",
    "correctness": "Correctness",
    "csdm": "CSDM alignment",
}


def default_config() -> dict[str, Any]:
    """Return a fresh copy of the built-in configuration."""
    with (DATA_DIR / "default_config.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def load_codes() -> dict[str, Any]:
    """Return the table of issue codes with their dimension, severity and remediation hint."""
    with (DATA_DIR / "codes.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def norm_key(key: Any) -> str:
    """Normalise a column name: lower case, runs of other characters become one underscore."""
    out = []
    pending = False
    for ch in str(key).strip().lower():
        if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            if pending and out:
                out.append("_")
            pending = False
            out.append(ch)
        else:
            pending = True
    return "".join(out)


def merge_config(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge ``override`` into a copy of ``base``: mappings merge, everything else replaces."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_config(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def validate_config(cfg: dict[str, Any], defaults: dict[str, Any] | None = None) -> None:
    """Raise ConfigError when the merged configuration has unusable values."""
    defaults = defaults or default_config()
    unknown = sorted(set(cfg) - set(defaults))
    if unknown:
        raise ConfigError(f"unknown configuration key(s): {', '.join(unknown)}")
    for name, weight in cfg["weights"].items():
        if name not in DIMENSIONS:
            raise ConfigError(f"weights: unknown dimension '{name}'")
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight < 0:
            raise ConfigError(f"weights.{name} must be a number of at least 0")
    threshold = cfg["duplicates"]["fuzzy_threshold"]
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise ConfigError("duplicates.fuzzy_threshold must be a number")
    if not 0 < threshold <= 1:
        raise ConfigError("duplicates.fuzzy_threshold must be above 0 and at most 1")
    valid_rules = {"serial_number", "mac_address", "name_domain", "fuzzy_name"}
    bad = [r for r in cfg["duplicates"]["rules"] if r not in valid_rules]
    if bad:
        raise ConfigError(f"duplicates.rules: unknown rule(s) {', '.join(map(str, bad))}")
    days = cfg["staleness"]["days"]
    if not isinstance(days, dict) or "default" not in days:
        raise ConfigError("staleness.days must be a mapping with a 'default' entry")
    for key, value in days.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ConfigError(f"staleness.days.{key} must be a number of days, 0 or more")
    for key in ("fields", "skip_install_status"):
        if not isinstance(cfg["staleness"][key], list):
            raise ConfigError(f"staleness.{key} must be a list")
    classes = cfg["completeness"]["classes"]
    if not isinstance(classes, dict) or "default" not in classes:
        raise ConfigError("completeness.classes must be a mapping with a 'default' entry")
    for cls, spec in classes.items():
        if not isinstance(spec, dict):
            raise ConfigError(f"completeness.classes.{cls} must be a mapping")
        for kind in ("required", "recommended"):
            if not isinstance(spec.get(kind, []), list):
                raise ConfigError(f"completeness.classes.{cls}.{kind} must be a list")
    if not isinstance(cfg["columns"], dict):
        raise ConfigError("columns must be a mapping of field name to column name")


def load_config(path: str | None = None) -> dict[str, Any]:
    """Load the defaults, merged with the YAML or JSON file at ``path`` when given."""
    defaults = default_config()
    if not path:
        return defaults
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigError(f"cannot read config {path}: {exc.strerror or exc}") from exc
    try:
        import yaml  # imported here so the library works for JSON-only use without PyYAML
    except ImportError:  # pragma: no cover - PyYAML is a declared dependency
        yaml = None
    try:
        data = yaml.safe_load(text) if yaml else json.loads(text)
    except Exception as exc:
        raise ConfigError(f"config {path} is not valid YAML or JSON: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"config {path} must contain a mapping at the top level")
    merged = merge_config(defaults, data)
    validate_config(merged, defaults)
    return merged


def default_config_yaml() -> str:
    """The built-in configuration as YAML text, for ``cmdbscore init-config``."""
    import yaml

    header = (
        "# cmdbscore configuration. Every key is optional; what you set is merged over the\n"
        "# defaults below. Lists replace the default list; mappings merge key by key.\n"
        "# columns: map a field name used here to the column name in your export, e.g.\n"
        "#   columns: {name: hostname, serial_number: serial}\n"
    )
    return header + yaml.safe_dump(default_config(), sort_keys=False, width=100)
