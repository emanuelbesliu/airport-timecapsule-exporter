"""Shared metric cache, background refreshers, and the Prometheus collector.

The HTTP handlers only ever *read* the cache, so a stalled SSH/SMB probe can
never block a scrape. Each probe stores its last-good values plus its own error
string, so one failing probe never clobbers the other.
"""

from __future__ import annotations

import logging
import threading
import time

from prometheus_client.core import GaugeMetricFamily

from . import probes
from .config import Config

log = logging.getLogger("airport_tc_exporter")

# field name -> (metric suffix, help text). All are gauges.
_NUMERIC_METRICS = {
    # disk
    "disk_capacity_bytes": ("disk_capacity_bytes", "Total disk capacity in bytes"),
    "disk_used_bytes": ("disk_used_bytes", "Used disk space in bytes"),
    "disk_free_bytes": ("disk_free_bytes", "Free disk space in bytes"),
    "disk_used_pct": ("disk_used_percent", "Used disk space as a percentage"),
    # temps / fan
    "fan_rpm": ("fan_rpm", "Chassis fan speed in RPM"),
    "fan_duty_pct": ("fan_duty_percent", "Fan duty cycle percentage"),
    "board_temp_c": ("board_temperature_celsius", "Mainboard internal temperature"),
    "board_temp_max_c": ("board_temperature_max_celsius", "Hottest board sensor"),
    "disk_temp_c": ("disk_temperature_celsius", "Disk temperature (SMART 194)"),
    "airflow_temp_c": ("airflow_temperature_celsius", "Airflow temperature (SMART 190)"),
    # SMART counters
    "power_on_hours": ("disk_power_on_hours", "Disk power-on hours (SMART 9)"),
    "power_cycles": ("disk_power_cycles_total", "Disk power-cycle count (SMART 12)"),
    "start_stop_count": ("disk_start_stop_total", "Disk start/stop count (SMART 4)"),
    "load_cycle_count": ("disk_load_cycle_total", "Disk load/unload count (SMART 193)"),
    "smart_reallocated": ("disk_reallocated_sectors", "Reallocated sectors (SMART 5)"),
    "smart_pending": ("disk_pending_sectors", "Pending sectors (SMART 197)"),
    "smart_crc_errors": ("disk_crc_errors_total", "UDMA CRC errors (SMART 199)"),
    "disk_capacity_gb": ("disk_reported_capacity_gb", "Disk capacity reported by IDENTIFY"),
    # system
    "ncpu": ("cpu_count", "Number of CPUs"),
    "ram_total_bytes": ("memory_total_bytes", "Total physical RAM in bytes"),
    "mem_free_bytes": ("memory_free_bytes", "Free physical RAM in bytes"),
    "uptime_seconds": ("uptime_seconds", "System uptime in seconds"),
    "load1": ("load1", "1-minute load average"),
    "load5": ("load5", "5-minute load average"),
    "load15": ("load15", "15-minute load average"),
    "cpu_user_pct": ("cpu_user_percent", "CPU time in user mode (percent)"),
    "cpu_sys_pct": ("cpu_system_percent", "CPU time in system mode (percent)"),
    "cpu_idle_pct": ("cpu_idle_percent", "CPU idle time (percent)"),
    # error counters
    "ecc_corrected": ("ecc_corrected_total", "Corrected ECC errors"),
    "ecc_uncorrected": ("ecc_uncorrected_total", "Uncorrected ECC errors"),
    "sata_errors": ("sata_errors_total", "SATA controller errors"),
    # network
    "net_rx_bytes": ("network_receive_bytes_total", "LAN interface bytes received"),
    "net_tx_bytes": ("network_transmit_bytes_total", "LAN interface bytes transmitted"),
    "net_rx_bps": ("network_receive_bytes_per_second", "LAN receive throughput"),
    "net_tx_bps": ("network_transmit_bytes_per_second", "LAN transmit throughput"),
}


