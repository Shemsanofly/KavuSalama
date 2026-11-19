#!/usr/bin/env bash
# Prepare a fresh Huawei Cloud ECS (Ubuntu 22.04/24.04) for KavuSalama. Run as root.
# Installs Docker Engine + Compose plugin from Docker's official repository and enables a
# basic firewall. Review before running; see docs/huawei-cloud.md for the full runbook.
set -euo pipefail
apt-get update
apt-get install -y ca-certificates curl gnupg ufw git
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
echo "Docker $(docker --version) installed. Next: clone the repository to /opt/kavusalama."
