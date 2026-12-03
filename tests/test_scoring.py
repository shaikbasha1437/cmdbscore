from __future__ import annotations

import pytest

from cmdbscore.scoring import grade, r1
from conftest import AS_OF, FRESH, ci, codes_for, dim, make_config, only, run


def test_rounding_and_grades():
    assert r1(0.05) == 0.1 and r1(0.04) == 0.0 and r1(99.95) == 100.0
    assert [grade(s) for s in (100, 90, 89.9, 80, 70, 60, 59.9)] == list("AABBCDF")


def test_no_cis_is_an_error():
    with pytest.raises(ValueError, match="no configuration items"):
        run([])


# -- completeness ------------------------------------------------------------------------------


def test_completeness_weights_required_double():
    cfg = only("completeness")
    cfg["completeness"]["classes"] = {
        "default": {"required": ["name", "serial_number"], "recommended": ["location"]}
    }
    rows = [
        ci("a"),
        ci("b", serial_number=""),  # serial missing: 3 of 5 points
        ci("c", location=""),  # location missing: 4 of 5 points
    ]
    result = run(rows, cfg=cfg)
    assert dim(result, "completeness")["score"] == 80.0
    assert codes_for(result, "b") == ["missing_required"]
    assert codes_for(result, "c") == ["missing_recommended"]
    assert codes_for(result, "a") == []
    assert result["summary"]["overall"] == 80.0


def test_completeness_uses_class_rules_and_flags_missing_columns():
    cfg = only("completeness")
    cfg["completeness"]["classes"]["cmdb_ci_server"] = {"required": ["name", "cost_center"]}
    result = run([ci("a"), ci("b")], cfg=cfg)
    assert dim(result, "completeness")["score"] == 50.0
    warnings = [w for w in result["warnings"] if "cost_center" in w]
    assert len(warnings) == 1  # one warning per class and field, not per CI
    assert result["failing"][0]["issues"][0]["message"] == "Required field 'cost_center' is empty"


def test_completeness_class_lookup_is_case_insensitive_and_dedupes():
    cfg = only("completeness")
    cfg["completeness"]["classes"] = {
        "default": {"required": ["name"]},
        "CMDB_CI_SERVER": {"required": ["name", "name", "os"], "recommended": ["name"]},
    }
    result = run([ci("a", os="")], cfg=cfg)
    assert dim(result, "completeness")["score"] == 50.0  # name filled, os missing; no double count


def test_completeness_with_nothing_required_is_full_marks():
    cfg = only("completeness")
    cfg["completeness"]["classes"] = {"default": {"required": [], "recommended": []}}
    assert dim(run([ci("a")], cfg=cfg), "completeness")["score"] == 100.0


def test_column_mapping_drives_field_lookup():
    cfg = only("completeness")
    cfg["columns"] = {"name": "hostname", "serial_number": "sn"}
    cfg["completeness"]["classes"] = {"default": {"required": ["name", "serial_number"]}}
    rows = [{"hostname": "a", "sn": "1"}, {"hostname": "b", "sn": ""}]
    result = run(rows, cfg=cfg)
    assert dim(result, "completeness")["score"] == 75.0
    assert result["failing"][0]["name"] == "b"


# -- duplicates --------------------------------------------------------------------------------


