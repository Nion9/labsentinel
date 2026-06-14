"""Collector interface.

A collector turns *some source of truth* (a synthetic fleet, the local
machine, an SSH target, a Proxmox cluster) into a list of HostStatus
snapshots. The monitor doesn't care which kind it is.
"""
from __future__ import annotations

from typing import List

from ..models import HostStatus


class Collector:
    """Abstract base. Subclasses implement collect()."""

    name = "collector"

    def collect(self) -> List[HostStatus]:
        raise NotImplementedError

    def remediate(self, host_id: str, action: str) -> str:
        """Optional. Perform a remediation action for a host.

        Returns a short human-readable result string. Default: unsupported.
        """
        return f"{self.name}: action '{action}' not supported"
