"""Score an inventory on six health dimensions. See the README for every formula.

The browser demo (docs/cmdbscore.js) implements the same algorithm; tests/test_demo.py checks
that both give identical results, so change the two together.
"""

from __future__ import annotations

import math
from typing import Any

from . import __version__
from .config import DIMENSION_LABELS, DIMENSIONS, load_codes, norm_key
from .validate import (
    format_mac,
    ip_problem,
    is_placeholder,
    levenshtein,
    mac_problem,
    normalize_mac,
    parse_as_of,
    parse_timestamp,
)

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def r1(x: float) -> float:
    """Round half up to one decimal; identical to the browser's rounding."""
    return math.floor(x * 10 + 0.5) / 10


def grade(score: float) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def _lower_map(mapping: dict[str, Any]) -> dict[str, Any]:
    return {str(k).strip().lower(): v for k, v in mapping.items()}


def _peers(names: list[str]) -> str:
    shown = ", ".join(f"'{n}'" for n in names[:3])
    rest = len(names) - 3
    return shown if rest <= 0 else f"{shown} and {rest} more"


class _Union:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


class _Engine:
    def __init__(self, inventory: dict[str, Any], cfg: dict[str, Any], as_of: str) -> None:
        self.inv = inventory
        self.cfg = cfg
        self.as_of = as_of
        self.as_of_end = parse_as_of(as_of)
        self.cis: list[dict[str, Any]] = inventory["cis"]
        self.colmap = {k: norm_key(v) for k, v in cfg["columns"].items()}
        self.codes = load_codes()
        self.issues: list[dict[str, Any]] = []
        self.items: dict[str, list[tuple[str | None, float]]] = {d: [] for d in DIMENSIONS}
        self.values: list[dict[str, float]] = [{} for _ in self.cis]
        self.warnings: list[str] = list(inventory["warnings"])
        self.active = {d: False for d in DIMENSIONS}
        self.id_index: dict[str, int] = {}
        self.name_index: dict[str, int] = {}
        for ci in self.cis:
            self.id_index.setdefault(ci["id"], ci["idx"])
            self.name_index.setdefault(ci["name"].lower(), ci["idx"])
        self.valid_rels: list[tuple[int, int]] = []

    # -- helpers -----------------------------------------------------------------------------

    def get(self, ci: dict[str, Any], field: str) -> str:
        return ci["row"].get(self.colmap.get(field, norm_key(field)), "")

    def add_issue(self, code: str, message: str, ci: dict[str, Any] | None, **extra: Any) -> None:
        info = self.codes[code]
        issue = {
            "idx": ci["idx"] if ci is not None else -1,
            "subject_type": "ci" if ci is not None else "relationship",
            "ci_id": ci["id"] if ci is not None else "",
            "name": ci["name"] if ci is not None else "",
            "class": ci["cls"] if ci is not None else "",
            "dimension": info["dimension"],
            "severity": info["severity"],
            "code": code,
            "message": message,
        }
        issue.update(extra)
        self.issues.append(issue)

    def resolve(self, ref: str) -> int | None:
        if not ref:
            return None
        if ref in self.id_index:
            return self.id_index[ref]
        return self.name_index.get(ref.lower())

    def push(self, dim: str, ci: dict[str, Any], value: float) -> None:
        self.items[dim].append((ci["cls"], value))
        self.values[ci["idx"]][dim] = value

    # -- dimensions --------------------------------------------------------------------------

    def completeness(self) -> None:
        cfg = self.cfg["completeness"]
        classes = _lower_map(cfg["classes"])
        w_req = cfg["weights"]["required"]
        w_rec = cfg["weights"]["recommended"]
        warned: dict[str, bool] = {}
        seen_cols = self.inv["columns"]
        for ci in self.cis:
            spec = classes.get(ci["cls"].lower(), classes["default"])
            required = list(dict.fromkeys(spec.get("required", [])))
            recommended = [
                f for f in dict.fromkeys(spec.get("recommended", [])) if f not in required
            ]
            total = 0.0
            filled = 0.0
            for field, weight, code in [(f, w_req, "missing_required") for f in required] + [
                (f, w_rec, "missing_recommended") for f in recommended
            ]:
                total += weight
                if self.get(ci, field):
                    filled += weight
                    continue
                column = self.colmap.get(field, norm_key(field))
                label = "Required" if code == "missing_required" else "Recommended"
                self.add_issue(code, f"{label} field '{field}' is empty", ci, field=field)
                if column not in seen_cols.get(ci["cls"].lower(), []):
                    marker = ci["cls"].lower() + "|" + field
                    if marker not in warned:
                        warned[marker] = True
                        self.warnings.append(
                            f"No column for '{field}' (looked for '{column}') in class "
                            f"'{ci['cls']}'; it is counted as empty"
                        )
            self.push("completeness", ci, 1.0 if total == 0 else filled / total)
        self.active["completeness"] = bool(self.cis)

    def duplicates(self) -> None:
        cfg = self.cfg["duplicates"]
        rules = list(cfg["rules"])
        known = set(self.cfg["correctness"]["placeholder_serials"])
        n = len(self.cis)
        uf = _Union(n)
        groups: list[tuple[str, str, list[int]]] = []  # (code, label, members)

        def keyed(rule_key) -> dict[str, list[int]]:
            buckets: dict[str, list[int]] = {}
            for ci in self.cis:
                key = rule_key(ci)
                if key:
                    buckets.setdefault(key, []).append(ci["idx"])
            return buckets

        if "serial_number" in rules:

            def serial_key(ci):
                v = self.get(ci, "serial_number").lower()
                return "" if is_placeholder(v, known) else v

            for _, members in keyed(serial_key).items():
                if len(members) > 1:
                    shown = self.get(self.cis[members[0]], "serial_number")
                    groups.append(("duplicate_serial", f"serial number '{shown}'", members))
        if "mac_address" in rules:

            def mac_key(ci):
                v = self.get(ci, "mac_address")
                hexed = normalize_mac(v) if v else None
                if hexed is None or mac_problem(v) is not None:
                    return ""
                return hexed

            for key, members in keyed(mac_key).items():
                if len(members) > 1:
                    groups.append(("duplicate_mac", f"MAC address '{format_mac(key)}'", members))
        placeholder_names = {
            str(x).strip().lower() for x in self.cfg["correctness"]["placeholder_names"]
        }

        def nd_key(ci):
            name = self.get(ci, "name").lower()
            if not name or name in placeholder_names:
                return ""
            return ci["cls"].lower() + "|" + name + "|" + self.get(ci, "dns_domain").lower()

        if "name_domain" in rules:
            for _, members in keyed(nd_key).items():
                if len(members) > 1:
                    groups.append(("duplicate_name_domain", "", members))
        fuzzy_pairs: dict[int, list[int]] = {}
        if "fuzzy_name" in rules:
            fuzzy_pairs = self._fuzzy(
                cfg, placeholder_names, nd_key if "name_domain" in rules else None
            )

        peers_by_rule: list[dict[int, list[int]]] = []
        for code, label, members in groups:
            for m in members[1:]:
                uf.union(members[0], m)
            peers_by_rule.append({m: [o for o in members if o != m] for m in members})
        for a, others in fuzzy_pairs.items():
            for b in others:
                uf.union(a, b)

        # Issues, in CI order.
        by_ci: dict[int, list[tuple[str, str]]] = {}
        for (code, label, members), peers in zip(groups, peers_by_rule):
            for m in members:
                names = [self.cis[o]["name"] for o in peers[m]]
                if code == "duplicate_name_domain":
                    msg = f"Same name and domain as {_peers(names)}"
                else:
                    msg = f"Shares {label} with {_peers(names)}"
                by_ci.setdefault(m, []).append((code, msg))
        for a, others in fuzzy_pairs.items():
            names = [self.cis[o]["name"] for o in others]
            by_ci.setdefault(a, []).append(
                ("similar_name", f"Name is very similar to {_peers(names)}")
            )
        for ci in self.cis:
            for code, msg in by_ci.get(ci["idx"], []):
                self.add_issue(code, msg, ci)
            redundant = uf.find(ci["idx"]) != ci["idx"]
            self.push("duplicates", ci, 0.0 if redundant else 1.0)
        self.active["duplicates"] = bool(self.cis)

    def _fuzzy(self, cfg: dict[str, Any], known_names: set, nd_key) -> dict[int, list[int]]:
        threshold = cfg["fuzzy_threshold"]
        min_len = cfg["fuzzy_min_length"]
        limit = cfg["fuzzy_max_cis_per_class"]
        per_class: dict[str, list[tuple[int, str, str]]] = {}
        for ci in self.cis:
            full = self.get(ci, "name").lower()
            if not full or full in known_names:
                continue
            short = full.split(".")[0]
            norm = "".join(ch for ch in short if ch.isascii() and ch.isalnum())
            if len(norm) < min_len:
                continue
            per_class.setdefault(ci["cls"].lower(), []).append((ci["idx"], norm, full))
        pairs: dict[int, list[int]] = {}
        for cls, entries in per_class.items():
            if len(entries) > limit:
                self.warnings.append(
                    f"Fuzzy name matching skipped for class '{cls}' ({len(entries)} CIs, "
                    f"limit {limit})"
                )
                continue
            for i in range(len(entries)):
                ia, na, fa = entries[i]
                for j in range(i + 1, len(entries)):
                    ib, nb, fb = entries[j]
                    if abs(len(na) - len(nb)) > 2:
                        continue
                    if nd_key is not None and nd_key(self.cis[ia]) == nd_key(self.cis[ib]):
                        continue
                    da = "".join(ch for ch in na if ch.isdigit())
                    db = "".join(ch for ch in nb if ch.isdigit())
                    if da != db:
                        sa = "".join(ch for ch in na if not ch.isdigit())
                        sb = "".join(ch for ch in nb if not ch.isdigit())
                        if sa == sb:
                            continue
                    dist = levenshtein(na, nb)
                    ratio = 1 - dist / max(len(na), len(nb))
                    if ratio >= threshold:
                        pairs.setdefault(ia, []).append(ib)
                        pairs.setdefault(ib, []).append(ia)
        return {k: sorted(v) for k, v in sorted(pairs.items())}

    def staleness(self) -> None:
        cfg = self.cfg["staleness"]
        days_map = _lower_map(cfg["days"])
        skip = {str(s).strip().lower() for s in cfg["skip_install_status"]}
        fields = list(cfg["fields"])
        for ci in self.cis:
            if self.get(ci, "install_status").lower() in skip:
                continue
            limit = days_map.get(ci["cls"].lower(), days_map["default"])
            used = None
            stamp = None
            for field in fields:
                stamp = parse_timestamp(self.get(ci, field)) if self.get(ci, field) else None
                if stamp is not None:
                    used = field
                    break
            if stamp is None:
                self.add_issue(
                    "no_timestamp",
                    "No usable " + " or ".join(fields) + " value",
                    ci,
                )
                self.push("staleness", ci, 0.0)
                continue
            age = (self.as_of_end - stamp) // 86400
            if age > limit:
                self.add_issue(
                    "stale",
                    f"Not seen for {age} days (limit {_num(limit)}), from {used}",
                    ci,
                )
                self.push("staleness", ci, 0.0)
            else:
                self.push("staleness", ci, 1.0)
        self.active["staleness"] = bool(self.items["staleness"])

    def orphans(self) -> None:
        exempt = {str(c).strip().lower() for c in self.cfg["orphans"]["exempt_classes"]}
        rel_items: list[tuple[str | None, float]] = []
        connected = set()
        for rel in self.inv["rels"]:
            p = self.resolve(rel["parent"])
            c = self.resolve(rel["child"])
            p_text = self.cis[p]["name"] if p is not None else rel["parent"] or "(empty)"
            c_text = self.cis[c]["name"] if c is not None else rel["child"] or "(empty)"
            label = f"{p_text} -> {c_text}"
            if rel["type"]:
                label += f" ({rel['type']})"
            cls = None
            if p is not None and c is None:
                cls = self.cis[p]["cls"]
            elif c is not None and p is None:
                cls = self.cis[c]["cls"]
            elif p is not None:
                cls = self.cis[p]["cls"]
            if p is None or c is None:
                missing = []
                if p is None:
                    missing.append(
                        f"parent '{rel['parent']}'" if rel["parent"] else "parent (empty)"
                    )
                if c is None:
                    missing.append(f"child '{rel['child']}'" if rel["child"] else "child (empty)")
                self.add_issue(
                    "dangling_relationship",
                    f"Relationship {label} points to a missing CI: " + " and ".join(missing),
                    None,
                    subject_class=cls or "",
                    subject_id=f"{rel['parent']} > {rel['child']}",
                )
                rel_items.append((cls, 0.0))
            elif p == c:
                self.add_issue(
                    "self_relationship",
                    f"Relationship {label} links a CI to itself",
                    None,
                    subject_class=cls or "",
                    subject_id=f"{rel['parent']} > {rel['child']}",
                )
                rel_items.append((cls, 0.0))
            else:
                connected.add(p)
                connected.add(c)
                self.valid_rels.append((p, c))
                rel_items.append((cls, 1.0))
        for ci in self.cis:
            if ci["cls"].lower() in exempt:
                continue
            if ci["idx"] in connected:
                self.push("orphans", ci, 1.0)
            else:
                self.add_issue("no_relationships", "Has no relationships to other CIs", ci)
                self.push("orphans", ci, 0.0)
        self.items["orphans"].extend(rel_items)
        self.active["orphans"] = bool(self.items["orphans"])

    def correctness(self) -> None:
        cfg = self.cfg["correctness"]
        allowed = {str(a).strip().lower() for a in cfg["allowed_install_status"]}
        names = {str(a).strip().lower() for a in cfg["placeholder_names"]}
        known_serials = set(cfg["placeholder_serials"])
        own_fields = list(cfg["ownership"]["fields"])
        min_filled = cfg["ownership"]["min_filled"]
        ts_fields = list(self.cfg["staleness"]["fields"])
        for ci in self.cis:
            checks = 0
            passed = 0

            def result(ok: bool) -> None:
                nonlocal checks, passed
                checks += 1
                passed += 1 if ok else 0

            name = self.get(ci, "name")
            if name:
                bad = name.lower() in names
                if bad:
                    self.add_issue(
                        "placeholder_name", f"Name '{name}' looks like a placeholder", ci
                    )
                result(not bad)
            ip = self.get(ci, "ip_address")
            if ip:
                problem = ip_problem(ip)
                if problem:
                    self.add_issue("invalid_ip", f"IP address '{ip}' is invalid: {problem}", ci)
                result(problem is None)
            mac = self.get(ci, "mac_address")
            if mac:
                problem = mac_problem(mac)
                if problem:
                    self.add_issue("invalid_mac", f"MAC address '{mac}' is invalid: {problem}", ci)
                result(problem is None)
            serial = self.get(ci, "serial_number")
            if serial:
                bad = is_placeholder(serial, known_serials)
                if bad:
                    self.add_issue(
                        "placeholder_serial", f"Serial number '{serial}' is a placeholder", ci
                    )
                result(not bad)
            status = self.get(ci, "install_status")
            if status:
                ok = status.lower() in allowed
                if not ok:
                    self.add_issue(
                        "unknown_install_status", f"Unknown install_status '{status}'", ci
                    )
                result(ok)
            for field in ts_fields:
                raw = self.get(ci, field)
                if not raw:
                    continue
                stamp = parse_timestamp(raw)
                if stamp is None:
                    self.add_issue("invalid_timestamp", f"{field} '{raw}' is not a valid date", ci)
                    result(False)
                elif stamp > self.as_of_end:
                    self.add_issue("invalid_timestamp", f"{field} '{raw}' is in the future", ci)
                    result(False)
                else:
                    result(True)
            filled = sum(1 for f in own_fields if self.get(ci, f))
            owned = filled >= min_filled
            if not owned:
                fields_text = ", ".join(own_fields)
                if min_filled == 1:
                    message = f"No ownership: {fields_text} are all empty"
                else:
                    message = (
                        f"Ownership incomplete: {filled} of {min_filled} needed from {fields_text}"
                    )
                self.add_issue("no_owner", message, ci)
            result(owned)
            self.push("correctness", ci, passed / checks)
        self.active["correctness"] = bool(self.cis)

    def csdm(self) -> None:
        cfg = self.cfg["csdm"]
        roles: dict[str, str] = {}
        for role, classes in cfg["classes"].items():
            for cls in classes:
                roles[str(cls).strip().lower()] = role
        neighbours: dict[int, list[int]] = {}
        for p, c in self.valid_rels:
            neighbours.setdefault(p, []).append(c)
            neighbours.setdefault(c, []).append(p)
        needs = {
            "business_service": (
                {"technical_service", "application_service", "business_application"},
                "Business service is not linked to any technical service, application service "
                "or business application",
            ),
            "technical_service": (
                {"application_service", None},
                "Technical service is not linked to any application service or configuration item",
            ),
            "application_service": (
                {None},
                "Application service is not linked to any configuration item",
            ),
            "business_application": (
                {"application_service"},
                "Business application is not linked to any application service",
            ),
        }
        for ci in self.cis:
            role = roles.get(ci["cls"].lower())
            if role is None or role not in needs:
                continue
            wanted, message = needs[role]
            linked = any(
                roles.get(self.cis[o]["cls"].lower()) in wanted
                for o in neighbours.get(ci["idx"], [])
            )
            if not linked:
                self.add_issue("csdm_unlinked", message, ci)
            self.push("csdm", ci, 1.0 if linked else 0.0)
        self.active["csdm"] = bool(self.items["csdm"])

    # -- assembly ----------------------------------------------------------------------------

    def run(self) -> dict[str, Any]:
        if not self.cis:
            raise ValueError("no configuration items were found in the input")
        self.completeness()
        self.duplicates()
        self.staleness()
        if self.inv["has_relationships"]:
            self.orphans()
        else:
            self.warnings.append("No relationships export given; the orphans dimension is skipped")
        csdm_on = self.cfg["csdm"]["enabled"]
        self.correctness()
        if csdm_on:
            if self.inv["has_relationships"]:
                self.csdm()
            else:
                self.warnings.append("CSDM checks need a relationships export; they were skipped")
        return self._assemble()

    def _assemble(self) -> dict[str, Any]:
        weights = self.cfg["weights"]

        def weight(dim: str) -> float:
            return float(weights.get(dim, 0))

        def mean(values: list[float]) -> float:
            total = 0.0
            for v in values:
                total += v
            return 100.0 * total / len(values)

        order = {c: i for i, c in enumerate(self.codes)}
        dims = []
        dim_scores: dict[str, float] = {}
        for dim in DIMENSIONS:
            if not self.active[dim]:
                continue
            values = [v for _, v in self.items[dim]]
            score = mean(values)
            dim_scores[dim] = score
            dims.append(
                {
                    "id": dim,
                    "label": DIMENSION_LABELS[dim],
                    "weight": weights.get(dim, 0),
                    "score": r1(score),
                    "items": len(values),
                    "failing": sum(1 for v in values if v < 1),
                }
            )
        used = [d for d in dim_scores if weight(d) > 0]
        if used:
            num = 0.0
            den = 0.0
            for d in used:
                num += weight(d) * dim_scores[d]
                den += weight(d)
            overall = num / den
        else:
            overall = 0.0

        class_names: dict[str, str] = {}
        for ci in self.cis:
            class_names.setdefault(ci["cls"].lower(), ci["cls"])
        classes = []
        for key, label in class_names.items():
            scores: dict[str, float] = {}
            for dim in DIMENSIONS:
                vals = [v for c, v in self.items[dim] if c is not None and c.lower() == key]
                if vals:
                    scores[dim] = mean(vals)
            cused = [d for d in scores if weight(d) > 0]
            num = den = 0.0
            for d in cused:
                num += weight(d) * scores[d]
                den += weight(d)
            cscore = num / den if den else 0.0
            classes.append(
                {
                    "class": label,
                    "ci_count": sum(1 for ci in self.cis if ci["cls"].lower() == key),
                    "overall": r1(cscore),
                    "scores": {d: r1(s) for d, s in scores.items()},
                }
            )
        classes.sort(key=lambda c: (c["overall"], c["class"].lower()))

        ci_scores: list[float | None] = []
        for ci in self.cis:
            vals = self.values[ci["idx"]]
            num = den = 0.0
            for d in DIMENSIONS:
                if d in vals and self.active[d] and weight(d) > 0:
                    num += weight(d) * vals[d]
                    den += weight(d)
            ci_scores.append(100.0 * num / den if den else None)

        severity_rank = SEVERITY_ORDER
        dim_rank = {d: i for i, d in enumerate(DIMENSIONS)}
        by_ci: dict[int, list[dict[str, Any]]] = {}
        rel_issues: list[dict[str, Any]] = []
        for issue in self.issues:
            if issue["subject_type"] == "ci":
                by_ci.setdefault(issue["idx"], []).append(issue)
            else:
                rel_issues.append(issue)
        failing: list[dict[str, Any]] = []
        ranked = sorted(
            by_ci,
            key=lambda i: (
                -1.0 if ci_scores[i] is None else r1(ci_scores[i]),
                i,
            ),
        )
        for idx in ranked:
            ci = self.cis[idx]
            issues = sorted(
                by_ci[idx],
                key=lambda s: (
                    dim_rank[s["dimension"]],
                    severity_rank[s["severity"]],
                    order[s["code"]],
                ),
            )
            score = None if ci_scores[idx] is None else r1(ci_scores[idx])
            failing.append(
                {
                    "subject_type": "ci",
                    "ci_id": ci["id"],
                    "name": ci["name"],
                    "class": ci["cls"],
                    "score": score,
                    "issues": [_public_issue(s) for s in issues],
                }
            )
        for issue in rel_issues:
            failing.append(
                {
                    "subject_type": "relationship",
                    "ci_id": issue["subject_id"],
                    "name": "",
                    "class": issue["subject_class"],
                    "score": None,
                    "issues": [_public_issue(issue)],
                }
            )
        issue_total = len(self.issues)
        return {
            "tool": "cmdbscore",
            "version": __version__,
            "as_of": self.as_of,
            "summary": {
                "overall": r1(overall),
                "grade": grade(r1(overall)),
                "ci_count": len(self.cis),
                "relationship_count": len(self.inv["rels"]),
                "class_count": len(classes),
                "failing_cis": len(by_ci),
                "issue_count": issue_total,
            },
            "dimensions": dims,
            "classes": classes,
            "failing": failing,
            "warnings": self.warnings,
        }


def _num(x: Any) -> str:
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def _public_issue(issue: dict[str, Any]) -> dict[str, str]:
    return {
        "dimension": issue["dimension"],
        "severity": issue["severity"],
        "code": issue["code"],
        "message": issue["message"],
    }


def score_inventory(inventory: dict[str, Any], cfg: dict[str, Any], as_of: str) -> dict[str, Any]:
    """Score ``inventory`` (see loader.build_inventory) as of the given YYYY-MM-DD date."""
    return _Engine(inventory, cfg, as_of).run()
