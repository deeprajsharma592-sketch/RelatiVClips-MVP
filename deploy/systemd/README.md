# systemd units — homelab origin

Production origin for `api.relativclips.com` is the homelab box (`relativserver`,
Tailscale `100.65.5.57`). The Cloudflare named tunnel is a root systemd service
(`cloudflared.service`, token-managed, ingress `api.relativclips.com` → `http://127.0.0.1:9000`).
Only the loopback port is exposed; no router ports are opened.

These units replace the old `nohup` + `@reboot cron` supervision in
`scripts/stack.sh`, so the backend restarts on crash and on boot.

## Install / update

```bash
scp deploy/systemd/relativ-backend.service deploy/systemd/relativ-frontend.service \
  relativserver:/tmp/
ssh relativserver '
  sudo install -m 644 /tmp/relativ-backend.service /etc/systemd/system/ &&
  sudo install -m 644 /tmp/relativ-frontend.service /etc/systemd/system/ &&
  sudo systemctl daemon-reload &&
  sudo systemctl enable --now relativ-backend relativ-frontend &&
  sudo systemctl restart relativ-backend relativ-frontend'
```

Remove the legacy autostart so it cannot fight systemd for port 9000:

```bash
ssh relativserver 'crontab -l | grep -vF "scripts/stack.sh start" | crontab -'
```

## Verify

```bash
ssh relativserver 'systemctl status relativ-backend relativ-frontend cloudflared --no-pager'
curl -fsS https://api.relativclips.com/health   # liveness + db_available
curl -fsS https://api.relativclips.com/ready    # readiness (503 while DB boots)
curl -s -o /dev/null -w "%{http_code}\n" https://www.relativclips.com/api/proxy/health
```

Expected: `{"status":"healthy",...,"db_available":true}`, `{"status":"ready"}`, and `200`.

The backend PATH must include `~/node22/bin` (before `/usr/bin`) so the
HyperFrames renderer does not fall back to Node 18. If a clip logs
`hyperframes_cli_unavailable: requires Node.js >= 22`, check:

```bash
ssh relativserver 'systemctl show relativ-backend -p Environment'
```

Logs:

```bash
ssh relativserver 'journalctl -u relativ-backend -f'
```
