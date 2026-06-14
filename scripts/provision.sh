#!/usr/bin/env bash
# provision.sh — prepare a lab host so LabSentinel can monitor it.
# Installs base tooling and (optionally) a least-privilege monitor user with
# a key for the SSH collector. Idempotent and OS-aware (Ubuntu / RHEL).
#
#   sudo ./provision.sh                 # base tooling only
#   sudo ./provision.sh --user monitor  # also create an SSH monitor user
set -euo pipefail

MON_USER=""
[ "${1:-}" = "--user" ] && MON_USER=${2:?"--user needs a name"}

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq coreutils procps util-linux openssh-server
elif command -v dnf >/dev/null; then
  dnf install -y -q coreutils procps-ng util-linux openssh-server
elif command -v yum >/dev/null; then
  yum install -y -q coreutils procps-ng util-linux openssh-server
else
  echo "unsupported package manager" >&2; exit 1
fi
systemctl enable --now sshd 2>/dev/null || systemctl enable --now ssh 2>/dev/null || true

if [ -n "$MON_USER" ]; then
  if ! id "$MON_USER" >/dev/null 2>&1; then
    useradd -m -s /bin/bash "$MON_USER"
    echo "created user $MON_USER"
  fi
  install -d -m 700 -o "$MON_USER" -g "$MON_USER" "/home/$MON_USER/.ssh"
  echo "Add LabSentinel's public key to /home/$MON_USER/.ssh/authorized_keys"
  echo "The collector only runs read-only metric commands; no sudo required."
fi
echo "provisioning complete on $(hostname)"
