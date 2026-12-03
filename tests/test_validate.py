from __future__ import annotations

import pytest

from cmdbscore.validate import (
    format_mac,
    ip_problem,
    is_placeholder,
    levenshtein,
    mac_problem,
    normalize_mac,
    parse_as_of,
    parse_timestamp,
)

KNOWN = {"unknown", "tbd"}


@pytest.mark.parametrize(
    "value",
    ["192.0.2.10", "198.51.100.254", "10.1.2.3", "2001:db8::1", "2001:db8:0:0:0:0:0:1",
     "::ffff:192.0.2.1", "fd00::5", "1::"],
)  # fmt: skip
def test_good_ips(value):
    assert ip_problem(value) is None


@pytest.mark.parametrize(
    "value",
    ["192.0.2.300", "198.51.100", "ten.0.0.1", "1.2.3.4.5", "01.2.3.4", "", "2001:db8::zz",
     "2001:db8:::1", "1::2::3", ":1:2:3:4:5:6:7", "1:2:3:4:5:6:7:8:9", "1:2:3:4:5:6:7",
     "1.2.3.4::", "12345::1", "1:2:3:4:5:6:7:8::"],
)  # fmt: skip
def test_malformed_ips(value):
    assert ip_problem(value) == "not a valid IPv4 or IPv6 address"


@pytest.mark.parametrize(
    "value",
    ["0.0.0.0", "127.0.0.1", "169.254.1.1", "224.0.0.1", "255.255.255.255", "::", "::1",
     "fe80::1", "febf::1", "ff02::1"],
)  # fmt: skip
def test_unusable_ips(value):
    assert ip_problem(value) == "not a usable host address"


def test_mac_forms_normalise_the_same():
    expected = "00005e005301"
    for value in ["00:00:5E:00:53:01", "00-00-5e-00-53-01", "0000.5e00.5301", "00005E005301"]:
        assert normalize_mac(value) == expected
        assert mac_problem(value) is None
    assert format_mac(expected) == "00:00:5e:00:53:01"


@pytest.mark.parametrize(
    "value,reason",
    [
        ("00:00:5E:00:53", "not a valid MAC address"),
        ("ZZ:00:5E:00:53:01", "not a valid MAC address"),
        ("00:00-5E:00:53:01", "not a valid MAC address"),
        ("00:00:00:00:00:00", "all zeros or all ones"),
        ("ff:ff:ff:ff:ff:ff", "all zeros or all ones"),
        ("01:00:5e:00:53:01", "multicast address"),
    ],
)
def test_bad_macs(value, reason):
    assert mac_problem(value) == reason


def test_timestamps():
    assert parse_timestamp("1970-01-01 00:00:00") == 0
    assert parse_timestamp("2026-12-01") == parse_timestamp("2026-12-01T00:00:00Z")
    assert parse_timestamp("2026-12-01 10:30") == parse_timestamp("2026-12-01 10:30:00")
    assert parse_timestamp("2026-12-01T10:30:00.250Z") == parse_timestamp("2026-12-01 10:30:00")
    for bad in ["", "yesterday", "2026-13-01", "2026-02-30", "2026-12-01 25:00:00", "1969-12-31",
                "12/01/2026", "2026-12-01 10:30:00+05:30"]:  # fmt: skip
        assert parse_timestamp(bad) is None


def test_as_of_is_end_of_day():
    assert parse_as_of("2026-12-01") == parse_timestamp("2026-12-02")
    with pytest.raises(ValueError):
        parse_as_of("2026-12-01 10:00")
    with pytest.raises(ValueError):
        parse_as_of("soon")


def test_placeholders():
    assert is_placeholder("UNKNOWN", KNOWN)
    assert is_placeholder("0000000", KNOWN)
    assert is_placeholder("xx", KNOWN)
    assert not is_placeholder("", KNOWN)
    assert not is_placeholder("SN12345678", KNOWN)


def test_levenshtein():
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("same", "same") == 0
    assert levenshtein("", "abc") == 3
    assert levenshtein("abc", "") == 3