def test_duplicates_exact_rules():
    cfg = only("duplicates")
    rows = [
        ci(
            "alpha", serial_number="SN-1", mac_address="00:00:5E:00:53:01", dns_domain="example.com"
        ),
        ci("bravo", serial_number="sn-1", mac_address="00-00-5e-00-53-02"),  # serial twin of alpha
        ci(
            "charlie", mac_address="00:00:5e:00:53:02", dns_domain="example.com"
        ),  # MAC twin of bravo
        ci("delta", dns_domain="example.com"),
        ci(
            "DELTA", dns_domain="EXAMPLE.com", serial_number="SN-other"
        ),  # same name and domain as delta
        ci("echo", serial_number="TBD"),  # placeholders never match
        ci("foxtrot", serial_number="TBD"),
    ]
    result = run(rows, cfg=cfg)
    # alpha/bravo/charlie form one group (2 redundant), delta/DELTA another (1 redundant)
    assert dim(result, "duplicates")["score"] == pytest.approx(100 * (1 - 3 / 7), abs=0.05)
    assert codes_for(result, "alpha", "duplicates") == ["duplicate_serial"]
    assert codes_for(result, "bravo", "duplicates") == ["duplicate_serial", "duplicate_mac"]
    assert codes_for(result, "charlie", "duplicates") == ["duplicate_mac"]
    assert codes_for(result, "delta", "duplicates") == ["duplicate_name_domain"]
    assert codes_for(result, "echo", "duplicates") == []
    message = next(i for i in result["failing"][0]["issues"])["message"]
    assert "'bravo'" in message or "'alpha'" in message


def test_duplicate_peers_are_truncated_in_the_message():
    cfg = only("duplicates")
    rows = [ci(f"host{i}", serial_number="SAME") for i in range(6)]
    result = run(rows, cfg=cfg)
    message = result["failing"][0]["issues"][0]["message"]
    assert message.endswith("and 2 more")
    assert dim(result, "duplicates")["score"] == pytest.approx(100 / 6, abs=0.05)


def test_name_and_domain_match_needs_the_same_class():
    cfg = only("duplicates")
    cfg["duplicates"]["rules"] = ["name_domain"]
    rows = [ci("shared"), ci("shared", sys_id="other", sys_class_name="cmdb_ci_computer")]
    assert dim(run(rows, cfg=cfg), "duplicates")["score"] == 100.0
    rows[1]["sys_class_name"] = "cmdb_ci_server"
    assert dim(run(rows, cfg=cfg), "duplicates")["score"] == 50.0


def test_fuzzy_names():
    cfg = only("duplicates")
    rows = [
        ci("billing-db-prod"),
        ci("billing-db-prd"),  # one letter short
        ci("web-server-01"),
        ci("web-server-02"),  # differs only by number: different machines
        ci("web-server-1"),  # still a different number
        ci("portalhost-01"),
        ci("portalhost01"),  # same name written two ways
        ci("srv-prod-db-01"),
        ci("srv-prod-db-o1"),  # letter O typed for zero
        ci("a1"),  # too short to compare
        ci("a2"),
    ]
    result = run(rows, cfg=cfg)
    assert codes_for(result, "billing-db-prod") == ["similar_name"]
    assert codes_for(result, "billing-db-prd") == ["similar_name"]
    assert codes_for(result, "web-server-01") == []
    assert codes_for(result, "web-server-02") == []
    assert codes_for(result, "web-server-1") == []
    assert codes_for(result, "portalhost-01") == ["similar_name"]
    assert codes_for(result, "srv-prod-db-o1") == ["similar_name"]
    assert codes_for(result, "a1") == []
    assert dim(result, "duplicates")["failing"] == 3


def test_fuzzy_ignores_pairs_the_exact_rule_already_caught_and_respects_the_limit():
    cfg = only("duplicates")
    rows = [ci("same-name-here"), ci("same-name-here", sys_id="x", serial_number="SN-x")]
    result = run(rows, cfg=cfg)
    assert codes_for(result, "same-name-here") == ["duplicate_name_domain"]
    cfg["duplicates"]["fuzzy_max_cis_per_class"] = 1
    result = run([ci("billing-db-prod"), ci("billing-db-prd")], cfg=cfg)
    assert dim(result, "duplicates")["score"] == 100.0
    assert any("Fuzzy name matching skipped" in w for w in result["warnings"])


def test_duplicates_can_be_limited_to_chosen_rules():
    cfg = only("duplicates")
    cfg["duplicates"]["rules"] = ["mac_address"]
    rows = [ci("a", serial_number="S"), ci("b", serial_number="S")]
    assert dim(run(rows, cfg=cfg), "duplicates")["score"] == 100.0


