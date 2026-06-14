"""Proxmox VE collector: real cluster/VM telemetry via the Proxmox API.

Uses API-token auth (the modern, non-interactive method) over the
/api2/json endpoint. Reports each node as a physical host and each QEMU
VM as a vm host. requests is imported lazily (listed in requirements.txt).

Config block (one Proxmox endpoint):
  - type: proxmox
    host: 10.0.0.10           # Proxmox host/IP
    port: 8006
    token_id: "monitor@pve!labsentinel"
    token_secret: "xxxxxxxx-xxxx-..."
    verify_tls: false         # self-signed certs are common in a homelab
"""
from __future__ import annotations

from typing import List

from .base import Collector
from ..models import HostStatus, ServiceState


class ProxmoxCollector(Collector):
    name = "proxmox"

    def __init__(self, endpoint: dict):
        self.ep = endpoint
        host = endpoint["host"]
        port = int(endpoint.get("port", 8006))
        self.base = f"https://{host}:{port}/api2/json"
        self.verify = bool(endpoint.get("verify_tls", False))
        self.headers = {
            "Authorization": f"PVEAPIToken={endpoint['token_id']}={endpoint['token_secret']}"
        }
        self.timeout = float(endpoint.get("timeout", 8))

    def _get(self, path: str) -> list | dict:
        import requests  # lazy import

        resp = requests.get(
            self.base + path, headers=self.headers,
            verify=self.verify, timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json().get("data", [])

    def collect(self) -> List[HostStatus]:
        try:
            nodes = self._get("/nodes")
        except Exception:
            # Whole endpoint unreachable -> one down marker so it's visible.
            return [HostStatus(
                id=f"pve:{self.ep['host']}", name=self.ep["host"],
                os="proxmox", kind="physical", role="Proxmox endpoint",
                reachable=False,
            )]

        hosts: List[HostStatus] = []
        for node in nodes:
            nname = node.get("node", "node")
            up = node.get("status") == "online"
            cpu = float(node.get("cpu", 0)) * 100
            maxmem = float(node.get("maxmem", 0)) or 1
            mem = float(node.get("mem", 0)) / maxmem * 100
            disk = 0.0
            try:
                st = self._get(f"/nodes/{nname}/status")
                root = st.get("rootfs", {}) if isinstance(st, dict) else {}
                if root.get("total"):
                    disk = float(root["used"]) / float(root["total"]) * 100
            except Exception:
                pass
            hosts.append(HostStatus(
                id=f"pve:{nname}", name=nname, os="proxmox",
                kind="physical", role="Proxmox node", reachable=up,
                cpu_pct=round(cpu, 1), mem_pct=round(mem, 1),
                disk_pct=round(disk, 1),
                uptime_seconds=int(node.get("uptime", 0)),
            ))

            # VMs on this node.
            try:
                vms = self._get(f"/nodes/{nname}/qemu")
            except Exception:
                vms = []
            for vm in vms:
                running = vm.get("status") == "running"
                vmaxmem = float(vm.get("maxmem", 0)) or 1
                vmem = float(vm.get("mem", 0)) / vmaxmem * 100
                hosts.append(HostStatus(
                    id=f"pve:{nname}:{vm.get('vmid')}",
                    name=vm.get("name", str(vm.get("vmid"))),
                    os="linux", kind="vm",
                    role=f"VM on {nname}",
                    reachable=running,
                    cpu_pct=round(float(vm.get("cpu", 0)) * 100, 1),
                    mem_pct=round(vmem, 1) if running else 0.0,
                    uptime_seconds=int(vm.get("uptime", 0)),
                    services=[ServiceState("qemu-guest", running)],
                ))
        return hosts
