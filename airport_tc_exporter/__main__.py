"""Console entrypoint: ``python -m airport_tc_exporter``."""

from __future__ import annotations

import logging

from . import __version__
from .collector import MetricCache, start_refreshers
from .config import load_config
from .server import serve


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    log = logging.getLogger("airport_tc_exporter")
    cfg = load_config()
    log.info("airport-timecapsule-exporter %s starting on %s:%d",
             __version__, cfg.listen_host, cfg.listen_port)

    cache = MetricCache()
    start_refreshers(cfg, cache)
    serve(cfg, cache)


if __name__ == "__main__":
    main()
