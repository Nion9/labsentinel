#!/usr/bin/env bash
# remediate.sh — common, safe remediation actions for Ubuntu / RHEL hosts.
# Detects the package manager so the same command works on both families.
#
#   sudo ./remediate.sh restart <service>
#   sudo ./remediate.sh clear-disk
#   sudo ./remediate.sh report
set -euo pipefail

pm=""
command -v apt-get >/dev/null && pm=apt
command -v dnf     >/dev/null && pm=dnf
command -v yum     >/dev/null && [ -z "$pm" ] && pm=yum

action=${1:-help}

case "$action" in
  restart)
    svc=${2:?"usage: remediate.sh restart <service>"}
    echo "restarting $svc ..."
    systemctl restart "$svc"
    systemctl is-active --quiet "$svc" && echo "$svc is active" || { echo "$svc failed to start"; exit 1; }
    ;;
  clear-disk)
    echo "reclaiming disk space (pkg cache, old journals, /tmp)..."
    case "$pm" in
      apt) apt-get clean ;;
      dnf) dnf clean all -q ;;
      yum) yum clean all -q ;;
    esac
    command -v journalctl >/dev/null && journalctl --vacuum-time=3d || true
    find /tmp -type f -atime +3 -delete 2>/dev/null || true
    echo "disk after cleanup:"; df -h /
    ;;
  report)
    echo "=== $(hostname) $(date -Is) ==="
    df -h / ; echo; free -h ; echo; uptime
    ;;
  *)
    echo "usage: remediate.sh {restart <service>|clear-disk|report}"; exit 2 ;;
esac
