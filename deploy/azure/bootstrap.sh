#!/usr/bin/env bash
# Ubuntu 24.04 first-boot setup. Contains no application credentials.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git jq docker.io docker-compose-v2
systemctl enable --now docker
install -d -m 0755 /opt/relativ /srv/relativ
for directory in outputs temp cache chroma; do
  install -d -m 0750 -o 1001 -g 1001 "/srv/relativ/$directory"
done
install -d -m 0700 /srv/relativ/backups
# Never overwrite a previously supplied cookies file when bootstrap is rerun.
if [ ! -e /srv/relativ/cookies.txt ]; then
  install -m 0644 /dev/null /srv/relativ/cookies.txt
fi

