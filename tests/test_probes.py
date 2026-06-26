"""Tests for probes: disk (real statvfs subprocess) and SSH (mocked)."""

from __future__ import annotations

import tempfile
import types

import pytest

from airport_tc_exporter import probes
from airport_tc_exporter.config import Config


def _combined_fixture() -> str:
    import os
    fix = os.path.join(os.path.dirname(__file__), "fixtures")

    def r(n):
        with open(os.path.join(fix, n), encoding="utf-8") as fh:
            return fh.read()
    return "\n".join([
        r("envstat.txt"),
        "##ATA##", r("smart.txt"),
        "##ID##", r("identify.txt"),
        "##SYS##", r("sysctl.txt"),
        "##ECC##", r("ecc.txt"),
        "##VM##", r("vmstat.txt"),
        "##NET##", r("netstat.txt"),
    ])


def test_remote_command_uses_ata_dev():
    cmd = probes.remote_command("sd0")
    assert "atactl sd0 smart status" in cmd
    assert "atactl sd0 identify" in cmd


def test_probe_disk_real_directory():
    # statvfs against a real temp dir exercises the multiprocessing hang-guard.
    with tempfile.TemporaryDirectory() as d:
        cfg = Config(mount_path=d)
        out = probes.probe_disk(cfg)
    assert out["disk_capacity_bytes"] > 0
    assert 0 <= out["disk_used_pct"] <= 100
    assert out["disk_free_bytes"] >= 0


def test_probe_disk_bad_path_raises():
    cfg = Config(mount_path="/this/does/not/exist", disk_timeout_seconds=5)
    with pytest.raises(RuntimeError):
        probes.probe_disk(cfg)


def test_probe_hw_requires_password():
    cfg = Config(ssh_host="10.0.0.9", ssh_pass="")
    with pytest.raises(RuntimeError, match="SSH_PASS"):
        probes.probe_hw(cfg)


def test_probe_hw_parses_mocked_ssh(monkeypatch):
    cfg = Config(ssh_host="10.0.0.9", ssh_pass="secret", lan_net="10.0.92")

    def fake_run(cmd, capture_output, text, timeout):
        assert "sshpass" in cmd[0]
        assert "secret" in cmd
        return types.SimpleNamespace(returncode=0, stdout=_combined_fixture(),
                                     stderr="")
    monkeypatch.setattr(probes.subprocess, "run", fake_run)
    out = probes.probe_hw(cfg)
    assert out["fan_rpm"] == 1490
    assert out["disk_model"] == "ST2000LM003 HN-M201RAD"
    assert out["net_rx_bytes"] == 1234567890


def test_probe_hw_ssh_failure_raises(monkeypatch):
    cfg = Config(ssh_host="10.0.0.9", ssh_pass="secret")

    def fake_run(cmd, capture_output, text, timeout):
        return types.SimpleNamespace(
            returncode=255, stdout="", stderr="ssh: connect to host port 22: timed out")
    monkeypatch.setattr(probes.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="timed out"):
        probes.probe_hw(cfg)
