"""Command-line interface.

  labsentinel run --local                 monitor this machine (zero config)
  labsentinel run --config config.yaml    monitor a real fleet (ssh/proxmox)
  labsentinel run --sample                run with sample data, no hardware
  labsentinel check --local               one-shot report, exit code = worst state

`check` is cron/CI friendly: exit 0 ok, 1 warn, 2 critical/down.
"""
from __future__ import annotations

import argparse
import sys
from typing import List

from .config import load_config
from .models import STATE_OK, STATE_WARN, STATE_CRITICAL, STATE_DOWN
from .monitor import Monitor
from .store import Store


def _build_collectors(args, cfg) -> List:
    collectors: List = []
    if getattr(args, "sample", False):
        from .collectors.sample import SampleCollector
        return [SampleCollector()]
    if getattr(args, "local", False) or not cfg.get("hosts"):
        from .collectors.local import LocalCollector
        collectors.append(LocalCollector(services=args.service or []))
    ssh_hosts = [h for h in cfg.get("hosts", []) if h.get("type", "ssh") == "ssh"]
    if ssh_hosts:
        from .collectors.ssh import SSHCollector
        collectors.append(SSHCollector(ssh_hosts))
    for ep in [h for h in cfg.get("hosts", []) if h.get("type") == "proxmox"]:
        from .collectors.proxmox import ProxmoxCollector
        collectors.append(ProxmoxCollector(ep))
    return collectors


def _make_monitor(args) -> Monitor:
    cfg = load_config(args.config)
    collectors = _build_collectors(args, cfg)
    store = Store(cfg.get("db_path", "labsentinel.db"))
    return Monitor(
        collectors, cfg["thresholds"], store,
        remediation_auto=cfg.get("remediation", {}).get("auto", False),
    )


def cmd_run(args) -> int:
    from .server import serve
    monitor = _make_monitor(args)
    cfg = load_config(args.config)
    serve(monitor, host=args.host, port=args.port,
          interval=args.interval or cfg.get("interval", 5))
    return 0


def cmd_check(args) -> int:
    monitor = _make_monitor(args)
    hosts = monitor.poll()
    rank = {STATE_OK: 0, STATE_WARN: 1, STATE_CRITICAL: 2, STATE_DOWN: 2}
    worst = 0
    label = {STATE_OK: "OK", STATE_WARN: "WARN", STATE_CRITICAL: "CRIT", STATE_DOWN: "DOWN"}
    for h in sorted(hosts, key=lambda x: x.name):
        worst = max(worst, rank.get(h.state, 0))
        detail = ", ".join(h.reasons) if h.reasons else "nominal"
        print(f"[{label[h.state]:>4}] {h.name:<16} cpu={h.cpu_pct:>5.1f}% "
              f"mem={h.mem_pct:>5.1f}% disk={h.disk_pct:>5.1f}%  {detail}")
    monitor.store.close()
    return worst


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="labsentinel", description="Linux lab monitoring + automation")
    sub = p.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="path to YAML config")
    common.add_argument("--local", action="store_true", help="monitor the local machine")
    common.add_argument("--sample", action="store_true", help="use sample data (no hardware)")
    common.add_argument("--service", action="append", help="local service to watch (repeatable)")

    run = sub.add_parser("run", parents=[common], help="run the dashboard server")
    run.add_argument("--host", default="0.0.0.0")
    run.add_argument("--port", type=int, default=8089)
    run.add_argument("--interval", type=int, default=0, help="poll seconds (overrides config)")
    run.set_defaults(func=cmd_run)

    chk = sub.add_parser("check", parents=[common], help="one-shot CLI report")
    chk.set_defaults(func=cmd_check)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
