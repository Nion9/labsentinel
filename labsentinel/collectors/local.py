"""Local collector: reports the machine LabSentinel runs on (Linux/Win/macOS)."""
from __future__ import annotations

import platform
import socket
import subprocess
import time
from typing import List, Optional

from .base import Collector
from ..models import HostStatus, ServiceState


def _detect_os() -> str:
    system = platform.system()
    if system == "Windows":
        return "windows"
    if system == "Darwin":
        return "macos"
    try:
        with open("/etc/os-release", "r", encoding="utf-8") as fh:
            data = fh.read().lower()
        if "ubuntu" in data or "debian" in data:
            return "ubuntu"
        if any(k in data for k in ("red hat", "rhel", "centos", "rocky", "almalinux", "fedora")):
            return "rhel"
        for line in data.splitlines():
            if line.startswith("id="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "linux"


def _systemctl_active(service: str) -> bool:
    try:
        out = subprocess.run(["systemctl", "is-active", service],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False


class LocalCollector(Collector):
    name = "local"

    def __init__(self, services: Optional[List[str]] = None, host_id: str = "local"):
        self.services = services or []
        self.host_id = host_id
        self._os = _detect_os()
        self._is_linux = platform.system() == "Linux"
        self._name = socket.gethostname()

    def collect(self) -> List[HostStatus]:
        import psutil

        cpu = psutil.cpu_percent(interval=0.3)
        mem = psutil.virtual_memory().percent
        root = "C:\\" if platform.system() == "Windows" else "/"
        disk = psutil.disk_usage(root).percent
        try:
            load1 = psutil.getloadavg()[0]
        except (AttributeError, OSError):
            load1 = 0.0
        uptime = int(time.time() - psutil.boot_time())

        services = []
        if self._is_linux and self.services:
            services = [ServiceState(s, _systemctl_active(s)) for s in self.services]

        return [HostStatus(
            id=self.host_id, name=self._name, os=self._os, kind="physical",
            role="LabSentinel host", reachable=True,
            cpu_pct=round(cpu, 1), mem_pct=round(mem, 1), disk_pct=round(disk, 1),
            load1=round(load1, 2), uptime_seconds=uptime, services=services,
        )]
