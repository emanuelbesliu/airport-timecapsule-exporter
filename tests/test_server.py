"""End-to-end tests for the HTTP endpoints using a real socket."""

from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from prometheus_client import CollectorRegistry

from airport_tc_exporter.collector import MetricCache, TimeCapsuleCollector
from airport_tc_exporter.server import build_handler


@pytest.fixture()
def server():
    cache = MetricCache()
    cache.update_hw({"fan_rpm": 1490, "disk_health": "OK"}, None)
    registry = CollectorRegistry()
    registry.register(TimeCapsuleCollector(cache, prefix="timecapsule"))
    handler = build_handler(cache, registry)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield port
    httpd.shutdown()


def _get(port: int, path: str):
    with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path)) as r:
        return r.status, r.read().decode(), r.headers.get("Content-Type")


def test_healthz(server):
    status, body, _ = _get(server, "/healthz")
    assert status == 200
    assert body == "ok"


def test_metrics_endpoint(server):
    status, body, ctype = _get(server, "/metrics")
    assert status == 200
    assert "text/plain" in ctype
    assert "timecapsule_fan_rpm 1490.0" in body
    assert "timecapsule_hw_probe_success 1.0" in body


def test_json_endpoint(server):
    status, body, ctype = _get(server, "/")
    assert status == 200
    assert ctype == "application/json"
    data = json.loads(body)
    assert data["fan_rpm"] == 1490
    assert data["disk_health"] == "OK"
    assert "scrape_timestamp" in data


def test_unknown_path_404(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(server, "/nope")
    assert exc.value.code == 404
