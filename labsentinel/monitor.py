"""Monitor engine.

Pulls from one or more collectors, evaluates each host against thresholds,
derives a state, opens/resolves alerts on transitions, and persists history
and the alert log. Thread-safe snapshot access for the HTTP layer.
"""
from __future__ import annotations

import threading
import time
from typing import Dict, List

from .models import (
    Alert, HostStatus, STATE_OK, STATE_WARN, STATE_CRITICAL, STATE_DOWN, STATE_RANK,
)
from .store import Store


class Monitor:
    def __init__(self, collectors, thresholds: dict, store: Store,
                 remediation_auto: bool = False):
        self.collectors = collectors
        self.th = thresholds
        self.store = store
        self.remediation_auto = remediation_auto
        self._lock = threading.Lock()
        self._hosts: Dict[str, HostStatus] = {}
        self._alerts: Dict[str, Alert] = {}   # keyed by alert id
        self._last_poll = 0.0

    # ---- evaluation -------------------------------------------------------
    def _metric_state(self, kind: str, value: float) -> str:
        t = self.th.get(kind, {})
        if value >= t.get("critical", 101):
            return STATE_CRITICAL
        if value >= t.get("warn", 101):
            return STATE_WARN
        return STATE_OK

    def evaluate(self, host: HostStatus) -> HostStatus:
        if not host.reachable:
            host.state = STATE_DOWN
            host.reasons = ["host unreachable"]
            return host

        reasons: List[str] = []
        worst = STATE_OK
        for kind, value in (("cpu", host.cpu_pct), ("mem", host.mem_pct), ("disk", host.disk_pct)):
            s = self._metric_state(kind, value)
            if s != STATE_OK:
                reasons.append(f"{kind} {value:.0f}% ({s})")
            if STATE_RANK[s] > STATE_RANK[worst]:
                worst = s
        for svc in host.services:
            if not svc.running:
                reasons.append(f"service {svc.name} down")
                if STATE_RANK[STATE_CRITICAL] > STATE_RANK[worst]:
                    worst = STATE_CRITICAL
        host.state = worst
        host.reasons = reasons
        return host

    # ---- alert lifecycle --------------------------------------------------
    def _reconcile_alerts(self, hosts: List[HostStatus]) -> None:
        now = time.time()
        seen_problem_hosts = set()
        for h in hosts:
            if h.state in (STATE_WARN, STATE_CRITICAL, STATE_DOWN):
                seen_problem_hosts.add(h.id)
                aid = f"{h.id}:{h.state}"
                if aid not in self._alerts:
                    alert = Alert(
                        id=aid, host_id=h.id, host_name=h.name,
                        severity=h.state,
                        message="; ".join(h.reasons) or h.state,
                        opened_at=now,
                    )
                    self._alerts[aid] = alert
                    self.store.upsert_alert(alert)
        # Resolve alerts whose host is no longer in a problem state at that level.
        for aid, alert in list(self._alerts.items()):
            host = next((h for h in hosts if h.id == alert.host_id), None)
            still = host is not None and f"{host.id}:{host.state}" == aid
            if not still and alert.active:
                alert.active = False
                alert.resolved_at = now
                self.store.upsert_alert(alert)
                del self._alerts[aid]

    # ---- polling ----------------------------------------------------------
    def poll(self) -> List[HostStatus]:
        collected: List[HostStatus] = []
        for c in self.collectors:
            try:
                collected.extend(c.collect())
            except Exception as exc:  # a broken collector shouldn't kill the loop
                collected.append(HostStatus(
                    id=f"collector:{c.name}", name=f"{c.name} collector",
                    os="-", role="collector error", reachable=False,
                    reasons=[str(exc)],
                ))
        for h in collected:
            self.evaluate(h)
            self.store.record_metric(h.id, h.cpu_pct, h.mem_pct, h.disk_pct, h.state)

        self._reconcile_alerts(collected)
        if self.remediation_auto:
            self._auto_remediate(collected)

        with self._lock:
            self._hosts = {h.id: h for h in collected}
            self._last_poll = time.time()
        return collected

    def _auto_remediate(self, hosts: List[HostStatus]) -> None:
        for h in hosts:
            if any(not s.running for s in h.services):
                self.remediate(h.id, "restart-services")

    # ---- remediation dispatch --------------------------------------------
    def remediate(self, host_id: str, action: str) -> str:
        for c in self.collectors:
            result = c.remediate(host_id, action)
            if "not supported" not in result and "unknown action" not in result:
                return result
        return f"no collector handled action '{action}' for {host_id}"

    # ---- snapshot accessors ----------------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            hosts = list(self._hosts.values())
            last = self._last_poll
        counts = {STATE_OK: 0, STATE_WARN: 0, STATE_CRITICAL: 0, STATE_DOWN: 0}
        for h in hosts:
            counts[h.state] = counts.get(h.state, 0) + 1
        total = len(hosts) or 1
        available = sum(1 for h in hosts if h.reachable)
        return {
            "generated_at": last,
            "summary": {
                "hosts": len(hosts),
                "availability_pct": round(available / total * 100, 1),
                "counts": counts,
            },
            "hosts": [h.to_dict() for h in hosts],
        }

    def active_alerts(self) -> List[dict]:
        with self._lock:
            return [a.to_dict() for a in self._alerts.values()]
