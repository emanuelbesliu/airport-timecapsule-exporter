"""Tests for env-driven configuration."""

from __future__ import annotations

import importlib

from airport_tc_exporter import config as config_mod


def _reload(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    importlib.reload(config_mod)
    return config_mod.load_config()


def test_hw_enabled_requires_host_and_pass(monkeypatch, tmp_path):
    cfg = _reload(monkeypatch, SSH_HOST="10.0.0.9", SSH_PASS="x")
    assert cfg.hw_enabled is True


def test_hw_disabled_without_pass(monkeypatch):
    monkeypatch.delenv("SSH_PASS", raising=False)
    cfg = _reload(monkeypatch, SSH_HOST="10.0.0.9")
    monkeypatch.delenv("SSH_PASS", raising=False)
    importlib.reload(config_mod)
    cfg = config_mod.Config(ssh_host="10.0.0.9", ssh_pass="")
    assert cfg.hw_enabled is False


def test_disk_enabled_only_for_real_dir(monkeypatch, tmp_path):
    cfg = config_mod.Config(mount_path=str(tmp_path))
    assert cfg.disk_enabled is True
    assert config_mod.Config(mount_path="/no/such/dir").disk_enabled is False
    assert config_mod.Config(mount_path="").disk_enabled is False


def test_int_env_fallback_on_garbage(monkeypatch):
    cfg = _reload(monkeypatch, LISTEN_PORT="not-a-number")
    assert cfg.listen_port == 8080  # falls back to default


def teardown_module(module):
    # Restore a clean module state for other test files.
    importlib.reload(config_mod)
