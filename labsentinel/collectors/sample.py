"""Sample collector.

NOT the point of the project: this exists only so the dashboard and CLI
can be exercised on a machine with no lab attached (e.g. a reviewer trying
it in 30 seconds, or CI). It models a small network lab with a bounded
random walk and occasional injected faults, and supports remediation so the
remediate endpoint has something to act on. Real monitoring uses the
local / ssh / proxmox collectors.
"""
from __future__ import annotations

import random
import time
from typing import Dict, List

from .base import Collector
from ..models import HostStatus, ServiceState

_FLEET = [
    ("ni-pve-01",     "ni-pve-01",     "proxmox", "physical", "Proxmox node",        ["pveproxy", "pve-cluster"]),
    ("ubuntu-build",  "ubuntu-build",  "ubuntu",  "vm",       "CI / build VM",       ["docker", "jenkins"]),
    ("rhel-dut-03",   "rhel-dut-03",   "rhel",    "vm",       "Device-under-test",   ["sshd", "chronyd"]),
    ("trafficgen-04", "trafficgen-04", "ubuntu",  "vm",       "Traffic generator",   ["trex", "sshd"]),
    ("pxe-boot-05",   "pxe-boot-05",   "ubuntu",  "vm",       "PXE / TFTP server",   ["tftpd-hpa", "dnsmasq"]),
    ("license-06",    "license-06",    "rhel",    "physical", "License server",      ["lmgrd", "sshd"]),
]


class SampleCollector(Collector):
    name = "sample"

    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)
        self._cpu: Dict[str, float] = {}
        self._mem: Dict[str, float] = {}
        self._disk: Dict[str, float] = {}
        self._down: Dict[str, bool] = {}
        self._stopped: Dict[str, set] = {}
        self._boot = time.time() - self.rng.randint(3600, 700000)
        for hid, *_ in _FLEET:
            self._cpu[hid] = self.rng.uniform(8, 35)
            self._mem[hid] = self.rng.uniform(30, 60)
            self._disk[hid] = self.rng.uniform(35, 70)
            self._down[hid] = False
            self._stopped[hid] = set()

    def _walk(self, value: float, lo: float = 0, hi: float = 100, step: float = 6) -> float:
        value += self.rng.uniform(-step, step)
        return max(lo, min(hi, value))

    def _maybe_fault(self) -> None:
        # ~6% chance per tick to inject a fault somewhere, so alerts appear.
        if self.rng.random() < 0.06:
            hid, *_rest, services = self.rng.choice(_FLEET)
            roll = self.rng.random()
            if roll < 0.4:
                self._disk[hid] = self.rng.uniform(90, 99)        # disk pressure
            elif roll < 0.7 and services:
                self._stopped[hid].add(self.rng.choice(services)) # service down
            else:
                self._down[hid] = True                            # host unreachable

    def collect(self) -> List[HostStatus]:
        self._maybe_fault()
        out: List[HostStatus] = []
        for hid, name, osid, kind, role, services in _FLEET:
            if self._down[hid]:
                out.append(HostStatus(id=hid, name=name, os=osid, kind=kind,
                                      role=role, reachable=False))
                continue
            self._cpu[hid] = self._walk(self._cpu[hid])
            self._mem[hid] = self._walk(self._mem[hid], step=3)
            self._disk[hid] = self._walk(self._disk[hid], step=0.5)
            svc = [ServiceState(s, s not in self._stopped[hid]) for s in services]
            out.append(HostStatus(
                id=hid, name=name, os=osid, kind=kind, role=role,
                reachable=True,
                cpu_pct=round(self._cpu[hid], 1),
                mem_pct=round(self._mem[hid], 1),
                disk_pct=round(self._disk[hid], 1),
                load1=round(self._cpu[hid] / 25, 2),
                uptime_seconds=int(time.time() - self._boot),
                services=svc,
            ))
        return out

    def remediate(self, host_id: str, action: str) -> str:
        if action == "restart-services":
            self._stopped[host_id] = set()
            return f"restarted services on {host_id}"
        if action == "reconnect":
            self._down[host_id] = False
            return f"{host_id} brought back online"
        if action == "clear-disk":
            self._disk[host_id] = self.rng.uniform(45, 65)
            return f"reclaimed disk space on {host_id}"
        return f"unknown action '{action}'"
