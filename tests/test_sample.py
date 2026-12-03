"""The shipped sample must match its generator, stay synthetic, and keep exercising every check."""

from __future__ import annotations

import re

from cmdbscore.config import default_config, load_codes
from cmdbscore.loader import load_inventory
from cmdbscore.sample import SAMPLE_AS_OF, generate_sample, write_sample
from cmdbscore.scoring import score_inventory
from conftest import EXAMPLES


def _score(csdm: bool = True):
    cfg = default_config()
    cfg["csdm"]["enabled"] = csdm
    inv, _ = load_inventory([str(EXAMPLES)], cfg)
    return score_inventory(inv, cfg, SAMPLE_AS_OF)


def test_examples_match_the_generator():
    for name, text in generate_sample().items():
        assert (EXAMPLES / name).read_text(encoding="utf-8") == text, (
            f"examples/{name} is stale; run python scripts/build_samples.py"
        )


def test_generator_is_deterministic_and_writes_files(tmp_path):
    assert generate_sample() == generate_sample()
    paths = write_sample(str(tmp_path / "out"))
    assert len(paths) == 4


def test_sample_is_synthetic():
    text = "\n".join(generate_sample().values())
    for address in re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\b", text):
        assert address.startswith(("192.0.2.", "198.51.100.")), address
    for mac in re.findall(r"(?:[0-9A-Za-z]{2}[:-]){4,5}[0-9A-Za-z]{2}", text):
        assert mac.upper().startswith(("00:00:5E:00:53", "00-00-5E-00-53", "ZZ:00:5E:00:53")), mac
    assert "@" not in text
    assert not re.search(r"\(?\b\d{3}\)?[ -]\d{3}-\d{4}\b", text)
    domains = set(re.findall(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io)\b", text))
    assert domains <= {"corp.example.com"}


def test_sample_exercises_every_issue_code():
    seen = {i["code"] for item in _score()["failing"] for i in item["issues"]}
    assert seen == set(load_codes())


def test_sample_scores_are_stable():
    """Measured values for the shipped sample; update them together with the README."""
    result = _score()
    assert result["summary"] == {
        "overall": 89.0, "grade": "B", "ci_count": 104, "relationship_count": 89,
        "class_count": 6, "failing_cis": 71, "issue_count": 115,
    }  # fmt: skip
    assert {d["id"]: d["score"] for d in result["dimensions"]} == {
        "completeness": 97.9, "duplicates": 95.2, "staleness": 73.5,
        "orphans": 85.5, "correctness": 96.1, "csdm": 76.5,
    }  # fmt: skip
    without = _score(csdm=False)
    assert "csdm" not in [d["id"] for d in without["dimensions"]]
