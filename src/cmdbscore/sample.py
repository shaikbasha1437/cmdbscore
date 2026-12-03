"""Generate the synthetic sample CMDB export that ships in examples/.

Everything here is invented: host names, serial numbers, people and organisations are made up,
addresses come from the reserved documentation ranges (192.0.2.0/24, 198.51.100.0/24), MAC
addresses from the documentation block 00:00:5E:00:53:xx, and the domain is example.com.
The output is a pure function of the code (no random numbers), so it never changes by accident.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SAMPLE_AS_OF = "2026-12-01"
DOMAIN = "corp.example.com"

SERVER_COLUMNS = [
    "sys_id", "name", "sys_class_name", "dns_domain", "ip_address", "mac_address", "serial_number",
    "manufacturer", "model_id", "os", "location", "environment", "install_status",
    "discovery_source", "owned_by", "support_group", "assigned_to", "last_discovered",
    "sys_updated_on",
]  # fmt: skip
COMPUTER_COLUMNS = [
    "sys_id", "name", "serial_number", "manufacturer", "model_id", "os", "location",
    "install_status", "mac_address", "assigned_to", "owned_by", "support_group",
    "last_discovered", "sys_updated_on",
]  # fmt: skip

PEOPLE = [
    "Avery Stone", "Jordan Reyes", "Morgan Ellis", "Riley Chen", "Casey Brooks", "Taylor Nguyen",
    "Quinn Foster", "Rowan Patel", "Skyler Moore", "Devon Hayes",
]  # fmt: skip
SUPPORT = {
    "web": "Platform Ops", "app": "Platform Ops", "db": "Database Team",
    "cache": "Platform Ops", "batch": "Data Engineering", "mq": "Integration Team",
}  # fmt: skip
SERVER_MAKERS = [
    ("Acme Compute", "AC-R640"),
    ("Globex Systems", "GX-2200"),
    ("Initech Hardware", "IH-880"),
]
LAPTOP_MAKERS = [
    ("Acme Compute", "AC-Book 14"),
    ("Globex Systems", "GX-Lite 13"),
    ("Initech Hardware", "IH-Slate 15"),
]
ROLES = ["web", "app", "db", "cache", "batch", "mq"]
LOCATIONS = ["DC-East", "DC-West", "Cloud-Region-1"]
ENVIRONMENTS = ["Production", "Production", "Production", "Test", "Development"]


def _h(tag: str, i: int, mod: int) -> int:
    digest = hashlib.sha1(f"{tag}:{i}".encode()).hexdigest()
    return int(digest[:12], 16) % mod


def _sys_id(kind: str, i: int) -> str:
    return hashlib.sha1(f"cmdbscore-sample:{kind}:{i}".encode()).hexdigest()[:32]


def _stamp(days_ago: int, tag: str, i: int) -> str:
    base = datetime(2026, 12, 1, tzinfo=timezone.utc) - timedelta(days=days_ago)
    base = base.replace(hour=_h(tag + "h", i, 24), minute=_h(tag + "m", i, 60), second=0)
    return base.strftime("%Y-%m-%d %H:%M:%S")


def _csv(columns: list[str], rows: list[dict[str, str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return buffer.getvalue()


def _servers() -> tuple[list[dict[str, str]], list[str]]:
    rows: list[dict[str, str]] = []
    stale = {
        5: 142,
        11: 210,
        19: 301,
        27: 188,
        33: 120,
        40: 260,
        1: 95,
        16: 77,
        23: 164,
        35: 230,
        2: 88,
        4: 101,
        9: 130,
        13: 75,
        21: 150,
        25: 200,
        29: 96,
        37: 111,
        42: 240,
    }
    for i in range(48):
        role = ROLES[i // 8]
        n = i % 8 + 1
        maker, model = SERVER_MAKERS[_h("maker", i, 3)]
        ip_net = "192.0.2" if i < 30 else "198.51.100"
        ip_host = i + 10 if i < 30 else i + 20
        days = stale.get(i, 1 + _h("age", i, 40))
        stamp = _stamp(days, "srv", i)
        row = {
            "sys_id": _sys_id("server", i),
            "name": f"srv-{role}-{n:02d}",
            "sys_class_name": "cmdb_ci_server",
            "dns_domain": DOMAIN,
            "ip_address": f"{ip_net}.{ip_host}",
            "mac_address": f"00:00:5E:00:53:{i + 1:02X}",
            "serial_number": f"SN{10000000 + _h('serial', i, 89999999)}",
            "manufacturer": maker,
            "model_id": model,
            "os": "Linux (enterprise 9)" if role != "mq" else "Windows Server (2022)",
            "location": LOCATIONS[_h("loc", i, 3)],
            "environment": ENVIRONMENTS[_h("env", i, 5)],
            "install_status": "Installed",
            "discovery_source": "Discovery" if i % 7 else "Integration",
            "owned_by": PEOPLE[_h("owner", i, len(PEOPLE))],
            "support_group": SUPPORT[role],
            "assigned_to": "",
            "last_discovered": stamp,
            "sys_updated_on": stamp,
        }
        rows.append(row)
    # Defects, each at a fixed position so the output never moves.
    for i in (3, 14, 22, 38, 18, 26, 5, 10, 30, 41, 8):
        rows[i]["owned_by"] = ""
        rows[i]["support_group"] = ""
    for i in (9, 30, 21, 39):
        rows[i]["serial_number"] = ""
    for i in (17, 4, 33, 43):
        rows[i]["os"] = ""
    rows[25]["ip_address"] = ""
    rows[12]["ip_address"] = "192.0.2.300"
    rows[36]["ip_address"] = "198.51.100"
    rows[41]["ip_address"] = "ten.0.0.1"
    rows[3]["ip_address"] = "192.0.2.256"
    rows[19]["ip_address"] = "198.51.100.1.5"
    rows[33]["ip_address"] = "::zz"
    rows[7]["mac_address"] = "00:00:5E:00:53"
    rows[29]["mac_address"] = "ZZ:00:5E:00:53:1D"
    rows[20]["install_status"] = "Decommissioned"
    rows[45]["install_status"] = "Unknown"
    rows[6]["install_status"] = "Offline"
    rows[15]["serial_number"] = "0000000000"
    rows[31]["serial_number"] = "TBD"
    rows[34]["serial_number"] = rows[10]["serial_number"]  # duplicate serial
    rows[37]["mac_address"] = rows[8]["mac_address"]  # duplicate MAC address
    rows[44]["last_discovered"] = ""
    rows[44]["sys_updated_on"] = ""
    rows[46]["last_discovered"] = "2027-03-14 08:00:00"
    rows[46]["sys_updated_on"] = "2027-03-14 08:00:00"
    rows[47]["install_status"] = "Retired"
    rows[47]["last_discovered"] = _stamp(400, "srv", 47)
    rows[47]["sys_updated_on"] = _stamp(400, "srv", 47)
    ids = [r["sys_id"] for r in rows]

    extra = []
    twin = dict(rows[2])  # same name and domain as srv-web-03, different record
    twin.update(sys_id=_sys_id("server", 48), ip_address="198.51.100.200", mac_address="00:00:5E:00:53:C8",
                serial_number="SN20000048")  # fmt: skip
    extra.append(twin)
    near = dict(rows[27])  # srv-cache-04 spelled with a typo
    near.update(sys_id=_sys_id("server", 49), name="srv-cach-04", ip_address="198.51.100.201",
                mac_address="00:00:5E:00:53:C9", serial_number="SN20000049",
                last_discovered=_stamp(9, "srv", 49), sys_updated_on=_stamp(9, "srv", 49))  # fmt: skip
    extra.append(near)
    placeholder = dict(rows[0])
    placeholder.update(sys_id=_sys_id("server", 50), name="test", ip_address="198.51.100.202",
                       mac_address="00:00:5E:00:53:CA", serial_number="SN20000050")  # fmt: skip
    extra.append(placeholder)
    rows.extend(extra)
    ids.extend(r["sys_id"] for r in extra)
    return rows, ids


def _computers() -> tuple[list[dict[str, str]], list[str]]:
    rows: list[dict[str, str]] = []
    for i in range(36):
        maker, model = LAPTOP_MAKERS[_h("lmaker", i, 3)]
        stamp = _stamp(1 + _h("lage", i, 60), "lt", i)
        person = PEOPLE[_h("lowner", i, len(PEOPLE))]
        rows.append(
            {
                "sys_id": _sys_id("computer", i),
                "name": f"lt-ex-{i + 1:04d}",
                "serial_number": f"LT{50000000 + _h('lserial', i, 49999999)}",
                "manufacturer": maker,
                "model_id": model,
                "os": "Windows 11",
                "location": LOCATIONS[_h("lloc", i, 3)],
                "install_status": "Installed",
                "mac_address": f"00:00:5E:00:53:{0x80 + i:02X}",
                "assigned_to": person,
                "owned_by": person,
                "support_group": "Service Desk",
                "last_discovered": stamp,
                "sys_updated_on": stamp,
            }
        )
    rows[3]["serial_number"] = ""
    rows[9]["model_id"] = ""
    rows[14]["install_status"] = "Retired"
    rows[14]["last_discovered"] = _stamp(240, "lt", 14)
    rows[14]["sys_updated_on"] = _stamp(240, "lt", 14)
    for field in ("assigned_to", "owned_by", "support_group"):
        rows[20][field] = ""
    for i, days in ((25, 200), (2, 120), (8, 150), (19, 330), (27, 101)):
        rows[i]["last_discovered"] = _stamp(days, "lt", i)
        rows[i]["sys_updated_on"] = _stamp(days, "lt", i)
    rows[30]["mac_address"] = "00-00-5E-00-53"
    rows[33]["install_status"] = "Lost"
    return rows, [r["sys_id"] for r in rows]


def _services() -> tuple[list[dict[str, Any]], dict[str, str]]:
    spec = [
        ("cmdb_ci_service_business", "Online Ordering", "Avery Stone", "Business Office"),
        ("cmdb_ci_service_business", "Management Reporting", "Jordan Reyes", "Business Office"),
        ("cmdb_ci_service_business", "Employee Workplace", "", "Business Office"),
        ("cmdb_ci_service_business", "Partner Portal", "Morgan Ellis", "Business Office"),
        ("cmdb_ci_service_technical", "Web Hosting", "Riley Chen", "Platform Ops"),
        ("cmdb_ci_service_technical", "Data Platform", "Casey Brooks", "Data Engineering"),
        ("cmdb_ci_service_technical", "End User Computing", "Taylor Nguyen", "Service Desk"),
        ("cmdb_ci_service_technical", "Legacy Batch Scheduling", "Quinn Foster", "Platform Ops"),
        ("cmdb_ci_service_auto", "Customer Portal - Prod", "Rowan Patel", "Platform Ops"),
        ("cmdb_ci_service_auto", "Order Processing - Prod", "Skyler Moore", "Integration Team"),
        ("cmdb_ci_service_auto", "Reporting Engine - Prod", "Devon Hayes", "Data Engineering"),
        ("cmdb_ci_service_auto", "Endpoint Agent Platform", "Taylor Nguyen", "Service Desk"),
        ("cmdb_ci_service_auto", "Archive Retrieval - Prod", "Quinn Foster", ""),
        ("cmdb_ci_business_app", "Order Management", "Avery Stone", "Platform Ops"),
        ("cmdb_ci_business_app", "Analytics Suite", "Jordan Reyes", "Data Engineering"),
        ("cmdb_ci_business_app", "Customer Portal App", "Rowan Patel", "Platform Ops"),
        ("cmdb_ci_business_app", "Legacy Ledger", "", ""),
    ]
    records: list[dict[str, Any]] = []
    ids: dict[str, str] = {}
    for i, (cls, name, owner, group) in enumerate(spec):
        sid = _sys_id("service", i)
        ids[name] = sid
        stamp = _stamp(2 + _h("sage", i, 30), "svc", i)
        if name == "Archive Retrieval - Prod":
            stamp = _stamp(410, "svc", i)
        record: dict[str, Any] = {
            "sys_id": sid,
            "name": name,
            "sys_class_name": cls,
            "install_status": "Installed",
            "environment": "Production",
            "sys_updated_on": stamp,
        }
        if owner:
            # Table API style reference: the value is an id, the display value the readable name.
            record["owned_by"] = {"value": _sys_id("person", i), "display_value": owner}
        else:
            record["owned_by"] = ""
        record["support_group"] = group
        records.append(record)
    return records, ids


def _relationships(
    server_ids: list[str], computer_ids: list[str], svc: dict[str, str]
) -> list[dict[str, str]]:
    rels: list[dict[str, str]] = []
    dep = "Depends on::Used by"
    runs = "Runs on::Runs"

    def add(parent: str, child: str, kind: str) -> None:
        rels.append({"parent": parent, "child": child, "type": kind})

    web = server_ids[0:8]
    app = server_ids[8:16]
    db = server_ids[16:24]
    cache = server_ids[24:32]
    batch = server_ids[32:40]
    mq = server_ids[40:48]
    orphans = {6, 18, 28, 43, 1, 23, 33}
    skip = {server_ids[i] for i in orphans}

    def sadd(parent: str, child: str, kind: str) -> None:
        if parent not in skip and child not in skip:
            add(parent, child, kind)

    for k in range(8):
        sadd(web[k], app[k], dep)
        sadd(app[k], db[k], dep)
        sadd(app[k], cache[k], dep)
    for k in range(4):
        sadd(svc["Customer Portal - Prod"], web[k], runs)
        sadd(svc["Customer Portal - Prod"], app[k], runs)
        sadd(svc["Order Processing - Prod"], app[k + 4], runs)
        sadd(svc["Order Processing - Prod"], db[k], runs)
        sadd(svc["Order Processing - Prod"], mq[k], runs)
    for k in range(8):
        sadd(svc["Reporting Engine - Prod"], batch[k], runs)
    for k in range(4, 8):
        sadd(svc["Reporting Engine - Prod"], db[k], runs)
    for cid in [c for i, c in enumerate(computer_ids) if i not in (4, 17, 29, 35, 7, 12, 22)]:
        add(svc["Endpoint Agent Platform"], cid, runs)
    for tech, apps in [
        ("Web Hosting", ["Customer Portal - Prod"]),
        ("Data Platform", ["Reporting Engine - Prod", "Order Processing - Prod"]),
        ("End User Computing", ["Endpoint Agent Platform"]),
    ]:
        for a in apps:
            add(svc[tech], svc[a], dep)
    add(svc["Online Ordering"], svc["Web Hosting"], dep)
    add(svc["Online Ordering"], svc["Order Management"], dep)
    add(svc["Management Reporting"], svc["Data Platform"], dep)
    add(svc["Employee Workplace"], svc["End User Computing"], dep)
    add(svc["Order Management"], svc["Order Processing - Prod"], dep)
    add(svc["Analytics Suite"], svc["Reporting Engine - Prod"], dep)
    add(svc["Customer Portal App"], svc["Customer Portal - Prod"], dep)
    # Broken relationships: two point to CIs that are not in the export, one to itself.
    add(svc["Customer Portal - Prod"], "9f2c4d6e8a0b1c3d5e7f9a1b3c5d7e9f", dep)
    add("0a1b2c3d4e5f60718293a4b5c6d7e8f9", server_ids[1], dep)
    add(server_ids[2], server_ids[2], dep)
    return rels


def generate_sample() -> dict[str, str]:
    """Return the sample files as ``{file name: text}``."""
    servers, server_ids = _servers()
    computers, computer_ids = _computers()
    computers[5]["serial_number"] = servers[13]["serial_number"]  # serial shared across classes
    services, svc_ids = _services()
    rels = _relationships(server_ids, computer_ids, svc_ids)
    return {
        "cmdb_ci_server.csv": _csv(SERVER_COLUMNS, servers),
        "cmdb_ci_computer.csv": _csv(COMPUTER_COLUMNS, computers),
        "cmdb_ci_service.json": json.dumps({"result": services}, indent=2) + "\n",
        "cmdb_rel_ci.csv": _csv(["parent", "child", "type"], rels),
    }


def write_sample(directory: str) -> list[str]:
    """Write the sample files into ``directory`` and return their paths."""
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in generate_sample().items():
        path = out / name
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        written.append(str(path))
    return written
