@echo off
setlocal
title RelatiV Public Tunnel - Cloudflare (LOQ backend)
color 0a

echo =====================================================================
echo   RelatiV Cloudflare Tunnel for Lenovo LOQ RTX (backend :9000)
echo =====================================================================
echo.

where cloudflared >nul 2>&1
if errorlevel 1 (
    if exist "%~dp0cloudflared.exe" (
        set "CLOUDFLARED=%~dp0cloudflared.exe"
    ) else (
        echo [INFO] Downloading cloudflared.exe for Windows...
        curl -L -o "%~dp0cloudflared.exe" https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
        set "CLOUDFLARED=%~dp0cloudflared.exe"
    )
) else (
    set "CLOUDFLARED=cloudflared"
)

rem ----------------------------------------------------------------
rem Preferred: NAMED tunnel managed by Zero Trust (stable hostname,
rem Access lock, survives restarts). Install once with:
rem   powershell -ExecutionPolicy Bypass -File scripts\cloudflare-tunnel\setup-loq-tunnel.ps1
rem That installs cloudflared as a Windows service and you never need
rem to run this .bat again.
rem ----------------------------------------------------------------

sc query cloudflared >nul 2>&1
if not errorlevel 1 (
    echo [OK] Named tunnel already installed as a Windows service.
    echo [OK] Starting it now (it also auto-starts on boot^).
    net start cloudflared 2>nul
    "%CLOUDFLARED%" tunnel run
    goto :end
)

rem ----------------------------------------------------------------
rem Fallback: ephemeral quick tunnel (https://*.trycloudflare.com).
rem Fine for a quick demo, but the URL changes every run and cannot
rem be protected by Zero Trust Access.
rem ----------------------------------------------------------------
echo [WARN] No named tunnel installed - falling back to a QUICK tunnel.
echo [WARN] For the real setup run: scripts\cloudflare-tunnel\setup-loq-tunnel.ps1
echo.
echo [OK] Starting quick tunnel for http://localhost:9000 ...
echo [OK] Set the https://*.trycloudflare.com URL as BACKEND_BASE_URL in Vercel.
echo.
"%CLOUDFLARED%" tunnel --url http://localhost:9000

:end
pause
