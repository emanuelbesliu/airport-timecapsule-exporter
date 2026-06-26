"""Unit tests for the NetBSD output parsers, against captured fixtures."""

from __future__ import annotations

import os

import pytest

from airport_tc_exporter import parsers, probes

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _read(name: str) -> str:
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def test_parse_envstat():
    out = parsers.parse_envstat(_read("envstat.txt"))
    assert out["fan_rpm"] == 1490
    assert out["fan_duty_pct"] == 38
    assert out["board_temp_c"] == 45.0
    assert out["board_temp_max_c"] == 41.5


def test_parse_smart():
    out = parsers.parse_smart(_read("smart.txt"))
    assert out["disk_temp_c"] == 41
    assert out["airflow_temp_c"] == 39
    assert out["power_on_hours"] == 13480
    assert out["power_cycles"] == 412
    assert out["start_stop_count"] == 1893
    assert out["load_cycle_count"] == 90211
    assert out["smart_reallocated"] == 0
    assert out["smart_pending"] == 0
    assert out["smart_crc_errors"] == 0
    assert out["disk_health"] == "OK"


def test_parse_smart_warns_on_bad_sectors():
    text = "  5 Reallocated_Sector_Ct\t4\n197 Current_Pending_Sector\t2\n"
    out = parsers.parse_smart(text)
    assert out["smart_reallocated"] == 4
    assert out["smart_pending"] == 2
    assert out["disk_health"] == "WARN"


def test_parse_identify():
    out = parsers.parse_identify(_read("identify.txt"))
    assert out["disk_model"] == "ST2000LM003 HN-M201RAD"
    assert out["disk_serial"] == "S321J9AG404857"
    assert out["disk_capacity_gb"] == 2000


def test_parse_sysctl():
    # Pin "now" so uptime is deterministic relative to the fixture boottime.
    from datetime import datetime
    boot = datetime.strptime("Mon Jun  1 09:15:42 2026", "%a %b %d %H:%M:%S %Y")
    now = boot.timestamp() + 3600  # one hour later
    out = parsers.parse_sysctl(_read("sysctl.txt"), now=now)
    assert out["model"] == "Apple Time Capsule"
    assert out["ncpu"] == 1
    assert out["ram_total_bytes"] == 134217728
    assert out["load1"] == 0.21
    assert out["load5"] == 0.18
    assert out["load15"] == 0.15
    assert out["uptime_seconds"] == 3600


def test_parse_sysctl_uptime_uses_device_clock():
    # When the device emits its own wall-clock ("device_now"), uptime must be
    # computed from boottime->device_now (both device-local) and be independent
    # of the container's clock/timezone. Boot 10:36:28, now 11:36:28 -> 3600s.
    text = (
        "hw.model = Apple Time Capsule\n"
        "kern.boottime = Fri Jun 26 10:36:28 2026\n"
        "vm.loadavg = 0.10 0.10 0.10\n"
        "device_now = 2026-06-26 11:36:28\n"
    )
    # Pass a deliberately wrong "now" (epoch 0) to prove it is ignored.
    out = parsers.parse_sysctl(text, now=0.0)
    assert out["uptime_seconds"] == 3600


def test_parse_ecc():
    out = parsers.parse_ecc(_read("ecc.txt"))
    assert out["ecc_corrected"] == 15  # 12 + 3
    assert out["ecc_uncorrected"] == 0
    assert out["sata_errors"] == 0


def test_parse_vmstat():
    out = parsers.parse_vmstat(_read("vmstat.txt"))
    assert out["cpu_user_pct"] == 4
    assert out["cpu_sys_pct"] == 2
    assert out["cpu_idle_pct"] == 94
    # The parser reads column index 3 of the vmstat data row (KB) and converts
    # to bytes; with this fixture that column is 51200.
    assert out["mem_free_bytes"] == 51200 * 1024


def test_parse_netstat():
    out = parsers.parse_netstat(_read("netstat.txt"), lan_net="10.0.92")
    assert out["net_rx_bytes"] == 1234567890
    assert out["net_tx_bytes"] == 987654321


def test_parse_netstat_no_lan_net_is_empty():
    assert parsers.parse_netstat(_read("netstat.txt"), lan_net="") == {}


def test_parse_hw_output_combined():
    combined = "\n".join([
        _read("envstat.txt"),
        "##ATA##", _read("smart.txt"),
        "##ID##", _read("identify.txt"),
        "##SYS##", _read("sysctl.txt"),
        "##ECC##", _read("ecc.txt"),
        "##VM##", _read("vmstat.txt"),
        "##NET##", _read("netstat.txt"),
    ])
    out = probes.parse_hw_output(combined, lan_net="10.0.92")
    # fields from every section made it through
    assert out["fan_rpm"] == 1490
    assert out["disk_temp_c"] == 41
    assert out["disk_model"] == "ST2000LM003 HN-M201RAD"
    assert out["ncpu"] == 1
    assert out["ecc_corrected"] == 15
    assert out["cpu_idle_pct"] == 94
    assert out["net_rx_bytes"] == 1234567890


def test_split_sections():
    sec = probes.split_sections("a\n##ATA##\nb\nc\n##NET##\nd")
    assert sec["ENV"] == "a"
    assert sec["ATA"] == "b\nc"
    assert sec["NET"] == "d"


@pytest.mark.parametrize("text", ["", "garbage with no markers"])
def test_parsers_tolerate_empty(text):
    # None of the parsers should raise on junk input.
    parsers.parse_envstat(text)
    parsers.parse_smart(text)
    parsers.parse_identify(text)
    parsers.parse_sysctl(text)
    parsers.parse_ecc(text)
    parsers.parse_vmstat(text)
    parsers.parse_netstat(text, lan_net="10.0.92")