class MetricCache:
    """Thread-safe store of the most recent probe results."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict = {}
        self._net_prev = {"rx": None, "tx": None, "t": None}

    def snapshot(self) -> dict:
        with self._lock:
            body = dict(self._state)
        now = int(time.time())
        d_ts = body.get("disk_ts") or 0
        h_ts = body.get("hw_ts") or 0
        body["disk_age_seconds"] = (now - d_ts) if d_ts else None
        body["hw_age_seconds"] = (now - h_ts) if h_ts else None
        return body

    def update_disk(self, data: dict | None, error: str | None) -> None:
        with self._lock:
            if data is not None:
                self._state.update(data)
                self._state["disk_ts"] = int(time.time())
                self._state.pop("disk_error", None)
            if error is not None:
                self._state["disk_error"] = error

    def update_hw(self, data: dict | None, error: str | None) -> None:
        with self._lock:
            if data is not None:
                self._derive_net_rates(data)
                self._state.update(data)
                self._state["hw_ts"] = int(time.time())
                self._state.pop("hw_error", None)
            if error is not None:
                self._state["hw_error"] = error

    def _derive_net_rates(self, data: dict) -> None:
        """Compute byte/s rates from successive cumulative counters."""
        rx = data.get("net_rx_bytes")
        tx = data.get("net_tx_bytes")
        if rx is None or tx is None:
            return
        now = time.time()
        prev = self._net_prev
        if prev["t"] and now > prev["t"] and prev["rx"] is not None:
            dt = now - prev["t"]
            data["net_rx_bps"] = max(0, int((rx - prev["rx"]) / dt))
            data["net_tx_bps"] = max(0, int((tx - prev["tx"]) / dt))
        prev.update(rx=rx, tx=tx, t=now)


class Refresher(threading.Thread):
    """Background thread that periodically runs one probe into the cache."""

    def __init__(self, name: str, fn, interval: int, cache: MetricCache, kind: str):
        super().__init__(name=name, daemon=True)
        self._fn = fn
        self._interval = interval
        self._cache = cache
        self._kind = kind

    def run(self) -> None:
        while True:
            try:
                data = self._fn()
                if self._kind == "disk":
                    self._cache.update_disk(data, None)
                else:
                    self._cache.update_hw(data, None)
            except Exception as e:  # noqa: BLE001
                log.warning("%s probe failed: %s", self._kind, e)
                if self._kind == "disk":
                    self._cache.update_disk(None, str(e))
                else:
                    self._cache.update_hw(None, str(e))
            time.sleep(self._interval)


def start_refreshers(cfg: Config, cache: MetricCache) -> None:
    if cfg.disk_enabled:
        Refresher("disk-refresher", lambda: probes.probe_disk(cfg),
                  cfg.disk_refresh_seconds, cache, "disk").start()
        log.info("disk probe enabled (mount=%s)", cfg.mount_path)
    else:
        log.info("disk probe disabled (set MOUNT_PATH to a mounted share)")
    if cfg.hw_enabled:
        Refresher("hw-refresher", lambda: probes.probe_hw(cfg),
                  cfg.ssh_refresh_seconds, cache, "hw").start()
        log.info("hardware probe enabled (ssh=%s@%s)", cfg.ssh_user, cfg.ssh_host)
    else:
        log.info("hardware probe disabled (set SSH_HOST and SSH_PASS)")


class TimeCapsuleCollector:
    """prometheus_client custom collector reading from :class:`MetricCache`."""

    def __init__(self, cache: MetricCache, prefix: str = "timecapsule"):
        self._cache = cache
        self._prefix = prefix

    def _name(self, suffix: str) -> str:
        return "%s_%s" % (self._prefix, suffix)

    def collect(self):  # noqa: D401 - prometheus_client interface
        state = self._cache.snapshot()

        for field, (suffix, helptext) in _NUMERIC_METRICS.items():
            if field in state and isinstance(state[field], (int, float)):
                g = GaugeMetricFamily(self._name(suffix), helptext)
                g.add_metric([], float(state[field]))
                yield g

        # disk health as a 1/0 gauge
        if "disk_health" in state:
            g = GaugeMetricFamily(
                self._name("disk_healthy"),
                "1 if SMART reports no reallocated/pending sectors, else 0")
            g.add_metric([], 1.0 if state["disk_health"] == "OK" else 0.0)
            yield g

        # disk identity as a labelled info gauge
        if state.get("disk_model") or state.get("disk_serial"):
            g = GaugeMetricFamily(
                self._name("disk_info"), "Disk identity (constant 1)",
                labels=["model", "serial"])
            g.add_metric([state.get("disk_model", ""),
                          state.get("disk_serial", "")], 1.0)
            yield g

        # system identity
        if state.get("model"):
            g = GaugeMetricFamily(
                self._name("system_info"), "System identity (constant 1)",
                labels=["model"])
            g.add_metric([state.get("model", "")], 1.0)
            yield g

        # probe liveness
        disk_up = GaugeMetricFamily(
            self._name("disk_probe_success"),
            "1 if the last disk probe succeeded, else 0")
        disk_up.add_metric([], 1.0 if "disk_ts" in state and "disk_error"
                           not in state else 0.0)
        yield disk_up

        hw_up = GaugeMetricFamily(
            self._name("hw_probe_success"),
            "1 if the last hardware probe succeeded, else 0")
        hw_up.add_metric([], 1.0 if "hw_ts" in state and "hw_error"
                         not in state else 0.0)
        yield hw_up

        if state.get("disk_age_seconds") is not None:
            g = GaugeMetricFamily(
                self._name("disk_scrape_age_seconds"),
                "Seconds since the last successful disk probe")
            g.add_metric([], float(state["disk_age_seconds"]))
            yield g

        if state.get("hw_age_seconds") is not None:
            g = GaugeMetricFamily(
                self._name("hw_scrape_age_seconds"),
                "Seconds since the last successful hardware probe")
            g.add_metric([], float(state["hw_age_seconds"]))
            yield g
