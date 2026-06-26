"""Runtime configuration, sourced from environment variables.

Every setting has a sensible default so the exporter can run with nothing but
``SSH_PASS`` set (and optionally a disk ``MOUNT_PATH``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Config:
    """Immutable view of the exporter configuration."""

    # HTTP server
    listen_host: str = os.environ.get("LISTEN_HOST", "0.0.0.0")
    listen_port: int = _int("LISTEN_PORT", 8080)
    metrics_prefix: str = os.environ.get("METRICS_PREFIX", "timecapsule")

    # Disk probe (statvfs over a mounted SMB share). Disabled when the path is
    # empty or does not exist on the container/host.
    mount_path: str = os.environ.get("MOUNT_PATH", "")
    disk_refresh_seconds: int = _int("REFRESH_SECONDS", 60)
    disk_timeout_seconds: int = _int("PROBE_TIMEOUT", 15)

    # Hardware probe (SSH into the NetBSD Time Capsule).
    ssh_host: str = os.environ.get("SSH_HOST", "")
    ssh_user: str = os.environ.get("SSH_USER", "root")
    ssh_pass: str = os.environ.get("SSH_PASS", "")
    ssh_refresh_seconds: int = _int("SSH_REFRESH_SECONDS", 120)
    ssh_timeout_seconds: int = _int("SSH_TIMEOUT", 25)
    ata_dev: str = os.environ.get("ATA_DEV", "wd0")
    # LAN prefix used to pick the right interface row out of ``netstat -ib``.
    lan_net: str = os.environ.get("LAN_NET", "")

    @property
    def disk_enabled(self) -> bool:
        return bool(self.mount_path) and os.path.isdir(self.mount_path)

    @property
    def hw_enabled(self) -> bool:
        return bool(self.ssh_host) and bool(self.ssh_pass)


def load_config() -> Config:
    return Config()
