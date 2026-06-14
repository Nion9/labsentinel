"""SSH collector: real metrics from remote Linux hosts via paramiko.

It runs one small, POSIX-friendly shell snippet over SSH and parses the
output. One round trip per host keeps it cheap. Works against Ubuntu and
RHEL-family boxes. paramiko is imported lazily (listed in requirements.txt).

The remote snippet emits `key=value` lines so parsing stays trivial and
robust to locale/format differences.
"""
from __future__ import annotations

import time
from typing import List, Optional

from .base import Collector
from ..models import HostStatus, ServiceState

# Emits: cpu, mem, disk, load1, uptime, osid, and svc:<name>=active|inactive
_REMOTE_SNIPPET = r"""
osid=$(. /etc/os-release 2>/dev/null; echo "${ID:-linux}")
# CPU busy % = 100 - idle, sampled over ~0.4s from /proc/stat.
read _ a b c d rest < /proc/stat; idle1=$d; total1=$((a+b+c+d))
sleep 0.4
read _ a b c d rest < /proc/stat; idle2=$d; total2=$((a+b+c+d))
dt=$((total2-total1)); di=$((idle2-idle1))
if [ "$dt" -gt 0 ]; then cpu=$(( (100*(dt-di))/dt )); else cpu=0; fi
mem=$(awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{if(t>0)printf "%d",(t-a)*100/t; else print 0}' /proc/meminfo)
disk=$(df -P / | awk 'NR==2{gsub("%","",$5);print $5}')
load1=$(awk '{print $1}' /proc/loadavg)
uptime=$(awk '{printf "%d",$1}' /proc/uptime)
echo "osid=$osid"; echo "cpu=$cpu"; echo "mem=$mem"; echo "disk=$disk"
echo "load1=$load1"; echo "uptime=$uptime"
for s in %SERVICES%; do
  st=$(systemctl is-active "$s" 2>/dev/null || echo unknown)
  echo "svc:$s=$st"
done
"""


def build_remote_snippet(services: List[str]) -> str:
    svc = " ".join(services) if services else ""
    return _REMOTE_SNIPPET.replace("%SERVICES%", svc)


def parse_remote_output(text: str) -> dict:
    """Parse key=value lines from the remote snippet into a dict."""
    result: dict = {"services": []}
    for line in text.splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.startswith("svc:"):
            result["services"].append(ServiceState(key[4:], val.strip() == "active"))
        else:
            result[key] = val.strip()
    return result


class SSHCollector(Collector):
    name = "ssh"

    def __init__(self, hosts: List[dict]):
        # each host dict: id, name, host, user, port, key_file/password, services, role, kind
        self.hosts = hosts

    def _collect_one(self, h: dict) -> HostStatus:
        import paramiko  # lazy import

        hid = h.get("id") or h["host"]
        name = h.get("name") or h["host"]
        services_cfg = h.get("services", [])
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                hostname=h["host"],
                port=int(h.get("port", 22)),
                username=h.get("user", "root"),
                key_filename=h.get("key_file"),
                password=h.get("password"),
                timeout=float(h.get("timeout", 8)),
                allow_agent=h.get("key_file") is None,
                look_for_keys=h.get("key_file") is None,
            )
            stdin, stdout, stderr = client.exec_command(
                build_remote_snippet(services_cfg), timeout=15
            )
            out = stdout.read().decode("utf-8", "replace")
        except Exception:
            # Unreachable / auth failure -> reported as down, not a crash.
            return HostStatus(
                id=hid, name=name, os=h.get("os", "linux"),
                kind=h.get("kind", "vm"), role=h.get("role", ""),
                reachable=False, last_seen=time.time(),
            )
        finally:
            client.close()

        p = parse_remote_output(out)
        return HostStatus(
            id=hid,
            name=name,
            os=h.get("os") or p.get("osid", "linux"),
            kind=h.get("kind", "vm"),
            role=h.get("role", ""),
            reachable=True,
            cpu_pct=float(p.get("cpu", 0) or 0),
            mem_pct=float(p.get("mem", 0) or 0),
            disk_pct=float(p.get("disk", 0) or 0),
            load1=float(p.get("load1", 0) or 0),
            uptime_seconds=int(float(p.get("uptime", 0) or 0)),
            services=p["services"],
        )

    def collect(self) -> List[HostStatus]:
        return [self._collect_one(h) for h in self.hosts]
