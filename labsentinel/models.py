"""Data models for LabSentinel.

Plain dataclasses, no third-party deps. Every model knows how to turn
itself into JSON-serialisable dicts so the HTTP layer stays dumb.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any

# Severity / state vocabulary used across the app and the dashboard.
STATE_OK = "ok"
STATE_WARN = "warn"
STATE_CRITICAL = "critical"
STATE_DOWN = "down"

STATE_RANK = {STATE_OK: 0, STATE_WARN: 1, STATE_CRITICAL: 2, STATE_DOWN: 3}


@dataclass
class ServiceState:
    """A single managed service/daemon on a host."""
    name: str
    running: bool

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "running": self.running}


@dataclass
class HostStatus:
    """A point-in-time snapshot of one lab host (physical box or VM)."""
    id: str
    name: str
    os: str                       # "ubuntu" | "rhel" | "proxmox" | ...
    kind: str = "vm"              # "physical" | "vm"
    role: str = ""                # human label, e.g. "Traffic generator"
    reachable: bool = True
    cpu_pct: float = 0.0
    mem_pct: float = 0.0
    disk_pct: float = 0.0
    load1: float = 0.0
    uptime_seconds: int = 0
    services: List[ServiceState] = field(default_factory=list)
    last_seen: float = field(default_factory=time.time)
    # Derived by the monitor; not collected directly.
    state: str = STATE_OK
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["services"] = [s.to_dict() for s in self.services]
        return d


@dataclass
class Alert:
    """An open or resolved problem against a host."""
    id: str
    host_id: str
    host_name: str
    severity: str                 # STATE_WARN | STATE_CRITICAL | STATE_DOWN
    message: str
    opened_at: float = field(default_factory=time.time)
    resolved_at: float = 0.0
    active: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
