# airport-timecapsule-exporter

[![CI](https://github.com/emanuelbesliu/airport-timecapsule-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/emanuelbesliu/airport-timecapsule-exporter/actions/workflows/ci.yml)
[![CodeQL](https://github.com/emanuelbesliu/airport-timecapsule-exporter/actions/workflows/codeql.yml/badge.svg)](https://github.com/emanuelbesliu/airport-timecapsule-exporter/actions/workflows/codeql.yml)
[![Release](https://img.shields.io/github/v/release/emanuelbesliu/airport-timecapsule-exporter?sort=semver)](https://github.com/emanuelbesliu/airport-timecapsule-exporter/releases)
[![Artifact Hub](https://img.shields.io/endpoint?url=https://artifacthub.io/badge/repository/airport-timecapsule-exporter)](https://artifacthub.io/packages/search?repo=airport-timecapsule-exporter)
[![GHCR](https://img.shields.io/badge/ghcr.io-airport--timecapsule--exporter-blue?logo=docker&logoColor=white)](https://github.com/emanuelbesliu/airport-timecapsule-exporter/pkgs/container/airport-timecapsule-exporter)
[![License: MIT](https://img.shields.io/github/license/emanuelbesliu/airport-timecapsule-exporter)](LICENSE)

A [Prometheus](https://prometheus.io/) exporter for the **Apple AirPort Time
Capsule**. It exposes disk SMART health, temperatures, fan speed, CPU/RAM/load,
ECC/SATA error counters and network throughput scraped from the device's NetBSD
firmware over SSH — plus a JSON endpoint for dashboard widgets.

> The AirPort Time Capsule runs a stripped-down **NetBSD**. There is no SNMP and
> no metrics endpoint of any kind. This exporter logs in over SSH, runs a single
> batch of native tools (`envstat`, `atactl`, `sysctl`, `vmstat`, `netstat`),
> parses the output, and re-publishes it as Prometheus metrics. As far as I know
> it's the only Time Capsule exporter that exists.

## Features

- **Prometheus `/metrics`** — 35+ gauges under the `timecapsule_` prefix.
- **JSON `/`** — flat key/value snapshot for dashboards (e.g. the
  [Homepage](https://gethomepage.dev) `customapi` widget).
- **`/healthz`** — liveness probe.
- **Two independent, hang-guarded probes.** The disk probe runs `statvfs` in a
  *terminable subprocess*; the hardware probe runs over SSH with a hard timeout.
  Each caches its own last-good values and its own error, so a stalled mount or a
  flaky SSH session can never wedge a scrape or clobber the other probe's data.
- **Legacy SSH support** for the Time Capsule's OpenSSH 5.9 (re-enables `ssh-rsa`
  host keys and `diffie-hellman-group*-sha1` KEX).
- Ships with a **Docker image, Kubernetes manifests** (incl. optional
  `ServiceMonitor`), **docker-compose**, a **Prometheus scrape snippet** and a
  **Grafana dashboard**.

## Prerequisites

> **Does my Time Capsule need to be modified?** It depends which metrics you want.

This exporter talks to the device two ways, and they have different requirements:

| Probe | Metrics | Requirement |
|---|---|---|
| **Hardware probe** (SSH) | fan, temps, SMART, CPU/RAM/load, ECC/SATA, network | **SSH access** to the device and the NetBSD userland tools (`atactl`, `envstat`, `sysctl`, `vmstat`, `netstat`). |
| **Disk probe** (statvfs) | capacity / used / free / used % | A **mounted SMB share** from the Time Capsule (`MOUNT_PATH`). |

**Stock Apple firmware does _not_ expose SSH**, so the hardware probe requires a
device that has SSH enabled. In practice this means running the community
firmware mod **[`jamesyc/TimeCapsuleSMB`](https://github.com/jamesyc/TimeCapsuleSMB)**
(*"Hacking the Apple Time Capsule to run modern Samba"*), which gives you:

- `root` SSH login (the SSH password is the same as the SMB share password), and
- a modern SMB/Samba (SMB3) share you can mount for the disk probe.

(TimeCapsuleSMB's first-time setup can enable SSH on the device for you.)

You do **not** need to flash any newer/official Apple firmware — the exporter
uses the tools already present on the device. If you have not (or cannot) enable
SSH, you can still run **only the disk probe** by setting `MOUNT_PATH` to a
mounted SMB share and leaving `SSH_HOST`/`SSH_PASS` unset; the exporter degrades
gracefully and simply omits the hardware metrics.

> **Compatibility note:** The Time Capsule's NetBSD ships **OpenSSH 5.9**, whose
> key-exchange and host-key algorithms modern OpenSSH refuses by default. The
> exporter re-enables the required legacy `ssh-rsa` / `diffie-hellman-group*-sha1`
> algorithms automatically, so no SSH client config is needed on your side.

## Quick start

### Docker

```bash
docker run -d --name airport-tc-exporter -p 8080:8080 \
  -e SSH_HOST=10.0.92.2 \
  -e SSH_USER=root \
  -e SSH_PASS='your-timecapsule-password' \
  -e LAN_NET=10.0.92 \
  ghcr.io/emanuelbesliu/airport-timecapsule-exporter:latest

curl -s localhost:8080/metrics | grep timecapsule_
```

### From source

```bash
pip install -e .
SSH_HOST=10.0.92.2 SSH_PASS='...' LAN_NET=10.0.92 python -m airport_tc_exporter
```

### Kubernetes

Edit the password Secret in `deploy/kubernetes/exporter.yaml`, then:

```bash
kubectl apply -f deploy/kubernetes/exporter.yaml
```

(For production, source the password from an external secrets manager rather than
committing it.)

### Helm

The chart is published as a Helm repository (and indexed on
[Artifact Hub](https://artifacthub.io/packages/search?repo=airport-timecapsule-exporter)):

```bash
helm repo add airport-timecapsule-exporter \
  https://emanuelbesliu.github.io/airport-timecapsule-exporter
helm repo update
helm install airport-tc \
  airport-timecapsule-exporter/airport-timecapsule-exporter \
  --set timecapsule.sshHost=10.0.92.2 \
  --set timecapsule.lanNet=10.0.92 \
  --set auth.existingSecret=airport-ssh-creds \
  --set auth.existingSecretPasswordKey=password
```

Or install straight from the checked-out chart source:

```bash
helm install airport-tc charts/airport-timecapsule-exporter \
  --set timecapsule.sshHost=10.0.92.2 \
  --set timecapsule.lanNet=10.0.92 \
  --set auth.existingSecret=airport-ssh-creds \
  --set auth.existingSecretPasswordKey=password
```

Enable the disk probe by mounting your SMB PVC, and emit a `ServiceMonitor`
(Prometheus Operator) instead of pod scrape annotations:

```bash
helm install airport-tc charts/airport-timecapsule-exporter \
  --set timecapsule.sshHost=10.0.92.2 \
  --set timecapsule.diskMount.enabled=true \
  --set timecapsule.diskMount.existingClaim=airport-smb \
  --set serviceMonitor.enabled=true \
  --set auth.existingSecret=airport-ssh-creds
```

See `charts/airport-timecapsule-exporter/values.yaml` for the full configuration
surface. If `serviceMonitor.enabled=true`, the `prometheus.io/*` pod scrape
annotations are dropped automatically to avoid double-scraping.

## How it works

```
┌──────────────┐   SSH (single batched command)   ┌──────────────────────────┐
│ AirPort Time │ ───────────────────────────────► │ airport-tc-exporter      │
│ Capsule      │   envstat / atactl / sysctl /     │   GET /metrics  (Prom)   │
│ (NetBSD)     │   vmstat / netstat                │   GET /         (JSON)   │
│              │ ◄─── statvfs over SMB (optional) ─│   GET /healthz           │
└──────────────┘                                   └────────────┬─────────────┘
                                                                │ scrape
                                                                ▼
                                                         Prometheus → Grafana
```

The hardware probe issues **one** SSH round-trip that concatenates every command
with `##SECTION##` markers, then splits and routes each section to a dedicated
pure parser. This keeps SSH overhead to a single connection per scrape interval.

## Configuration

All configuration is via environment variables:

| Variable | Default | Description |
|---|---|---|
| `SSH_HOST` | _(empty)_ | Time Capsule IP/host. Hardware probe is **disabled** if unset. |
| `SSH_USER` | `root` | SSH user (the SMB/disk admin user). |
| `SSH_PASS` | _(empty)_ | SSH password. Hardware probe is **disabled** if unset. |
| `LAN_NET` | _(empty)_ | LAN prefix (e.g. `10.0.92`) used to pick the right `netstat` row. Network metrics need this. |
| `ATA_DEV` | `wd0` | Disk device queried with `atactl`. |
| `SSH_REFRESH_SECONDS` | `120` | Hardware probe interval. |
| `SSH_TIMEOUT` | `25` | Hardware probe SSH timeout (seconds). |
| `MOUNT_PATH` | _(empty)_ | Path to a mounted SMB share. Disk-usage probe is **disabled** unless this is a directory. |
| `REFRESH_SECONDS` | `60` | Disk probe interval. |
| `PROBE_TIMEOUT` | `15` | Disk probe `statvfs` timeout (seconds). |
| `LISTEN_HOST` | `0.0.0.0` | HTTP bind host. |
| `LISTEN_PORT` | `8080` | HTTP bind port. |
| `METRICS_PREFIX` | `timecapsule` | Prefix for all metric names. |

Both probes are optional and independent: run only the hardware probe (SSH), only
the disk probe (mount), or both.

## Metrics

In addition to the gauges below, the exporter emits:

- `timecapsule_disk_healthy` — `1` if SMART reports no reallocated/pending
  sectors, else `0`.
- `timecapsule_disk_info{model,serial}` and `timecapsule_system_info{model}` —
  constant-`1` identity series.
- `timecapsule_disk_probe_success` / `timecapsule_hw_probe_success` — `1`/`0`.
- `timecapsule_disk_scrape_age_seconds` / `timecapsule_hw_scrape_age_seconds`.

| Metric | Type | Description |
|---|---|---|
| `timecapsule_disk_capacity_bytes` | gauge | Total disk capacity in bytes |
| `timecapsule_disk_used_bytes` | gauge | Used disk space in bytes |
| `timecapsule_disk_free_bytes` | gauge | Free disk space in bytes |
| `timecapsule_disk_used_percent` | gauge | Used disk space as a percentage |
| `timecapsule_fan_rpm` | gauge | Chassis fan speed in RPM |
| `timecapsule_fan_duty_percent` | gauge | Fan duty cycle percentage |
| `timecapsule_board_temperature_celsius` | gauge | Mainboard internal temperature |
| `timecapsule_board_temperature_max_celsius` | gauge | Hottest board sensor |
| `timecapsule_disk_temperature_celsius` | gauge | Disk temperature (SMART 194) |
| `timecapsule_airflow_temperature_celsius` | gauge | Airflow temperature (SMART 190) |
| `timecapsule_disk_power_on_hours` | gauge | Disk power-on hours (SMART 9) |
| `timecapsule_disk_power_cycles_total` | gauge | Disk power-cycle count (SMART 12) |
| `timecapsule_disk_start_stop_total` | gauge | Disk start/stop count (SMART 4) |
| `timecapsule_disk_load_cycle_total` | gauge | Disk load/unload count (SMART 193) |
| `timecapsule_disk_reallocated_sectors` | gauge | Reallocated sectors (SMART 5) |
| `timecapsule_disk_pending_sectors` | gauge | Pending sectors (SMART 197) |
| `timecapsule_disk_crc_errors_total` | gauge | UDMA CRC errors (SMART 199) |
| `timecapsule_disk_reported_capacity_gb` | gauge | Disk capacity reported by IDENTIFY |
| `timecapsule_cpu_count` | gauge | Number of CPUs |
| `timecapsule_memory_total_bytes` | gauge | Total physical RAM in bytes |
| `timecapsule_memory_free_bytes` | gauge | Free physical RAM in bytes |
| `timecapsule_uptime_seconds` | gauge | System uptime in seconds |
| `timecapsule_load1` | gauge | 1-minute load average |
| `timecapsule_load5` | gauge | 5-minute load average |
| `timecapsule_load15` | gauge | 15-minute load average |
| `timecapsule_cpu_user_percent` | gauge | CPU time in user mode (percent) |
| `timecapsule_cpu_system_percent` | gauge | CPU time in system mode (percent) |
| `timecapsule_cpu_idle_percent` | gauge | CPU idle time (percent) |
| `timecapsule_ecc_corrected_total` | gauge | Corrected ECC errors |
| `timecapsule_ecc_uncorrected_total` | gauge | Uncorrected ECC errors |
| `timecapsule_sata_errors_total` | gauge | SATA controller errors |
| `timecapsule_network_receive_bytes_total` | gauge | LAN interface bytes received |
| `timecapsule_network_transmit_bytes_total` | gauge | LAN interface bytes transmitted |
| `timecapsule_network_receive_bytes_per_second` | gauge | LAN receive throughput |
| `timecapsule_network_transmit_bytes_per_second` | gauge | LAN transmit throughput |

> **Network rates** are derived across successive scrapes, so
> `*_bytes_per_second` series are `null`/absent until the second hardware probe.

## Example alerts

```yaml
groups:
  - name: airport-timecapsule
    rules:
      - alert: TimeCapsuleDiskUnhealthy
        expr: timecapsule_disk_healthy == 0
        for: 5m
        labels: { severity: critical }
        annotations:
          summary: "Time Capsule SMART reports reallocated/pending sectors"

      - alert: TimeCapsuleDiskHot
        expr: timecapsule_disk_temperature_celsius > 55
        for: 10m
        labels: { severity: warning }

      - alert: TimeCapsuleExporterDown
        expr: timecapsule_hw_probe_success == 0
        for: 10m
        labels: { severity: warning }
        annotations:
          summary: "Hardware probe failing (SSH unreachable?)"
```

## Grafana

Import `grafana/airport-timecapsule-dashboard.json` and pick your Prometheus
datasource.

## Homepage widget

Point a `customapi` widget at the JSON endpoint:

```yaml
- AirPort Time Capsule:
    widget:
      type: customapi
      url: http://airport-timecapsule-exporter:8080/
      mappings:
        - field: disk_used_pct
          label: Used %
        - field: disk_temp_c
          label: Disk °C
        - field: fan_rpm
          label: Fan
```

## Compatibility

Developed against an **AirPort Time Capsule A1470 (Gen 5)** running the
[`jamesyc/TimeCapsuleSMB`](https://github.com/jamesyc/TimeCapsuleSMB) community
firmware mod (NetBSD 6, OpenSSH 5.9). Other Time Capsule generations expose the
same NetBSD tools; **AirPort Extreme units with an attached hard drive** also
work (unofficially). If a field doesn't parse on your unit, please open an issue
with the raw output (see [CONTRIBUTING.md](CONTRIBUTING.md)).

## Development

```bash
pip install -e ".[dev]"
pytest -q
ruff check .
```

## License

[MIT](LICENSE)