# -- staleness ---------------------------------------------------------------------------------


def test_staleness():
    cfg = only("staleness")
    cfg["staleness"]["days"] = {"default": 30, "cmdb_ci_computer": 365}
    rows = [
        ci("fresh"),
        ci("old", last_discovered="2026-01-01 00:00:00"),  # 335 days
        ci("none", last_discovered=""),
        ci("fallback", last_discovered="", sys_updated_on="2026-11-25 08:00:00"),
        ci("junk", last_discovered="not a date"),
        ci("retired", install_status="Retired", last_discovered="2020-01-01 00:00:00"),
        ci("laptop", sys_class_name="cmdb_ci_computer", last_discovered="2026-01-01 00:00:00"),
        ci("edge", last_discovered="2026-11-01 23:59:59"),  # 30 days, within the limit
        ci("just-over", last_discovered="2026-10-31 23:59:59"),  # 31 days
    ]
    result = run(rows, cfg=cfg)
    d = dim(result, "staleness")
    assert d["items"] == 8  # the retired CI is not scored
    assert d["failing"] == 4
    assert codes_for(result, "old", "staleness") == ["stale"]
    assert codes_for(result, "none", "staleness") == ["no_timestamp"]
    assert codes_for(result, "junk", "staleness") == ["no_timestamp"]
    assert codes_for(result, "retired", "staleness") == []
    assert codes_for(result, "laptop", "staleness") == []
    assert codes_for(result, "just-over", "staleness") == ["stale"]
    old = next(i for i in result["failing"] if i["name"] == "old")["issues"][0]["message"]
    assert old == "Not seen for 335 days (limit 30), from last_discovered"
    assert codes_for(result, "fallback", "staleness") == []  # the update date is the fallback


def test_staleness_not_applicable_when_every_ci_is_skipped():
    cfg = only("staleness")
    result = run([ci("a", install_status="Retired")], cfg=cfg)
    assert [d["id"] for d in result["dimensions"]] == ["completeness", "duplicates", "correctness"]
    assert result["summary"]["overall"] == 0.0  # only zero-weight dimensions remain


# -- orphans -----------------------------------------------------------------------------------


def test_orphans_count_cis_and_relationships():
    cfg = only("orphans")
    rows = [ci("a"), ci("b"), ci("c"), ci("d")]
    rels = [("id-a", "id-b"), ("id-a", "id-ghost"), ("id-c", "id-c"), ("", "id-b")]
    result = run(rows, rels, cfg=cfg)
    d = dim(result, "orphans")
    assert d["items"] == 8  # 4 CIs and 4 relationships
    assert d["score"] == 37.5  # a, b and one relationship are fine
    assert codes_for(result, "c") == ["no_relationships"]
    assert codes_for(result, "d") == ["no_relationships"]
    rel_issues = [i for i in result["failing"] if i["subject_type"] == "relationship"]
    assert [i["issues"][0]["code"] for i in rel_issues] == [
        "dangling_relationship", "self_relationship", "dangling_relationship",
    ]  # fmt: skip
    assert "points to a missing CI: child 'id-ghost'" in rel_issues[0]["issues"][0]["message"]
    assert "parent (empty)" in rel_issues[2]["issues"][0]["message"]
    assert rel_issues[0]["class"] == "cmdb_ci_server" and rel_issues[0]["score"] is None


def test_relationships_resolve_by_name_when_ids_do_not_match():
    cfg = only("orphans")
    result = run([ci("alpha"), ci("bravo")], [("ALPHA", "bravo")], cfg=cfg)
    assert dim(result, "orphans")["score"] == 100.0


