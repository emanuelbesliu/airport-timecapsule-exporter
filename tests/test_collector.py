"""Tests for the metric cache, net-rate derivation and Prometheus collector."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, generate_latest

from airport_tc_exporter.collector import MetricCache, TimeCapsuleCollector


def _render(cache: MetricCache, prefix: str = "timecapsule") -> str:
    reg = CollectorRegistry()
    reg.register(TimeCapsuleCollector(cache, prefix=prefix))
    return generate_latest(reg).decode()


def test_collector_emits_numeric_and_health_metrics():
    cache = MetricCache()
    cache.update_hw({
        "fan_rpm": 1490,
        "disk_temp_c": 41,
        "disk_health": "OK",
        "disk_model": "ST2000LM003",
        "disk_serial": "S321J9AG404857",
        "model": "Apple Time Capsule",
    }, None)
    out = _render(cache)
    assert "timecapsule_fan_rpm 1490.0" in out
    assert "timecapsule_disk_temperature_celsius 41.0" in out
    assert "timecapsule_disk_healthy 1.0" in out
    assert 'timecapsule_disk_info{model="ST2000LM003",serial="S321J9AG404857"} 1.0' in out
    assert 'timecapsule_system_info{model="Apple Time Capsule"} 1.0' in out
    assert "timecapsule_hw_probe_success 1.0" in out


def test_custom_prefix():
    cache = MetricCache()
    cache.update_disk({"disk_used_pct": 50.0}, None)
    out = _render(cache, prefix="tc")
    assert "tc_disk_used_percent 50.0" in out


def test_probe_failure_marks_success_zero():
    cache = MetricCache()
    cache.update_hw(None, "ssh: connect timed out")
    out = _render(cache)
    assert "timecapsule_hw_probe_success 0.0" in out


def test_net_rate_derivation():
    cache = MetricCache()
    # first sample: only counters, no rate yet
    cache._net_prev.update(rx=1000, tx=2000, t=100.0)
    data = {"net_rx_bytes": 2000, "net_tx_bytes": 4000}
    cache._derive_net_rates(data)
    # rates require a positive dt vs the stored previous timestamp
    assert "net_rx_bps" in data
    assert data["net_rx_bps"] >= 0
    assert data["net_tx_bps"] >= 0


def test_snapshot_includes_age():
    cache = MetricCache()
    cache.update_disk({"disk_used_pct": 10.0}, None)
    snap = cache.snapshot()
    assert snap["disk_used_pct"] == 10.0
    assert snap["disk_age_seconds"] is not None
    assert snap["hw_age_seconds"] is None
