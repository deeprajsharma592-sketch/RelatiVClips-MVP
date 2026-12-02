# RelatiV — install the named Cloudflare Tunnel on the Lenovo LOQ as a Windows service.
#
# Run in an elevated PowerShell on the LOQ:
#   powershell -ExecutionPolicy Bypass -File scripts\cloudflare-tunnel\setup-loq-tunnel.ps1
#
# You need the tunnel token from: Cloudflare Dashboard → Zero Trust →
# Networks → Tunnels → Create a tunnel → Cloudflared → copy the token
# (the long string after "cloudflared service install" in the install command).
#
# Prereq (one-time): the DNS zone relativclips.com must be managed by Cloudflare,
# and the tunnel must have a Public Hostname mapping loq.relativclips.com → http://localhost:9000
# (configured in the same Zero Trust Tunnels wizard).

param(
    [string]$TunnelToken = ""
)

$ErrorActionPreference = "Stop"

# --- 1. Ensure cloudflared is available --------------------------------------
$cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
$localExe = Join-Path $PSScriptRoot "..\..\cloudflared.exe"
if ($cloudflared) {
    $exe = "cloudflared"
    Write-Host "[OK] cloudflared found on PATH" -ForegroundColor Green
} elseif (Test-Path $localExe) {
    $exe = (Resolve-Path $localExe).Path
    Write-Host "[OK] using bundled cloudflared at $exe" -ForegroundColor Green
} else {
    Write-Host "[..] Downloading cloudflared for Windows..."
    $dest = Join-Path (Get-Location) "cloudflared.exe"
    Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $dest
    $exe = (Resolve-Path $dest).Path
    Write-Host "[OK] Downloaded to $exe" -ForegroundColor Green
}

# --- 2. Get the tunnel token --------------------------------------------------
if (-not $TunnelToken) {
    Write-Host ""
    Write-Host "Paste the tunnel token from Zero Trust → Networks → Tunnels → your tunnel → Configure." -ForegroundColor Yellow
    Write-Host "It is the value after 'cloudflared service install' (starts with 'eyJ')." -ForegroundColor Yellow
    $TunnelToken = Read-Host "Tunnel token"
}
if (-not $TunnelToken) { throw "No tunnel token provided. Aborting." }

# --- 3. Stop the old quick-tunnel if running ---------------------------------
$existing = Get-Process cloudflared -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "[..] Stopping existing cloudflared processes (old quick tunnel)..."
    $existing | Stop-Process -Force
}

# --- 4. Install as a Windows service (auto-start, survives reboots) ----------
Write-Host "[..] Installing cloudflared Windows service with your tunnel token..."
& $exe service install $TunnelToken
if ($LASTEXITCODE -ne 0) { throw "cloudflared service install failed (exit $LASTEXITCODE). Try: sc.exe delete cloudflared  (if a stale service exists)" }

Start-Service cloudflared
Start-Sleep -Seconds 3
$status = (Get-Service cloudflared).Status
Write-Host ""
Write-Host "[OK] cloudflared service status: $status" -ForegroundColor Green
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. In Zero Trust → Networks → Tunnels, the tunnel should show HEALTHY."
Write-Host "  2. Verify locally:   curl http://localhost:9000/health"
Write-Host "  3. Verify tunnel:    https://<your-tunnel-hostname>/health"
Write-Host "  4. Lock it down with an Access app + service token (see docs/CLOUDFLARE-ZEROTRUST.md)."
Write-Host "  5. Set BACKEND_BASE_URL + CF_ACCESS_CLIENT_ID/SECRET in Vercel."
