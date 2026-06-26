"""HTTP server exposing ``/metrics`` (Prometheus), ``/`` (JSON) and ``/healthz``."""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest

from .collector import MetricCache, TimeCapsuleCollector


def build_handler(cache: MetricCache, registry: CollectorRegistry):
    class Handler(BaseHTTPRequestHandler):
        server_version = "airport-tc-exporter"

        def _send(self, code: int, body, ctype: str = "application/json"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802 - http.server interface
            if self.path == "/healthz":
                self._send(200, "ok", "text/plain")
                return
            if self.path.startswith("/metrics"):
                self._send(200, generate_latest(registry), CONTENT_TYPE_LATEST)
                return
            if self.path == "/" or self.path.startswith("/json"):
                body = cache.snapshot()
                body["scrape_timestamp"] = int(time.time())
                self._send(200, json.dumps(body))
                return
            self._send(404, "not found", "text/plain")

        def log_message(self, *args):  # silence default access logging
            pass

    return Handler


def serve(cfg, cache: MetricCache) -> None:
    registry = CollectorRegistry()
    registry.register(TimeCapsuleCollector(cache, prefix=cfg.metrics_prefix))
    handler = build_handler(cache, registry)
    httpd = ThreadingHTTPServer((cfg.listen_host, cfg.listen_port), handler)
    httpd.serve_forever()
