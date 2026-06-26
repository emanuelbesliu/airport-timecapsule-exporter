"""Probes that gather raw data from the Time Capsule.

Two independent, hang-guarded probes:

* :func:`probe_disk` runs ``os.statvfs`` over a mounted SMB share inside a
  *terminable subprocess* so a stalled mount can never wedge the exporter.
* :func:`probe_hw` SSHes into the NetBSD box and scrapes a battery of tools in a
  single round-trip, then routes each section to the matching parser.

The NetBSD firmware ships OpenSSH 5.9, so the client must re-enable the legacy
``ssh-rsa`` host-key and ``diffie-hellman-group*-sha1`` KEX algorithms.
"""

from __future__ import annotations

import multiprocessing
import os
import re
import subprocess
import time

from . import parsers
from .config import Config

# ---------------------------------------------------------------- disk probe


def _statvfs_worker(mount: str, q) -> None:
    try:
        s = os.statvfs(mount)
        total = s.f_blocks * s.f_frsize
        free = s.f_bavail * s.f_frsize
        used = total - free
        q.put({
            "disk_capacity_bytes": total,
            "disk_used_bytes": used,
            "disk_free_bytes": free,
            "disk_used_pct": round(used / total * 100, 1) if total else 0,
        })
    except Exception as e:  # noqa: BLE001
        q.put({"_error": str(e)})


def probe_disk(cfg: Config) -> dict:
    """Return disk-usage fields for the mounted share, or raise on failure."""
    q: multiprocessing.Queue = multiprocessing.Queue()
    p = multiprocessing.Process(
        target=_statvfs_worker, args=(cfg.mount_path, q), daemon=True)
    p.start()
    p.join(cfg.disk_timeout_seconds)
    if p.is_alive():
        p.terminate()
        p.join(2)
        raise TimeoutError("statvfs timed out after %ss" % cfg.disk_timeout_seconds)
    try:
        r = q.get_nowait()
    except Exception:
        raise RuntimeError("disk probe returned no result")
    if "_error" in r:
        raise RuntimeError(r["_error"])
    return r


# ------------------------------------------------------------------ hw probe

SSH_OPTS = [
    "-oStrictHostKeyChecking=no",
    "-oUserKnownHostsFile=/dev/null",
    "-oHostKeyAlgorithms=+ssh-rsa",
    "-oPubkeyAcceptedAlgorithms=+ssh-rsa",
    "-oKexAlgorithms=+diffie-hellman-group1-sha1,diffie-hellman-group14-sha1",
    "-oConnectTimeout=10",
    "-oPreferredAuthentications=password",
    "-oNumberOfPasswordPrompts=1",
    "-oBatchMode=no",
]


def remote_command(ata_dev: str) -> str:
    """Build the single multi-section command run over SSH."""
    return (
        "/usr/sbin/envstat 2>/dev/null; echo '##ATA##'; "
        "/sbin/atactl %s smart status 2>/dev/null; echo '##ID##'; "
        "/sbin/atactl %s identify 2>/dev/null; echo '##SYS##'; "
        "/sbin/sysctl hw.physmem64 hw.model hw.ncpu kern.boottime vm.loadavg 2>/dev/null; "
        "echo \"device_now = $(date '+%%Y-%%m-%%d %%H:%%M:%%S')\"; "
        "echo '##ECC##'; /sbin/sysctl hw.bcmpax0 hw.bcmpax1 hw.bcmpax2 hw.ahcisata0 2>/dev/null; "
        "echo '##VM##'; /usr/bin/vmstat 2>/dev/null; "
        "echo '##NET##'; /usr/bin/netstat -ib 2>/dev/null"
    ) % (ata_dev, ata_dev)


def split_sections(out: str) -> dict[str, str]:
    """Split combined remote output into named sections on ``##NAME##`` markers."""
    sections: dict[str, str] = {}
    cur = "ENV"
    buf = []
    for line in out.splitlines():
        m = re.match(r"##(\w+)##", line.strip())
        if m:
            sections[cur] = "\n".join(buf)
            cur = m.group(1)
            buf = []
        else:
            buf.append(line)
    sections[cur] = "\n".join(buf)
    return sections


def parse_hw_output(out: str, lan_net: str = "", now: float | None = None) -> dict:
    """Route combined remote output through every section parser."""
    sections = split_sections(out)
    data: dict = {}
    data.update(parsers.parse_envstat(sections.get("ENV", "")))
    data.update(parsers.parse_smart(sections.get("ATA", "")))
    data.update(parsers.parse_identify(sections.get("ID", "")))
    data.update(parsers.parse_sysctl(sections.get("SYS", ""), now=now))
    data.update(parsers.parse_ecc(sections.get("ECC", "")))
    data.update(parsers.parse_vmstat(sections.get("VM", "")))
    data.update(parsers.parse_netstat(sections.get("NET", ""), lan_net=lan_net))
    return data


def probe_hw(cfg: Config) -> dict:
    """SSH into the Time Capsule and return parsed hardware fields, or raise."""
    if not cfg.ssh_pass:
        raise RuntimeError("SSH_PASS not set")
    cmd = ["sshpass", "-p", cfg.ssh_pass, "ssh", *SSH_OPTS,
           "%s@%s" % (cfg.ssh_user, cfg.ssh_host), remote_command(cfg.ata_dev)]
    r = subprocess.run(
        cmd, capture_output=True, text=True, timeout=cfg.ssh_timeout_seconds)
    if r.returncode != 0 and not r.stdout.strip():
        msg = (r.stderr or "ssh failed").strip().splitlines()
        raise RuntimeError(msg[-1][:200] if msg else "ssh failed")
    data = parse_hw_output(r.stdout, lan_net=cfg.lan_net, now=time.time())
    if not data:
        raise RuntimeError("no hardware fields parsed")
    return data