def test_orphans_skipped_without_a_relationships_export_and_exemptions():
    result = run([ci("a")])
    assert "orphans" not in [d["id"] for d in result["dimensions"]]
    assert any("No relationships export" in w for w in result["warnings"])
    cfg = only("orphans")
    cfg["orphans"]["exempt_classes"] = ["CMDB_CI_SERVER"]
    result = run([ci("a"), ci("b", sys_class_name="cmdb_ci_computer")], [], cfg=cfg)
    assert dim(result, "orphans")["items"] == 1
    assert [i["name"] for i in result["failing"] if i["subject_type"] == "ci"] == ["b"]


# -- correctness -------------------------------------------------------------------------------


def test_correctness_checks_and_fraction():
    cfg = only("correctness")
    bad = ci(
        "test",
        ip_address="192.0.2.300",
        mac_address="00:00:5E:00:53",
        serial_number="0000",
        install_status="Banana",
        owned_by="",
        sys_updated_on="2027-05-05 00:00:00",
        last_discovered="garbage",
    )
    good = ci("good", ip_address="192.0.2.10", mac_address="00:00:5E:00:53:01", serial_number="SN1")
    result = run([bad, good], cfg=cfg)
    # the bad CI fails all 8 checks (name, ip, mac, serial, status, two dates, owner)
    assert codes_for(result, "test", "correctness") == [
        "no_owner", "invalid_ip", "invalid_mac", "unknown_install_status", "placeholder_name",
        "placeholder_serial", "invalid_timestamp", "invalid_timestamp",
    ]  # fmt: skip
    messages = [
        i["message"] for i in result["failing"][0]["issues"] if i["dimension"] == "correctness"
    ]
    assert "last_discovered 'garbage' is not a valid date" in messages
    assert "sys_updated_on '2027-05-05 00:00:00' is in the future" in messages
    assert "IP address '192.0.2.300' is invalid: not a valid IPv4 or IPv6 address" in messages
    assert codes_for(result, "good") == []
    assert dim(result, "correctness")["score"] == 50.0


def test_ownership_threshold_and_numeric_status():
    cfg = only("correctness")
    cfg["correctness"]["ownership"] = {"fields": ["owned_by", "support_group"], "min_filled": 2}
    result = run(
        [
            ci("a", owned_by="", support_group="Ops"),
            ci("b", support_group="Ops", install_status="3"),
        ],
        cfg=cfg,
    )
    assert next(i for i in result["failing"][0]["issues"] if i["code"] == "no_owner")[
        "message"
    ] == ("Ownership incomplete: 1 of 2 needed from owned_by, support_group")
    assert codes_for(result, "b") == []


def test_ownership_with_assigned_to_alone_passes():
    cfg = only("correctness")
    row = ci("a", owned_by="", assigned_to="Someone")
    assert dim(run([row], cfg=cfg), "correctness")["score"] == 100.0
    row = ci("a", owned_by="")
    assert codes_for(run([row], cfg=cfg), "a") == ["no_owner"]


# -- CSDM --------------------------------------------------------------------------------------


def _csdm_rows():
    def svc(name, cls):
        return ci(name, sys_class_name=cls, sys_id=f"id-{name}")

    return [
        svc("biz-ok", "cmdb_ci_service_business"),
        svc("biz-alone", "cmdb_ci_service_business"),
        svc("tech-ok", "cmdb_ci_service_technical"),
        svc("tech-alone", "cmdb_ci_service_technical"),
        svc("app-ok", "cmdb_ci_service_auto"),
        svc("app-alone", "cmdb_ci_service_auto"),
        svc("bapp-ok", "cmdb_ci_business_app"),
        svc("bapp-alone", "cmdb_ci_business_app"),
        ci("server-1"),
    ]


