#!/usr/bin/env bash
# RelatiV EC2 bootstrap. Paste this into "Advanced details -> User data" when
# launching the instance. It contains NO secrets and does NOT clone the repo.
#
# It installs Docker + Compose, adds 4 GB swap, creates the persistent data
# directories, and leaves the rest to the deploy runbook:
#   docs/AWS-LAUNCH-WEEK.md
#
# Works on Ubuntu 22.04/24.04 and Amazon Linux 2023 (x86_64).
set -euo pipefail

LOG=/var/log/relativ-bootstrap.log
exec > >(tee -a "$LOG") 2>&1
echo "[bootstrap] start $(date -u +%FT%TZ)"

if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y --no-install-recommends ca-certificates curl gnupg git jq unzip

  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

  APP_USER=ubuntu
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y docker git curl jq unzip
  systemctl enable --now docker

  COMPOSE_ARCH="x86_64"
  case "$(uname -m)" in
    aarch64|arm64) COMPOSE_ARCH="aarch64" ;;
  esac
  mkdir -p /usr/local/lib/docker/cli-plugins
  curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${COMPOSE_ARCH}" \
    -o /usr/local/lib/docker/cli-plugins/docker-compose
  chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

  APP_USER=ec2-user
else
  echo "[bootstrap] unsupported OS: no apt-get or dnf" >&2
  exit 1
fi

# Keep containers alive across a Docker daemon restart.
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{
  "live-restore": true,
  "log-driver": "json-file",
  "log-opts": { "max-size": "20m", "max-file": "5" }
}
JSON
systemctl enable --now docker
systemctl restart docker

# 4 GB swap: protects the 8 GB instance from an ffmpeg/Chromium memory spike.
if ! swapon --show | grep -q .; then
  if ! fallocate -l 4G /swapfile 2>/dev/null; then
    dd if=/dev/zero of=/swapfile bs=1M count=4096 status=none
  fi
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
sysctl -w vm.swappiness=10
grep -q '^vm.swappiness' /etc/sysctl.conf || echo 'vm.swappiness=10' >> /etc/sysctl.conf

# Persistent data dirs. The backend image runs as uid/gid 1001 (`relativ`), so
# the three writable dirs must be owned by 1001; the repo checkout stays owned
# by the SSH user.
install -d -m 0775 -o 1001 -g 1001 /srv/relativ/outputs
install -d -m 0775 -o 1001 -g 1001 /srv/relativ/temp
install -d -m 0775 -o 1001 -g 1001 /srv/relativ/cache
install -d -m 0775 -o 1001 -g 1001 /srv/relativ/chroma
install -d -m 0755 -o root -g root /srv/relativ/backups
install -m 0644 -o root -g root /dev/null /srv/relativ/cookies.txt

if id "$APP_USER" >/dev/null 2>&1; then
  usermod -aG docker "$APP_USER"
  install -d -m 0755 -o "$APP_USER" -g "$APP_USER" /opt/relativ
fi

echo "[bootstrap] docker: $(docker --version)"
echo "[bootstrap] compose: $(docker compose version)"
echo "[bootstrap] done $(date -u +%FT%TZ)"
echo "[bootstrap] next: ssh in, clone the repo to /opt/relativ, create .env + .env.server, then run deploy/aws/deploy.sh"
