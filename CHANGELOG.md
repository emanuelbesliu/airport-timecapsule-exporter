# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-06-26

### Added
- Helm chart under `charts/airport-timecapsule-exporter/` (deployment, service,
  optional secret/serviceaccount/ServiceMonitor, configurable disk mount).
- PR-validation workflows: Conventional-Commit PR title lint, CodeQL analysis,
  Dependabot (pip/github-actions/docker), pull request template.
- Coverage gate (`--cov-fail-under=80`) and a Helm lint/template job in CI.

### Fixed
- Helm: avoid emitting an empty `annotations:` key and drop `prometheus.io/*`
  scrape annotations when a `ServiceMonitor` is enabled (prevents double-scraping).
- Uptime metric (`timecapsule_uptime_seconds`) was silently dropped on devices
  whose timezone differs from the exporter container: `kern.boottime` is a local
  wall-clock string, so comparing it to the container's UTC clock produced a
  negative value. The remote command now captures the device's own wall clock
  and uptime is computed device-locally, making it timezone-independent.

## [0.1.0] - 2026-06-26

### Added
- Initial release.
- Prometheus `/metrics` endpoint exposing AirPort Time Capsule hardware and disk
  health (fan, temperatures, SMART attributes, CPU/RAM/load, ECC/SATA error
  counters, network throughput, disk usage).
- JSON `/` endpoint for dashboard widgets (e.g. Homepage `customapi`).
- `/healthz` liveness endpoint.
- Hang-guarded disk probe (terminable subprocess) and SSH hardware probe with
  legacy-algorithm support for NetBSD OpenSSH 5.9.
- Background refreshers with independent caches so one failing probe never
  clobbers the other.
- Docker image, Kubernetes manifests (with optional ServiceMonitor),
  docker-compose, Prometheus scrape snippet and a Grafana dashboard.
- Unit and end-to-end tests with captured NetBSD fixtures.
