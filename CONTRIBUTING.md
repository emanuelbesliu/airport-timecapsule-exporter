# Contributing

Thanks for your interest in improving the AirPort Time Capsule exporter!

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Running tests and lint

```bash
pytest -q
ruff check .
```

All parser logic is covered by unit tests against captured NetBSD command output
in `tests/fixtures/`. **If you change a parser, add or update a fixture** so the
behaviour is pinned by a test.

## Adding metrics

1. Add a parser (or extend one) in `airport_tc_exporter/parsers.py`, keeping it a
   pure function: text in, `dict` out.
2. Map the new field(s) to a metric name in `_NUMERIC_METRICS` in
   `airport_tc_exporter/collector.py`.
3. Add a fixture + assertion in `tests/`.

## Capturing fixtures from your own device

If your Time Capsule reports fields this exporter does not yet parse, capture the
raw output and open an issue/PR with it (redact serial numbers if you prefer):

```bash
sshpass -p "$PASS" ssh -oHostKeyAlgorithms=+ssh-rsa \
  -oKexAlgorithms=+diffie-hellman-group14-sha1 root@<ip> \
  '/usr/sbin/envstat; /sbin/atactl wd0 smart status; /sbin/atactl wd0 identify'
```

## Commit style

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Keep commits
atomic and focused.

## Releasing

Bump the version in `pyproject.toml` and `airport_tc_exporter/__init__.py`, update
`CHANGELOG.md`, then tag `vX.Y.Z`.