def test_csdm_links():
    cfg = only("csdm")
    cfg["csdm"]["enabled"] = True
    rels = [
        ("id-biz-ok", "id-tech-ok"),
        ("id-tech-ok", "id-app-ok"),
        ("id-app-ok", "id-server-1"),
        ("id-bapp-ok", "id-app-ok"),
        ("id-biz-alone", "id-server-1"),  # a business service linked only to a server
        ("id-tech-alone", "id-bapp-ok"),  # a technical service linked to a business application
    ]
    result = run(_csdm_rows(), rels, cfg=cfg)
    d = dim(result, "csdm")
    assert d["items"] == 8
    failing = sorted(
        i["name"] for i in result["failing"] if "csdm_unlinked" in codes_for(result, i["name"])
    )
    assert failing == ["app-alone", "bapp-alone", "biz-alone", "tech-alone"]
    assert d["score"] == 50.0
    messages = {i["name"]: i["issues"] for i in result["failing"]}
    assert (
        messages["app-alone"][-1]["message"]
        == "Application service is not linked to any configuration item"
    )


def test_csdm_is_off_by_default_and_needs_relationships():
    assert "csdm" not in [d["id"] for d in run(_csdm_rows(), [])["dimensions"]]
    cfg = make_config(csdm={"enabled": True})
    result = run(_csdm_rows(), cfg=cfg)
    assert "csdm" not in [d["id"] for d in result["dimensions"]]
    assert any("CSDM checks need a relationships export" in w for w in result["warnings"])
    cfg = make_config(csdm={"enabled": True})
    assert "csdm" not in [d["id"] for d in run([ci("plain")], [], cfg=cfg)["dimensions"]]


# -- overall and classes -----------------------------------------------------------------------


def test_overall_is_the_weighted_mean_and_zero_weight_dimensions_are_excluded():
    rows = [ci("a"), ci("b", last_discovered="2020-01-01 00:00:00")]
    cfg = make_config(
        weights={"completeness": 1, "duplicates": 0, "staleness": 1, "correctness": 0}
    )
    result = run(rows, cfg=cfg)
    assert dim(result, "completeness")["score"] == 100.0
    assert dim(result, "staleness")["score"] == 50.0
    assert result["summary"]["overall"] == 75.0
    assert dim(result, "duplicates")["weight"] == 0  # still reported, not counted


def test_per_class_scores_and_per_ci_scores():
    rows = [
        ci("good"),
        ci("old", last_discovered="2020-01-01 00:00:00"),
        ci("pc", sys_class_name="cmdb_ci_computer"),
    ]
    cfg = make_config(
        weights={"completeness": 1, "duplicates": 1, "staleness": 1, "correctness": 1}
    )
    cfg["completeness"]["classes"]["default"] = {"required": ["name"]}
    cfg["completeness"]["classes"].pop("cmdb_ci_computer")
    cfg["completeness"]["classes"].pop("cmdb_ci_server")
    result = run(rows, cfg=cfg)
    by_class = {c["class"]: c for c in result["classes"]}
    assert by_class["cmdb_ci_server"]["ci_count"] == 2
    assert by_class["cmdb_ci_server"]["scores"]["staleness"] == 50.0
    assert by_class["cmdb_ci_server"]["overall"] == 87.5
    assert by_class["cmdb_ci_computer"]["overall"] == 100.0
    assert [c["class"] for c in result["classes"]] == [
        "cmdb_ci_server",
        "cmdb_ci_computer",
    ]  # worst first
    assert result["failing"][0]["name"] == "old" and result["failing"][0]["score"] == 75.0
    assert result["summary"]["failing_cis"] == 1


def test_failing_items_are_sorted_worst_first_with_stable_ties():
    rows = [
        ci("x1", last_discovered="2020-01-01"),
        ci("ok"),
        ci("x2", last_discovered="2020-01-01"),
    ]
    names = [i["name"] for i in run(rows)["failing"]]
    assert names == ["x1", "x2"]


def test_issue_order_within_a_ci_is_by_dimension_then_severity():
    rows = [ci("test", owned_by="", os="", last_discovered="2020-01-01")]
    codes = codes_for(run(rows), "test")
    assert codes.index("missing_required") < codes.index("stale") < codes.index("no_owner")


def test_as_of_date_is_validated():
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        run([ci("a")], as_of="12/01/2026")
    assert run([ci("a")], as_of=AS_OF)["as_of"] == AS_OF
    assert FRESH.startswith("2026-11")
