# LabSentinel

**Linux lab infrastructure monitoring and automation** — agentless telemetry from your real hosts (local, SSH, and Proxmox VE), live state evaluation, an alert log, and one-click remediation, in a single self-hosted service.

![LabSentinel dashboard](docs/dashboard.png)

Built to run on a real homelab: point it at your boxes and VMs, run it as a systemd service, and watch the fleet. The core dashboard, polling engine, persistence, and CLI use **only the Python standard library**, so it starts anywhere Python does; the real collectors add small, well-known libraries (`psutil`, `paramiko`, `requests`).

---

## Why

Lab environments drift: a build VM pins its CPU, a device-under-test fills its disk, a service dies after a reboot, a node drops off the network. LabSentinel watches all of that from one place, keeps a durable history and alert log so you can answer "what happened at 2am", and turns the routine fixes into one action instead of an SSH session.

## What it does

- **Agentless collection** from three real sources, behind one interface:
  - `local` — the host it runs on, via `psutil` (zero config)
  - `ssh` — remote Ubuntu/RHEL boxes; one parseable shell snippet per poll via `paramiko`
  - `proxmox` — Proxmox VE nodes **and** their VMs, auto-discovered via the API
- **State evaluation** against configurable CPU/memory/disk thresholds, plus service-down and unreachable detection.
- **Durable history + alert log** in SQLite — sparklines on the dashboard, availability reports from the CLI, and an audit trail that survives restarts.
- **One-click remediation** — restart a downed service, reclaim disk, reconnect a host (with an optional auto-remediate loop).
- **Live dashboard** — fleet availability, per-host telemetry, an alert feed; polls a JSON API, no build step, no CDN.
- **CLI mode** — `labsentinel check` prints a report and sets its exit code to the worst state, so it drops into cron or CI.
- **Dependency-free bash toolkit** for the things you want on the host itself (health check, remediation, provisioning).

## How this maps to the Nokia NI Lab Support role

This project was built against that job description, point for point:

| Role responsibility | Where it lives in LabSentinel |
|---|---|
| Manage and monitor all installed lab systems and infrastructure | `monitor.py` + the three collectors; the dashboard fleet view |
| Maintain Linux (Ubuntu / RHEL) systems and tools | OS-aware `local`/`ssh` collectors and `scripts/provision.sh` |
| Ensure the highest levels of systems and infrastructure availability | threshold evaluation, alerting, availability % and `uptime_report.py` |
| Architect and maintain virtual infrastructure | Proxmox collector — nodes and QEMU VMs discovered via the API |
| Write and maintain custom scripts to lower human-intervention time | `scripts/` toolkit + the remediation engine and auto-remediate loop |
| Participate in the design of operational support systems | the whole thing: a small, real operational monitoring system |

## Architecture

```
            collectors (pluggable)
   ┌────────────┬────────────┬─────────────┐
   │  local     │   ssh      │   proxmox   │   ← real sources
   │ (psutil)   │ (paramiko) │ (requests)  │
   └─────┬──────┴─────┬──────┴──────┬──────┘
         └────────────┼─────────────┘
                      ▼
                ┌───────────┐     evaluate thresholds,
                │  Monitor  │     open/resolve alerts
                └─────┬─────┘
              ┌───────┴────────┐
              ▼                ▼
       ┌────────────┐   ┌──────────────┐
       │ SQLite     │   │ HTTP server  │  stdlib http.server
       │ history +  │   │  /api/* JSON │  + background poller
       │ alert log  │   │  dashboard   │
       └────────────┘   └──────┬───────┘
                               ▼
                      browser dashboard
```

Every collector implements `collect() -> list[HostStatus]`, so the monitor, persistence, API, and UI are identical whether the data is a synthetic fleet, the local box, an SSH target, or a Proxmox cluster.

## Quick start

```bash
git clone https://github.com/Nion9/labsentinel.git
cd labsentinel

# 1) Try the dashboard with no hardware (sample data):
python3 -m labsentinel run --sample
#    → open http://localhost:8089

# 2) Monitor the machine you're on (real metrics, zero config):
pip install psutil
python3 -m labsentinel run --local --service ssh --service docker

# 3) Monitor a real fleet over SSH + Proxmox:
pip install -r requirements.txt
cp config.example.yaml config.yaml   # edit hosts
python3 -m labsentinel run --config config.yaml
```

Install it as a proper command with `pip install -e .` (gives you the `labsentinel` entrypoint and `labsentinel[all]` extras).

## CLI

```bash
labsentinel run   --local                 # dashboard, local machine
labsentinel run   --config config.yaml     # dashboard, real fleet
labsentinel check --local                  # one-shot report; exit 0/1/2 = ok/warn/crit
labsentinel check --config config.yaml     # cron- and CI-friendly
```

## Automation scripts (`scripts/`)

Dependency-free, OS-aware (Ubuntu / RHEL), usable on their own:

```bash
./scripts/healthcheck.sh sshd docker       # CPU/mem/disk/services; exit code = severity
sudo ./scripts/remediate.sh clear-disk      # pkg cache + journals + /tmp
sudo ./scripts/provision.sh --user monitor  # prep a host for the SSH collector
./scripts/uptime_report.py --hours 24       # availability % per host from history
```

## Configuration

Hosts and thresholds live in a YAML file (see `config.example.yaml`): SSH targets with key auth and a service watch-list, and Proxmox endpoints with an API token. Thresholds, poll interval, the SQLite path, and the auto-remediate switch are all configurable.

## Run as a service

```bash
sudo cp deploy/labsentinel.service /etc/systemd/system/
sudo systemctl enable --now labsentinel
```

Or with Docker: `docker compose up --build` (mount `config.yaml` for real monitoring; the default command uses sample data).

## Testing

```bash
python3 -m unittest discover -s tests -t . -v
```

Covers threshold/state evaluation, the alert open/resolve lifecycle, SSH output parsing, the store round-trip, and the sample collector's bounds and remediation.

## Project layout

```
labsentinel/
  collectors/   base, local (psutil), ssh (paramiko), proxmox (requests), sample
  models.py     HostStatus / ServiceState / Alert
  monitor.py    collection, threshold evaluation, alert lifecycle
  store.py      SQLite history + alert log
  server.py     stdlib HTTP API + static dashboard + background poller
  cli.py        run / check commands
  web/          dashboard (html / css / vanilla js, no build step)
scripts/        healthcheck.sh, remediate.sh, provision.sh, uptime_report.py
deploy/         systemd unit
tests/          unittest suite
```

## Design notes

- **Stdlib core on purpose.** The server, store, monitor, and CLI have zero runtime dependencies, so the tool starts on a fresh box without a package install. Real collectors pull in only the obvious library for each source.
- **Failure-tolerant polling.** A broken collector or unreachable host is reported as a `down` tile, never a crashed loop.
- **No agents.** SSH uses one short read-only snippet; Proxmox uses a scoped API token. Nothing to install on the targets beyond an SSH key.

## Roadmap

- Notification sinks (webhook / email / Slack) on alert transitions
- Per-host history view with selectable time ranges
- Prometheus `/metrics` export
- Network-reachability collector (ICMP / TCP checks) for non-Linux lab gear

## License

MIT — see [LICENSE](LICENSE).
