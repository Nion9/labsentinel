#!/usr/bin/env bash
# healthcheck.sh — dependency-free host health check for Ubuntu / RHEL.
# Prints CPU, memory, disk, load and the status of any services passed as
# arguments. Exits 0 ok, 1 warn, 2 critical — so it drops straight into
# cron, a CI gate, or an SSH one-liner.
#
#   ./healthcheck.sh sshd docker
set -euo pipefail

CPU_WARN=${CPU_WARN:-80};  CPU_CRIT=${CPU_CRIT:-95}
MEM_WARN=${MEM_WARN:-85};  MEM_CRIT=${MEM_CRIT:-95}
DISK_WARN=${DISK_WARN:-85}; DISK_CRIT=${DISK_CRIT:-95}
rc=0
bump(){ [ "$1" -gt "$rc" ] && rc=$1 || true; }

# CPU busy% over ~0.4s from /proc/stat
read -r _ a b c d _ < /proc/stat; t1=$((a+b+c+d)); i1=$d
sleep 0.4
read -r _ a b c d _ < /proc/stat; t2=$((a+b+c+d)); i2=$d
cpu=$(( (100*((t2-t1)-(i2-i1)))/((t2-t1)>0?(t2-t1):1) ))
mem=$(awk '/MemTotal/{t=$2}/MemAvailable/{m=$2}END{printf "%d",(t-m)*100/t}' /proc/meminfo)
disk=$(df -P / | awk 'NR==2{gsub("%","",$5);print $5}')
load=$(awk '{print $1}' /proc/loadavg)

level(){ # value warn crit
  if [ "$1" -ge "$3" ]; then echo CRIT; bump 2
  elif [ "$1" -ge "$2" ]; then echo WARN; bump 1
  else echo OK; fi
}
printf "host   : %s\n" "$(hostname)"
printf "cpu    : %3d%%  [%s]\n"  "$cpu"  "$(level "$cpu"  "$CPU_WARN"  "$CPU_CRIT")"
printf "memory : %3d%%  [%s]\n"  "$mem"  "$(level "$mem"  "$MEM_WARN"  "$MEM_CRIT")"
printf "disk / : %3d%%  [%s]\n"  "$disk" "$(level "$disk" "$DISK_WARN" "$DISK_CRIT")"
printf "load1  : %s\n" "$load"

for svc in "$@"; do
  if systemctl is-active --quiet "$svc"; then
    printf "svc %-10s: active\n" "$svc"
  else
    printf "svc %-10s: DOWN\n" "$svc"; bump 2
  fi
done
exit "$rc"
