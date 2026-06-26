"""Pure parsers for NetBSD command output.

These functions are intentionally side-effect free and take raw command text in,
returning a flat ``dict`` of typed fields. They are the heart of the exporter and
are covered by unit tests against captured fixtures.

The parsing logic mirrors what real AirPort Time Capsule (NetBSD) hardware emits
from ``envstat``, ``atactl``, ``sysctl``, ``vmstat`` and ``netstat``.
"""

from __future__ import annotations

import re
import time
from datetime import datetime


def _num(s: str):
    """Return the first integer/float substring of ``s`` (as text), or None."""
    m = re.search(r"-?\d+(?:\.\d+)?", s or "")
    return m.group(0) if m else None


def parse_envstat(text: str) -> dict:
    """Parse ``envstat`` output: fan speed/duty and board temperatures."""
    out: dict = {}
    externals = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        label, _, rest = line.partition(":")
        label = label.strip()
        n = _num(rest)
        if n is None:
            continue
        val = float(n)
        if label == "Fan_rpm":
            out["fan_rpm"] = int(val)
        elif label == "Fan_dcy":
            out["fan_duty_pct"] = int(val)
        elif label == "T_internal":
            out["board_temp_c"] = round(val, 1)
        elif label.startswith("T_external"):
            externals.append(val)
    if externals:
        out["board_temp_max_c"] = round(max(externals), 1)
    return out


def parse_smart(text: str) -> dict:
    """Parse ``atactl <dev> smart status``: SMART attributes by ID."""
    ids = {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        left, _, right = line.partition("\t")
        head = left.split()
        if not head or not head[0].isdigit():
            continue
        raw = _num(right)
        if raw is not None:
            ids[int(head[0])] = int(float(raw))
    out: dict = {}
    amap = {
        194: "disk_temp_c",
        190: "airflow_temp_c",
        9: "power_on_hours",
        5: "smart_reallocated",
        197: "smart_pending",
        12: "power_cycles",
        4: "start_stop_count",
        193: "load_cycle_count",
        199: "smart_crc_errors",
    }
    for aid, key in amap.items():
        if aid in ids:
            out[key] = ids[aid]
    realloc = out.get("smart_reallocated", 0)
    pending = out.get("smart_pending", 0)
    out["disk_health"] = "OK" if realloc == 0 and pending == 0 else "WARN"
    return out


def parse_identify(text: str) -> dict:
    """Parse ``atactl <dev> identify``: disk model, serial and capacity."""
    out: dict = {}
    for line in text.splitlines():
        if line.startswith("Model:"):
            m = re.search(r"Model:\s*(.+?)(?:,\s*Rev:|$)", line)
            if m:
                out["disk_model"] = m.group(1).strip()
            s = re.search(r"Serial #:\s*(\S+)", line)
            if s:
                out["disk_serial"] = s.group(1).strip()
        elif line.startswith("Capacity"):
            n = _num(line)
            if n:
                out["disk_capacity_gb"] = int(float(n))
    return out


def parse_sysctl(text: str, now: float | None = None) -> dict:
    """Parse ``sysctl`` output: model, cpu count, RAM, uptime and load averages.

    Uptime is derived from ``kern.boottime``. The device reports boot time as a
    *local* wall-clock string, so we prefer the device's own current wall clock
    (the ``device_now`` line injected by the remote command) to compute uptime —
    that keeps the subtraction timezone-independent regardless of the exporter
    container's timezone. We fall back to ``now`` (UTC epoch) only when the
    device clock is unavailable.
    """
    if now is None:
        now = time.time()
    out: dict = {}

    device_now_dt: datetime | None = None
    for line in text.splitlines():
        if line.strip().startswith("device_now = "):
            _, _, dval = line.partition(" = ")
            try:
                device_now_dt = datetime.strptime(dval.strip(), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                device_now_dt = None
            break

    for line in text.splitlines():
        if line.startswith("vm.loadavg"):
            nums = re.findall(r"\d+\.\d+", line)
            if len(nums) >= 3:
                out["load1"], out["load5"], out["load15"] = (
                    float(nums[0]), float(nums[1]), float(nums[2]))
            continue
        if " = " not in line:
            continue
        key, _, val = line.partition(" = ")
        key, val = key.strip(), val.strip()
        if key == "hw.model":
            out["model"] = val
        elif key == "hw.ncpu":
            out["ncpu"] = int(_num(val) or 0)
        elif key == "hw.physmem64":
            out["ram_total_bytes"] = int(_num(val) or 0)
        elif key == "kern.boottime":
            try:
                bt = datetime.strptime(val, "%a %b %d %H:%M:%S %Y")
                if device_now_dt is not None:
                    up = int((device_now_dt - bt).total_seconds())
                else:
                    up = int(now - bt.timestamp())
                if up > 0:
                    out["uptime_seconds"] = up
            except Exception:  # noqa: BLE001
                pass
    return out


def parse_ecc(text: str) -> dict:
    """Parse ECC/SATA error counters from ``sysctl`` hardware nodes."""
    ecc_c = ecc_u = sata = 0
    for line in text.splitlines():
        if " = " not in line:
            continue
        key, _, val = line.partition(" = ")
        key = key.strip()
        v = int(_num(val) or 0)
        if "ecc-err" in key:
            if "uncorrected" in key:
                ecc_u += v
            elif "corrected" in key:
                ecc_c += v
        elif "ahcisata" in key and "error" in key:
            sata += v
    return {"ecc_corrected": ecc_c, "ecc_uncorrected": ecc_u, "sata_errors": sata}


def parse_vmstat(text: str) -> dict:
    """Parse ``vmstat``: CPU user/sys/idle percentages and free memory."""
    out: dict = {}
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for line in reversed(lines):
        parts = line.split()
        if len(parts) >= 18 and all(re.fullmatch(r"-?\d+", p) for p in parts):
            out["cpu_user_pct"] = int(parts[-3])
            out["cpu_sys_pct"] = int(parts[-2])
            out["cpu_idle_pct"] = int(parts[-1])
            out["mem_free_bytes"] = int(parts[3]) * 1024
            break
    return out


def parse_netstat(text: str, lan_net: str = "") -> dict:
    """Parse ``netstat -ib`` for the LAN interface RX/TX byte counters.

    Returns raw cumulative counters only; throughput rates are derived by the
    caller across successive scrapes.
    """
    rx = tx = None
    for line in text.splitlines():
        if not lan_net:
            continue
        if ("/%s" % lan_net) in line or (" %s/" % lan_net) in line or \
           re.search(r"\b%s\b" % re.escape(lan_net), line):
            nums = re.findall(r"\d{4,}", line)
            if len(nums) >= 2:
                rx, tx = int(nums[-2]), int(nums[-1])
                break
    out: dict = {}
    if rx is None:
        return out
    out["net_rx_bytes"], out["net_tx_bytes"] = rx, tx
    return out
