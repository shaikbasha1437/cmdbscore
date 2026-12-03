"""Small, dependency-free validators. The browser demo mirrors every rule here exactly."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timezone

_IPV4 = re.compile(r"^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$")
_HEX_GROUP = re.compile(r"^[0-9a-fA-F]{1,4}$")
_MAC_COLON = re.compile(r"^[0-9a-f]{2}([:-])[0-9a-f]{2}(\1[0-9a-f]{2}){4}$")
_MAC_DOT = re.compile(r"^[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}$")
_MAC_BARE = re.compile(r"^[0-9a-f]{12}$")
_TS = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})"
    r"(?:[ T]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?)?(?:Z|[+-]00:?00)?$"
)


def is_placeholder(value: str, known: Iterable[str]) -> bool:
    """True for empty-looking values: known filler text, or one character repeated."""
    v = value.strip().lower()
    if not v:
        return False
    if v in known:
        return True
    return len(set(v)) == 1


def parse_ipv4(text: str) -> list[int] | None:
    """Return the four octets, or None. Leading zeros are rejected as ambiguous."""
    m = _IPV4.match(text)
    if not m:
        return None
    parts = m.groups()
    out = []
    for part in parts:
        if len(part) > 1 and part[0] == "0":
            return None
        n = int(part)
        if n > 255:
            return None
        out.append(n)
    return out


def _ipv4_usable(octets: list[int]) -> bool:
    a, b = octets[0], octets[1]
    if a == 0 or a == 127 or a >= 224:
        return False
    return not (a == 169 and b == 254)


def _ipv6_usable(text: str) -> bool | None:
    """None when ``text`` is not an IPv6 address, else whether it is a usable unicast one."""
    if text.count("::") > 1 or ":::" in text:
        return None
    head, sep, tail = text.partition("::")
    hg = head.split(":") if head else []
    tg = tail.split(":") if tail else []
    if not sep and not head:
        return None
    groups = hg + tg
    count = 0
    for i, g in enumerate(groups):
        if "." in g:
            in_tail = (not sep) or i >= len(hg)
            if i != len(groups) - 1 or not in_tail or parse_ipv4(g) is None:
                return None
            count += 2
        elif _HEX_GROUP.match(g):
            count += 1
        else:
            return None
    if sep:
        if count > 7:
            return None
    elif count != 8:
        return None
    if sep and not hg:
        if not tg:
            return False  # ::
        return not (len(tg) == 1 and "." not in tg[0] and int(tg[0], 16) == 1)  # ::1
    first = int(hg[0], 16) if "." not in hg[0] else 0
    if (first & 0xFFC0) == 0xFE80 or (first >> 8) == 0xFF:
        return False
    return True


def ip_problem(value: str) -> str | None:
    """None when ``value`` is a usable IPv4 or IPv6 address, else a short reason."""
    octets = parse_ipv4(value)
    if octets is not None:
        return None if _ipv4_usable(octets) else "not a usable host address"
    usable = _ipv6_usable(value)
    if usable is None:
        return "not a valid IPv4 or IPv6 address"
    return None if usable else "not a usable host address"


def normalize_mac(value: str) -> str | None:
    """Twelve lower-case hex digits for a well-formed MAC address, else None."""
    v = value.strip().lower()
    if _MAC_COLON.match(v):
        return v.replace(":", "").replace("-", "")
    if _MAC_DOT.match(v):
        return v.replace(".", "")
    if _MAC_BARE.match(v):
        return v
    return None


def mac_problem(value: str) -> str | None:
    hexed = normalize_mac(value)
    if hexed is None:
        return "not a valid MAC address"
    if hexed == "0" * 12 or hexed == "f" * 12:
        return "all zeros or all ones"
    if int(hexed[1], 16) & 1:
        return "multicast address"
    return None


def format_mac(hexed: str) -> str:
    return ":".join(hexed[i : i + 2] for i in range(0, 12, 2))


def parse_timestamp(value: str) -> int | None:
    """Seconds since the epoch (UTC) for YYYY-MM-DD[ T]hh:mm[:ss], or None."""
    m = _TS.match(value.strip())
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    h = int(m.group(4) or 0)
    mi = int(m.group(5) or 0)
    s = int(m.group(6) or 0)
    if y < 1970:
        return None
    try:
        dt = datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(dt.timestamp())


def parse_as_of(value: str) -> int:
    """Epoch seconds for the end of the given YYYY-MM-DD day (UTC)."""
    secs = parse_timestamp(value) if re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", value) else None
    if secs is None:
        raise ValueError(f"as-of date must look like YYYY-MM-DD, got {value!r}")
    return secs + 86400


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]
