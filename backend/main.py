"""
RelatiV Backend - Main Entry Point
Supports dual pipelines: Local Video and YouTube Surgical Funnel
"""
import sys
# Shim for Python 3.12 where setuptools/pkg_resources might be missing
try:
    import pkg_resources
except ImportError:
    import types
    from pathlib import Path
    def _res_filename(pkg, resource):
        pkg_str = str(pkg)
        mod = sys.modules.get(pkg_str)
        if mod and hasattr(mod, "__file__") and mod.__file__:
            return str(Path(mod.__file__).parent / resource)
        try:
            import importlib
            m = importlib.import_module(pkg_str)
            if hasattr(m, "__file__") and m.__file__:
                return str(Path(m.__file__).parent / resource)
        except Exception:
            pass
        return resource

    pr = types.ModuleType("pkg_resources")
    pr.get_distribution = lambda dist: type("Dist", (), {"version": "0.0.0"})()
    pr.resource_filename = _res_filename
    pr.iter_entry_points = lambda *a, **k: []
    pr.Requirement = type("Requirement", (), {"parse": lambda s: s})
    pr.DistributionNotFound = type("DistributionNotFound", (Exception,), {})
    sys.modules["pkg_resources"] = pr

import asyncio
import logging
import re
import uuid
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse

# Ensure project root is on path so `from backend.X import Y` works
sys.path.insert(0, str(Path(__file__).parent.parent))

from .models import ContactMessage, StatusResponse, TaskQueueInfo, TranscriptResponse
from .pipeline.transcript_fetcher import fetch_transcript
from .routers import (
    local_router,
    youtube_router,
    intake_router,
    auth_router,
    dashboard_router,
    email_auth_router,
    billing_router,
    campaigns_router,
    claims_router,
    clips_router,
    verification_router,
    taste_router,
    admin_router,
    socials_router,
    credits_router,
    referrals_router,
    captions_router,
    editor_router,
    feedback_router,
    outreach_router,
    # Loopback residential YouTube downloader bridge
    residential_router,
    # AGENT 3: additive SSE stage events; the polling /status route is untouched.
    events_router,
    edit_router,
    format_router,
)
from .caching import cache_router
from .utils.config import OUTPUTS_DIR, TEMP_DIR, FILE_RETENTION_HOURS
from .utils.rate_limit import DEFAULT_RULES, client_key, rate_limits, rule_for_path
from .utils.task_store import set_event_loop, task_store
from .utils.ops_guard import is_ops_path, ops_request_allowed
from .services.supabase_auth import is_supabase_auth_configured
from .services import dispatch

# Upload directory — sibling to TEMP_DIR, holds raw uploads before pipeline run
UPLOADS_DIR = TEMP_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if dispatch.role() in dispatch.POOLS:
        raise RuntimeError("Run workers with python -m backend.worker, not uvicorn")
    if dispatch.role() == "api":
        from .services.worker_media import _config
        _config("startup", source=True)
    # Lazy imports: heavy modules (DB driver, scheduler). A missing dep should
    # log and degrade gracefully, not kill the app at module load.
    from .database.session import close_db, init_db
    from .pipeline.cleanup import start_cleanup_scheduler, stop_cleanup_scheduler
    from .captioning.registry import validate_fonts

    validate_fonts(strict=True)
    print("[Captions] Static caption font registry validated")

    from .services.email_service import configured_provider
    email_provider, email_from = configured_provider()
    print(f"[Email] provider={email_provider} from={email_from}")
    if email_provider == "console" and os.getenv("APP_ENV", "").strip().lower() == "production":
        print("[Email] WARNING no transactional provider configured; support mail cannot be delivered")

    try:
        await init_db()
        print("[DB] Database tables initialized")
        # Store event loop for sync-to-async DB bridge from worker threads
        set_event_loop(asyncio.get_event_loop())
        from .database.session import async_session
        from .utils.task_queue import reconcile_stale_tasks
        if dispatch.role() == "legacy":
            async with async_session() as startup_session:
                await reconcile_stale_tasks(startup_session, user_id=None)
    except Exception as e:
        print(f"[DB] Database unavailable, running in memory-only mode: {e}")
        # A production process with no DB serves 503s for every authenticated
        # route while /health still looks alive. Fail fast instead so systemd
        # restarts it and an external monitor sees a real outage.
        if (
            os.getenv("APP_ENV", "").strip().lower() == "production"
            and os.getenv("ALLOW_MEMORY_ONLY_DB", "").strip().lower()
            not in {"1", "true", "yes", "on"}
        ):
            raise

    from .utils.task_queue import fcfs_queue
    if dispatch.role() == "legacy":
        fcfs_queue.start()

    async def expire_jobs():
        while True:
            try:
                if await dispatch.expire_one():
                    continue
            except Exception as exc:
                print(f"[Dispatch] Failed to release expired job: {type(exc).__name__}")
            await asyncio.sleep(30)

    expiry_task = asyncio.create_task(expire_jobs()) if dispatch.role() == "api" else None
    start_cleanup_scheduler()

    async def _social_publish_loop():
        from .database.session import async_session
        from .services.social_publishing import publish_next_due
        while True:
            try:
                async with async_session() as session:
                    if await publish_next_due(session):
                        continue
            except asyncio.CancelledError:
                break
            except Exception as exc:
                print(f"[SocialScheduler] Tick error: {type(exc).__name__}")
            await asyncio.sleep(5)

    social_scheduler_task = asyncio.create_task(_social_publish_loop())

    if sys.platform == "win32":
        try:
            import ctypes
            # Prevent Windows from sleeping or suspending network/CPU while backend runs
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 | 0x00000040)
            print("[Power] Windows sleep prevention activated (SetThreadExecutionState)")
        except Exception as e:
            print(f"[Power] Sleep prevention error: {e}")

    yield

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:
            pass

    stop_cleanup_scheduler()
    await fcfs_queue.stop()
    social_scheduler_task.cancel()
    if expiry_task:
        expiry_task.cancel()
        await asyncio.gather(expiry_task, return_exceptions=True)
    set_event_loop(None)
    try:
        await close_db()
    except Exception:
        pass


app = FastAPI(
    title="RelatiV API",
    description="Privacy-first video clipping SaaS for RTX 5050",
    version="2.0.0",
    lifespan=lifespan,
)


_logger = logging.getLogger(__name__)


# Always log unexpected unhandled exceptions and return structured JSON inside
# CORSMiddleware rather than leaking Starlette's plain-text 500 page.
@app.middleware("http")
async def json_unhandled_exceptions(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception:
        _logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Unexpected server error. Please try again shortly."},
        )


# Legacy operator/debug routes are fail-closed. See backend/utils/ops_guard.py.
# A blocked request intentionally returns 404 so the endpoint is not advertised.
@app.middleware("http")
async def protect_legacy_ops_routes(request: Request, call_next):
    if is_ops_path(request.url.path) and not ops_request_allowed(request.headers):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    return await call_next(request)


# Per-IP/per-user sliding windows for upload, processing, and legacy auth.
# This runs inside CORSMiddleware (added below) so 429s keep CORS headers.
rate_limits.configure(DEFAULT_RULES)


@app.middleware("http")
async def rate_limit_requests(request: Request, call_next):
    rule = rule_for_path(request.url.path)
    limiter = rate_limits.get(rule) if rule else None
    if limiter is not None:
        key = f"{rule}:{client_key(request.headers, request.client.host if request.client else None)}"
        if not limiter.allow(key):
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please try again shortly."},
                headers={"Retry-After": str(limiter.retry_after(key))},
            )
    return await call_next(request)


# CORS — tightened from wildcard. Origins come from env (CORS_ORIGINS)
# with safe defaults for dev. In production, set to your real domains.
# Format: comma-separated list, e.g. "https://relativ.app,https://www.relativ.app"
import os
_default_cors = ",".join([
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://studio.localhost:3000",
    "http://dash.localhost:3000",
    "https://relativclips.com",
    "https://www.relativclips.com",
    "https://studio.relativclips.com",
    "https://dash.relativclips.com",
    "https://app.relativclips.com",
    "https://relativ.app",
    "https://www.relativ.app",
])
_cors_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", _default_cors).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    # Don't allow credentials across origins unless explicitly configured.
    # Production browser traffic goes through the same-origin Next.js proxy,
    # so the API does not need to trust arbitrary *.vercel.app previews.
    allow_origin_regex=(
        os.getenv("CORS_ORIGIN_REGEX", "").strip()
        or r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    ),
)

# Include routers
app.include_router(local_router.router)
app.include_router(youtube_router.router)
# Include /api/v1 aliases for frontend compatibility
app.include_router(local_router.router, prefix="/api/v1")
app.include_router(youtube_router.router, prefix="/api/v1")
app.include_router(intake_router.router)
app.include_router(auth_router.router)
app.include_router(dashboard_router.router)
if not is_supabase_auth_configured():
    # Keep legacy email-token auth available only during local migration.
    # Configured Supabase deployments must use Supabase Auth flows.
    app.include_router(email_auth_router.router)
app.include_router(billing_router.router)
app.include_router(campaigns_router.router)
app.include_router(claims_router.router)
app.include_router(clips_router.router)
app.include_router(verification_router.router)
app.include_router(taste_router.router)
app.include_router(admin_router.router)
app.include_router(outreach_router.router)
app.include_router(outreach_router.public_router)
app.include_router(residential_router.router)
app.include_router(socials_router.router)
app.include_router(credits_router.router)
app.include_router(referrals_router.router)
app.include_router(captions_router.router)
app.include_router(editor_router.router)
app.include_router(feedback_router.router)
app.include_router(cache_router)
app.include_router(cache_router, prefix="/api/v1")
# AGENT 3: SSE stage events (GET /api/v1/events/{task_id}) + snapshot fallback.
app.include_router(events_router.router)
# AGENT 3: typed edit pipeline (analyze -> edit.json -> approve once -> render).
app.include_router(edit_router.router)
# T0: reference-format analysis + "Next Step: Copy Video Format" apply.
app.include_router(format_router.router)
app.include_router(format_router.edit_alias_router)


# ─── App identity ───────────────────────────────────────────────────────────
# Single source of truth for the version + lifecycle status so the frontend,
# JSON-LD, /health, and /version endpoints all stay in sync.
APP_NAME = "RelatiV"
APP_VERSION = "2.0.0"
APP_STAGE = "stable"   # beta | rc | stable
APP_BUILT_AT = "2026-06-15"


# Download the residential download server script (for user's Windows laptop)
@app.get("/ytdlp-server.py", include_in_schema=False)
async def download_ytdlp_server():
    """Download the yt-dlp residential server script."""
    from pathlib import Path
    script_path = Path("/app/backend/ytdlp-server-windows.py")
    return FileResponse(script_path, filename="ytdlp-server.py", media_type="text/plain")


# Serve finished clip files for download
@app.get("/clips/{filename}", include_in_schema=False)
async def download_clip(filename: str):
    """Download a finished clip MP4 file."""
    from pathlib import Path
    import os
    # Security: only allow files in the outputs directory
    outputs_dir = Path("/app/outputs")
    # Remove path traversal attempts
    safe_name = os.path.basename(filename)
    file_path = outputs_dir / safe_name
    if not file_path.exists():
        raise HTTPException(404, "Clip not found")
    return FileResponse(file_path, filename=safe_name, media_type="video/mp4")


@app.get("/")
async def root():
    return {
        "status": "online",
        "name": APP_NAME,
        "version": APP_VERSION,
        "stage": APP_STAGE,
        "dashboard": "https://relativclips.com/dashboard",
        "health": "/health",
        "version": "/version",
        "docs": "/docs",
    }


@app.get("/health")
async def health_check():
    from .services.monid_client import monid_enabled
    from .database.session import _DB_AVAILABLE

    return {
        "status": "healthy",
        "name": APP_NAME,
        "version": APP_VERSION,
        "stage": APP_STAGE,
        "monid_configured": monid_enabled(),
        "db_available": bool(_DB_AVAILABLE),
    }


@app.get("/ready")
async def readiness_check():
    """Readiness probe: fails until the DB is reachable and initialized.

    `/health` is a liveness probe and stays 200 while the process is up.
    Load balancers and uptime monitors should use `/ready` to avoid routing
    traffic to an instance that is still booting or in memory-only mode.
    """
    from .database.session import _DB_AVAILABLE

    if not _DB_AVAILABLE:
        raise HTTPException(status_code=503, detail="Database not ready")
    return {"status": "ready"}


@app.get("/version")
async def version_info():
    """Public version + lifecycle marker. Used by the frontend footer/metadata.

    Keep this in sync with APP_VERSION + APP_STAGE above and the JSON-LD
    applicationStatus in frontend-next/src/app/layout.tsx.
    """
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "stage": APP_STAGE,
        "built_at": APP_BUILT_AT,
        "is_beta": APP_STAGE in ("beta", "rc"),
        "support_url": "https://discord.gg/relativ",
    }


@app.get("/llm-status")
async def llm_status():
    """Show LLM chain configuration and circuit breaker state. Useful for ops.

    Returns configured providers, which one would be used next, and breaker state.
    The configured list is restricted to the three approved model transports.
    """
    try:
        from .llm.chain import chain_status
        return chain_status()
    except Exception as e:
        return {"error": str(e), "providers_configured": [], "circuit_breakers": {}}


@app.get("/cost-status")
async def cost_status():
    """LLM cost tracker — daily spend, budget remaining, smart-skip count.

    Use this to monitor the LLM budget in real time. Smart-skip calls are
    free (no LLM), so the daily_spend_usd will be lower than total call count.
    """
    from .llm import cost_control
    return cost_control.cost_status()


@app.get("/anthropic-models")
async def list_anthropic_models():
    """Probe Anthropic API to discover all active model IDs available to this key."""
    import httpx
    from .utils.config import ANTHROPIC_API_KEY
    if not ANTHROPIC_API_KEY:
        return {"error": "ANTHROPIC_API_KEY not configured"}
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            r = await client.get(
                "https://api.anthropic.com/v1/models",
                headers={
                    "x-api-key": ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                },
            )
            if r.status_code == 200:
                data = r.json()
                models = [m.get("id") for m in data.get("data", [])]
                return {"status": "ok", "models": models, "raw": data}
            return {"status": "error", "code": r.status_code, "detail": r.text}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@app.get("/smoke-test-llm")
async def smoke_test_llm():
    """Live smoke test of the Claude / LLM pipeline.
    Sends a test hook-selection prompt to verify the API key, model, and track spend.
    """
    from .llm.chain import call_with_fallback, breaker_status
    from .llm import cost_control
    
    test_prompt = (
        "You are evaluating a YouTube clip moment for virality.\n"
        "Moment text: 'Wait until you see how this engine behaves at 9000 RPM.'\n"
        "Return a JSON array with one object containing keys: 'viral_title', 'caption', 'hashtags', 'confidence'."
    )
    try:
        response_text, provider = await asyncio.to_thread(call_with_fallback, test_prompt)
        status = cost_control.cost_status()
        return {
            "success": bool(response_text),
            "provider_used": provider,
            "response": response_text,
            "cost_status": status,
            "breakers": breaker_status(),
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "breakers": breaker_status(),
        }


@app.get("/proxy-status")
async def proxy_status():
    """Test the YouTube proxy chain + show config. Run 3 fresh YouTube fetches
    through the rotating endpoint to confirm it's not rate-limited.
    """
    import os
    import time
    import urllib.request
    from .utils.config import get_proxy, YT_PROXY

    pool_raw = os.getenv("YT_PROXY_POOL", "").strip()
    out = {
        "yt_proxy_env": YT_PROXY or None,
        "yt_proxy_pool_env": pool_raw or None,
        "pool_size": len([p for p in pool_raw.split(",") if p.strip()]) if pool_raw else 0,
        "current_proxy_choice": get_proxy(),
        "tests": [],
    }
    # Test 3 fresh fetches to YouTube's timedtext endpoint (small, fast, no bot check)
    for i in range(3):
        proxy = get_proxy()
        if not proxy:
            out["tests"].append({"attempt": i + 1, "skipped": "no proxy configured"})
            continue
        try:
            t0 = time.monotonic()
            req = urllib.request.Request(
                "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ&lang=en&fmt=vtt",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
            opener.open(req, timeout=10).read()
            ms = int((time.monotonic() - t0) * 1000)
            out["tests"].append({"attempt": i + 1, "proxy": proxy, "ok": True, "ms": ms})
        except Exception as e:
            out["tests"].append({"attempt": i + 1, "proxy": proxy, "ok": False, "error": str(e)[:120]})
    out["healthy"] = sum(1 for t in out["tests"] if t.get("ok")) >= 1
    return out


@app.get("/cookie-status")
async def cookie_status():
    """Parse the YouTube cookies file and show expiry health.

    Returns count of cookies by domain, and which auth cookies are expiring soon.
    """
    import datetime
    import time
    from pathlib import Path

    from .utils.config import COOKIES_PATH
    p = Path(COOKIES_PATH) if COOKIES_PATH else None
    out = {
        "cookies_path": str(p) if p else None,
        "exists": p.exists() if p else False,
        "size_bytes": p.stat().st_size if p and p.exists() else 0,
        "youtube_cookies": [],
        "expiring_30d": 0,
        "expired": 0,
    }
    if not (p and p.exists()):
        return out
    now = int(time.time())
    soon = now + 30 * 24 * 3600
    domains = {}
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 7:
                continue
            domain, _path, _secure, _expiry_kind, expiry, name, *_ = parts
            try:
                expiry_i = int(expiry)
            except ValueError:
                continue
            d = domain.lstrip(".").lower()
            domains.setdefault(d, []).append((name, expiry_i))
            if expiry_i and expiry_i < now:
                out["expired"] += 1
            elif expiry_i and expiry_i < soon:
                out["expiring_30d"] += 1
    out["domain_counts"] = {d: len(v) for d, v in sorted(domains.items(), key=lambda x: -len(x[1]))[:15]}
    yt = domains.get("youtube.com", []) + domains.get(".youtube.com", [])
    out["youtube_cookies"] = [
        {"name": n, "expires": e, "expires_in_days": round((e - now) / 86400) if e else None}
        for n, e in sorted(yt, key=lambda x: -x[1])[:25]
    ]
    out["earliest_youtube_expiry_days"] = (
        # Filter out session cookies (e=0) so we don't report "1970 expiry"
        # as a giant negative number. BUGFIX 2026-06-16.
        round((min(e for _, e in yt if e) - now) / 86400) if any(e for _, e in yt) else None
    )
    return out


@app.post("/contact")
async def contact(msg: ContactMessage):
    print(f"[Contact] From: {msg.email} | Subject: {msg.subject} | Message: {msg.message[:100]}")
    return {"status": "sent"}


@app.get("/transcript", response_model=TranscriptResponse)
async def get_transcript(url: str):
    if dispatch.role() == "api":
        raise HTTPException(404, "Submit a processing job for transcription")
    task_id = f"api_{uuid.uuid4().hex[:8]}"
    result = fetch_transcript(url, task_id, log=lambda m: None)

    if not result or not result.get("segments"):
        return TranscriptResponse(segments=[], error="No transcript could be fetched")

    return TranscriptResponse(
        segments=result["segments"],
        language=result.get("language", "en"),
        source=result.get("source"),
    )


@app.post("/admin/git-pull")
async def admin_git_pull():
    """Trigger git pull origin main on the host machine to update code."""
    import subprocess
    cmd = ["git", "pull", "origin", "main"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return {
        "ok": res.returncode == 0,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "returncode": res.returncode
    }


@app.get("/debug/test-captions")
async def debug_test_captions(task_id: str = "0ebe5d51-cad2-4ea9-9fe9-97f5874a7204", clip_index: int = 1):
    from .utils.config import TEMP_DIR
    from .pipeline.captions import generate_viral_ass_subtitles
    # find the clip video file
    vid_files = list(TEMP_DIR.glob(f"*{task_id}*vidseg*.mp4"))
    if not vid_files:
        return {"error": "No vidseg found", "all_vids": [f.name for f in TEMP_DIR.glob("*.mp4")][:10]}
    target_vid = str(vid_files[0])
    test_clip = {
        "start": 0.78,
        "end": 65.3,
        "video_source_start": 0.0,
        "video_source_end": 75.3,
        "video_path": target_vid,
    }
    sub_file = TEMP_DIR / "debug_test_captions.ass"
    try:
        res = generate_viral_ass_subtitles(test_clip, sub_file)
        if sub_file.exists():
            with open(sub_file, "r", encoding="utf-8") as f:
                lines = [l.strip() for l in f if l.startswith("Dialogue:")]
            return {"ok": True, "count": len(lines), "sample": lines[:10]}
        return {"ok": False, "res": res}
    except Exception as e:
        import traceback
        return {"error": str(e), "trace": traceback.format_exc()}


@app.get("/debug/check-setup")
async def debug_check_setup():
    import shutil, os
    from .utils.config import COOKIES_PATH, YTDLP_PATH, FFMPEG_PATH
    cookie_names = []
    if COOKIES_PATH.exists():
        try:
            with open(COOKIES_PATH, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    parts = line.strip().split("\t")
                    if len(parts) >= 6 and not line.startswith("#"):
                        cookie_names.append(parts[5])
        except Exception as e:
            cookie_names.append(f"error: {e}")
    bgutil_exists = os.path.exists(r"C:\Users\Deepraj sharma\bgutil-ytdlp-pot-provider")
    return {
        "cookies_path": str(COOKIES_PATH),
        "cookies_exists": COOKIES_PATH.exists(),
        "cookies_size": COOKIES_PATH.stat().st_size if COOKIES_PATH.exists() else 0,
        "cookie_names": cookie_names,
        "bgutil_folder_exists": bgutil_exists,
        "ytdlp_path": str(YTDLP_PATH),
        "ffmpeg_path": str(FFMPEG_PATH),
        "node_installed": bool(shutil.which("node")),
        "deno_installed": bool(shutil.which("deno")),
        "docker_installed": bool(shutil.which("docker")),
    }


@app.get("/debug/ytagent-status")
async def debug_ytagent_status():
    """Report the safe ytagent adapter configuration without exposing secrets."""
    from .utils.ytagent_downloader import status

    return status()


@app.get("/debug/test-framing")
async def debug_test_framing():
    results = {}
    import importlib
    for mod in ["cv2", "mediapipe", "scenedetect", "torch", "yaml", "scipy"]:
        try:
            m = importlib.import_module(mod)
            results[mod] = {"ok": True, "version": getattr(m, "__version__", "unknown")}
        except Exception as e:
            results[mod] = {"ok": False, "error": str(e)}

    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    model_path = repo_root / "framing" / "models" / "face_detection_yunet_2023mar.onnx"
    results["yunet_model"] = {
        "path": str(model_path),
        "exists": model_path.exists(),
        "size": model_path.stat().st_size if model_path.exists() else 0,
    }

    try:
        from framing.config import get_binary_paths
        results["binary_paths"] = get_binary_paths()
    except Exception as e:
        results["binary_paths"] = {"error": str(e)}

    try:
        from framing.run import run_pipeline
        results["framing_import"] = {"ok": True}
    except Exception as e:
        import traceback
        results["framing_import"] = {"ok": False, "error": str(e), "trace": traceback.format_exc()}

    try:
        import cv2
        detector = cv2.FaceDetectorYN.create(str(model_path), "", (320, 320))
        results["yunet_create"] = {"ok": True}
    except Exception as e:
        results["yunet_create"] = {"ok": False, "error": str(e)}

    # Check a sample video if present in TEMP_DIR
    from .utils.config import TEMP_DIR
    sample_vids = list(TEMP_DIR.glob("*vidseg*.mp4")) or list(TEMP_DIR.glob("*.mp4"))
    if sample_vids:
        test_in = sample_vids[0]
        results["test_vid_found"] = str(test_in.name)
        test_out = TEMP_DIR / "debug_framing_test_out.mp4"
        test_workdir = TEMP_DIR / "debug_framing_workdir"
        try:
            from framing.run import run_pipeline
            # run framing on test_in
            plan_res = run_pipeline(
                clip_path=str(test_in),
                output_path=str(test_out),
                workdir=test_workdir,
            )
            results["framing_execution"] = {
                "ok": True,
                "out_exists": test_out.exists(),
                "out_size": test_out.stat().st_size if test_out.exists() else 0,
                "layout_states": list(set(f.get("state") for f in plan_res.get("frames", []))) if isinstance(plan_res, dict) else [],
            }
        except Exception as e:
            import traceback
            results["framing_execution"] = {"ok": False, "error": str(e), "trace": traceback.format_exc()}
    else:
        results["test_vid_found"] = None

    return results


@app.get("/debug/read-captions")
async def debug_read_captions(task_id: str = "0ebe5d51-cad2-4ea9-9fe9-97f5874a7204", index: int = 1, from_start: bool = True):
    from .utils.config import TEMP_DIR
    sub_file = TEMP_DIR / f"{task_id}_{index}_captions.ass"
    if not sub_file.exists():
        ass_files = [f.name for f in TEMP_DIR.glob("*captions.ass")]
        return {"error": "File not found", "found_files": ass_files[:10]}
    with open(sub_file, "r", encoding="utf-8", errors="ignore") as f:
        all_lines = [l.strip() for l in f.readlines()]
        # find where [Events] starts
        ev_idx = 0
        for i, l in enumerate(all_lines):
            if l.startswith("[Events]"):
                ev_idx = i + 2
                break
        events = all_lines[ev_idx:]
        return {
            "total_dialogues": len(events),
            "first_10": events[:10],
            "last_10": events[-10:],
        }
async def debug_formats(url: str):
    import subprocess
    from .utils.config import YTDLP_PATH, get_cookie_args
    cmd = [YTDLP_PATH, "-F", url] + get_cookie_args()
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return {"stdout": res.stdout, "stderr": res.stderr}


@app.get("/debug/ytdlp-version")
async def debug_ytdlp_version():
    import subprocess
    from .utils.config import YTDLP_PATH
    res = subprocess.run([YTDLP_PATH, "--version"], capture_output=True, text=True, timeout=10)
    return {"version": res.stdout.strip(), "stderr": res.stderr}


@app.post("/admin/upgrade-ytdlp")
async def admin_upgrade_ytdlp():
    import subprocess, sys
    # Upgrade active venv
    res1 = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"], capture_output=True, text=True, timeout=180)
    # Also upgrade global if exists
    global_py = r"C:\Users\Deepraj sharma\AppData\Local\Programs\Python\Python312\python.exe"
    import os
    if os.path.exists(global_py):
        subprocess.run([global_py, "-m", "pip", "install", "--upgrade", "yt-dlp"], capture_output=True, text=True, timeout=180)
    from .utils.config import YTDLP_PATH
    res_ver = subprocess.run([YTDLP_PATH, "--version"], capture_output=True, text=True, timeout=10)
    return {
        "ok": res1.returncode == 0,
        "ytdlp_path": YTDLP_PATH,
        "new_version": res_ver.stdout.strip(),
        "stdout": res1.stdout,
        "stderr": res1.stderr,
    }


@app.post("/admin/install-deps")
async def admin_install_deps(packages: Optional[str] = "scenedetect[opencv]"):
    import subprocess, sys
    pkgs = [p.strip() for p in (packages or "").split(",") if p.strip()]
    if not pkgs:
        pkgs = ["scenedetect[opencv]"]
    cmd = [sys.executable, "-m", "pip", "install"] + pkgs
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return {
        "ok": res.returncode == 0,
        "cmd": cmd,
        "stdout": res.stdout,
        "stderr": res.stderr,
    }


@app.get("/debug/test-clip")
async def debug_test_clip(url: str, client: str = "web_embedded", use_cookies: bool = True, use_sections: bool = True):
    import subprocess
    from .utils.config import YTDLP_PATH, FFMPEG_PATH, TEMP_DIR, COOKIES_PATH
    out = str(TEMP_DIR / "debug_clip.%(ext)s")
    cmd = [
        YTDLP_PATH,
        "-f", "137+140/136+140/bv*[height>=720]+ba/best",
        "--js-runtimes", "node",
        "-o", out,
        "--verbose",
        "--force-overwrites",
    ]
    if use_sections:
        cmd.extend(["--download-sections", "*00:00:10-00:00:20"])
    else:
        cmd.extend(["--max-filesize", "15M"])
    if use_cookies and COOKIES_PATH.exists():
        cmd.extend(["--cookies", str(COOKIES_PATH)])
    if client:
        cmd.extend(["--extractor-args", f"youtube:player_client={client}"])
    if FFMPEG_PATH:
        cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])
    cmd.extend(["--", url])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return {"returncode": res.returncode, "stdout": res.stdout, "stderr": res.stderr}


SAFE_CLIP_ID_REGEX = re.compile(r'^[A-Za-z0-9_-]+$')


@app.get("/process/active")
@app.get("/api/v1/process/active")
async def get_active_processing_tasks(request: Request):
    """Return any genuinely active (queued/processing) tasks for the current user.
    Reconciles orphaned DB rows first so crashed/restarted jobs never block the user.
    """
    from sqlalchemy import select
    from .database.models import TaskModel
    from .database.session import async_session, _DB_AVAILABLE
    from .routers.auth_router import get_current_user
    from .utils.task_queue import reconcile_stale_tasks

    if not _DB_AVAILABLE:
        return {"active": False, "tasks": []}

    async with async_session() as session:
        try:
            user = await get_current_user(request, session)
        except HTTPException:
            return {"active": False, "tasks": []}

        if dispatch.role() == "legacy":
            await reconcile_stale_tasks(session, user_id=user.id)
        rows = (await session.execute(
            select(TaskModel)
            .where(
                TaskModel.user_id == user.id,
                TaskModel.status.in_(["queued", "processing"]),
            )
            .order_by(TaskModel.created_at.asc())
        )).scalars().all()

        tasks = []
        for row in rows:
            mem = task_store.get_task_status(row.task_id) or {}
            thumb = mem.get("source_thumbnail_url")
            if not thumb:
                yt_match = _VAULT_YT_ID_RE.search(row.url or "")
                if yt_match:
                    thumb = f"https://img.youtube.com/vi/{yt_match.group(1)}/hqdefault.jpg"
                elif (OUTPUTS_DIR / f"{row.task_id}_source.jpg").is_file():
                    thumb = f"/source-thumbnail/{row.task_id}"
            tasks.append({
                "task_id": row.task_id,
                "status": mem.get("status", row.status),
                "queue_position": mem.get("queue_position", row.position),
                "progress": mem.get("progress", row.progress or 0),
                "source_name": mem.get("source_name") or row.url,
                "source_thumbnail_url": thumb,
                "clips_requested": mem.get("clips_requested") or getattr(row, "clips_requested", None),
                "time_estimate_seconds": mem.get("time_estimate_seconds"),
                "time_estimate_total_seconds": mem.get("time_estimate_total_seconds"),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            })
        return {"active": len(tasks) > 0, "tasks": tasks}


@app.get("/status/{task_id}", response_model=StatusResponse)
@app.get("/api/v1/status/{task_id}", response_model=StatusResponse)
async def get_status(task_id: str, request: Request):
    status = None
    if dispatch.role() == "api":
        from .database.session import async_session

        async with async_session() as session:
            user_id = (await auth_router.get_current_user(request, session)).id
        try:
            status = await task_store.get_persisted_status(task_id, user_id=user_id)
        except Exception:
            raise HTTPException(503, "Task status is temporarily unavailable. Please retry.")
        if not status:
            raise HTTPException(404, "Task not found")
    else:
        status = task_store.get_task_status(task_id)
    if not status:
        try:
            status = await task_store.get_persisted_status(task_id)
        except Exception:
            raise HTTPException(status_code=503, detail="Task status is temporarily unavailable. Please retry.")
    if not status:
        raise HTTPException(status_code=404, detail="Task not found")

    # Sanitize clips: strip raw host filesystem paths from public response
    sanitized = dict(status)
    if "clips" in sanitized and isinstance(sanitized["clips"], list):
        clean_clips = []
        for c in sanitized["clips"]:
            c_dict = dict(c)
            c_dict.pop("file_path", None)
            c_dict.pop("video_path", None)
            c_dict.pop("audio_path", None)
            if c_dict.get("storage_url"):
                c_dict["download_url"] = c_dict["storage_url"]
            elif "clip_id" in c_dict and not c_dict.get("download_url"):
                c_dict["download_url"] = f"/download/{c_dict['clip_id']}"
            if c_dict.get("thumb_storage_url"):
                c_dict["thumbnail_url"] = c_dict["thumb_storage_url"]
            clean_clips.append(c_dict)
        sanitized["clips"] = clean_clips

    return StatusResponse(**sanitized)


@app.get("/logs/{task_id}")
async def get_logs(task_id: str):
    # Lazy import: these are router-internal dicts, avoid loading at startup
    from .routers.local_router import progress_logs as local_logs
    from .routers.youtube_router import progress_logs as youtube_logs

    combined = local_logs.get(task_id, []) + youtube_logs.get(task_id, [])
    return {"logs": combined, "count": len(combined)}


@app.get("/tasks", response_model=TaskQueueInfo)
async def get_task_queue():
    if dispatch.role() == "api":
        from .database.session import async_session
        from .database.repository import TaskRepository

        async with async_session() as session:
            return TaskQueueInfo(**await TaskRepository.get_queue_info(session))
    return TaskQueueInfo(**task_store.get_queue_info())


@app.post("/api/v1/tasks/{task_id}/cancel")
async def cancel_generation_task(
    task_id: str,
    user=Depends(auth_router.get_current_user),
    session=Depends(auth_router.get_session),
):
    """Cancel an in-flight clip generation job and settle credits by completed work."""
    try:
        receipt = await dispatch.cancel_task(session, user.id, task_id)
    except HTTPException as exc:
        if exc.status_code != 404 or dispatch.role() == "api":
            raise
        # Legacy in-memory fallback for local single-process runs without DB persistence
        mem = task_store.get_task(task_id)
        if not mem or (mem.get("user_id") and mem.get("user_id") != user.id):
            raise
        if mem.get("status") == "complete":
            raise HTTPException(409, "This video has already finished processing.")
        task_store.update_task(
            task_id,
            status="cancelled",
            current_step="Cancelled",
            step_name="Cancelled",
            error="Cancelled by user.",
        )
        return {
            "task_id": task_id,
            "status": "cancelled",
            "stage_label": mem.get("step_name") or mem.get("current_step") or "Processing",
            "progress": int(mem.get("progress") or 0),
            "credits_reserved": 0,
            "credits_charged": 0,
            "credits_refunded": 0,
            "credit_balance": user.credit_balance,
            "clips_kept": len(mem.get("clips") or []),
            "message": "Generation cancelled.",
        }
    if task_store.get_task(task_id):
        task_store.update_task(
            task_id,
            status="cancelled",
            current_step="Cancelled",
            step_name="Cancelled",
            error=receipt.get("message") or "Cancelled by user.",
        )
    return receipt


@app.patch("/api/v1/tasks/{task_id}/options")
async def update_generation_task_options(
    task_id: str,
    body: dict,
    user=Depends(auth_router.get_current_user),
    session=Depends(auth_router.get_session),
):
    """Update caption & framing options for an active job before rendering starts."""
    if not isinstance(body, dict):
        raise HTTPException(422, "Invalid options payload")
    return await dispatch.update_task_options(session, user.id, task_id, body)


@app.get("/api/v1/tasks/recent")
async def get_recent_tasks():
    from .routers.youtube_router import progress_logs as youtube_logs
    res = []
    for tid, t in list(task_store._tasks.items())[-10:]:
        res.append({
            "task_id": tid,
            "status": t.get("status"),
            "progress": t.get("progress"),
            "current_step": t.get("current_step"),
            "step_name": t.get("step_name"),
            "error": t.get("error"),
            "created_at": str(t.get("created_at")),
            "logs": youtube_logs.get(tid, [])[-15:],
        })
    return res


def stream_video_file(
    path: Path,
    request: Request,
    download: bool = False,
    media_type: str = "video/mp4"
):
    """
    Stream video file supporting:
    - HTTP Range requests (206 Partial Content) for smooth browser seeking
    - HEAD requests (200 with headers) for player pre-flight checks
    - Inline disposition for in-browser <video> tag playback
    - Attachment disposition when explicitly downloading (?download=1)
    """
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Clip not found")

    file_size = path.stat().st_size
    filename = path.name

    disposition = "attachment" if download else "inline"
    content_disposition = f'{disposition}; filename="{filename}"'

    base_headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": content_disposition,
    }
    origin = request.headers.get("origin")
    if origin in {"https://relativclips.com", "https://www.relativclips.com"}:
        base_headers["Access-Control-Allow-Origin"] = origin
        base_headers["Access-Control-Expose-Headers"] = (
            "Content-Range, Accept-Ranges, Content-Length, Content-Disposition"
        )
        base_headers["Vary"] = "Origin"

    # Handle HEAD preflight from browsers
    if request.method == "HEAD":
        headers = {
            **base_headers,
            "Content-Type": media_type,
            "Content-Length": str(file_size),
        }
        return Response(status_code=200, headers=headers)

    range_header = request.headers.get("Range") or request.headers.get("range")
    if range_header and range_header.startswith("bytes="):
        try:
            range_val = range_header[len("bytes="):].strip()
            parts = range_val.split("-")
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if len(parts) > 1 and parts[1] else file_size - 1

            if start >= file_size or end >= file_size or start > end:
                return Response(
                    status_code=416,
                    headers={
                        "Content-Range": f"bytes */{file_size}",
                        **base_headers
                    }
                )

            chunk_size = (end - start) + 1

            def iter_file_chunk():
                with open(path, "rb") as f:
                    f.seek(start)
                    remaining = chunk_size
                    while remaining > 0:
                        read_len = min(remaining, 64 * 1024)
                        chunk = f.read(read_len)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            headers = {
                **base_headers,
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Content-Length": str(chunk_size),
                "Content-Type": media_type,
            }
            return StreamingResponse(
                iter_file_chunk(),
                status_code=206,
                headers=headers,
                media_type=media_type,
            )
        except Exception:
            pass

    def iter_full_file():
        with open(path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                yield chunk

    headers = {
        **base_headers,
        "Content-Length": str(file_size),
        "Content-Type": media_type,
    }
    return StreamingResponse(
        iter_full_file(),
        status_code=200,
        headers=headers,
        media_type=media_type,
    )


_VAULT_YT_ID_RE = re.compile(
    r"(?:watch\?v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})",
    re.IGNORECASE,
)


@app.get("/api/v1/vault")
async def get_clip_vault(
    limit: int = 50,
    user=Depends(auth_router.get_current_user),
    session=Depends(auth_router.get_session),
):
    """Server-backed Clip Vault returning the authenticated user's persisted tasks & clips."""
    from .database.repository import TaskRepository
    from .services.clip_storage import resolve_clip_urls

    safe_limit = max(1, min(100, int(limit)))
    tasks = await TaskRepository.get_vault_for_user(session, user.id, limit=safe_limit)

    projects = []
    for task in tasks:
        task_clips = sorted(task.clips or [], key=lambda c: (c.start or 0.0, c.id or 0))
        if not task_clips and task.status not in ("processing", "queued"):
            continue

        mem = task_store.get_task(task.task_id) or {}
        yt_match = _VAULT_YT_ID_RE.search(task.url or "")
        yt_id = yt_match.group(1) if yt_match else None

        if mem.get("source_name"):
            title = str(mem["source_name"])
        elif yt_id:
            title = f'Youtube Video : "{yt_id}"'
        elif task.url:
            title = Path(task.url).name or "Uploaded Video"
        else:
            title = "Short Form Video"

        serialized_clips = []
        for clip in task_clips:
            resolved_url, resolved_thumb = resolve_clip_urls(
                clip.storage_key,
                clip.storage_url,
                clip.thumb_storage_url,
            )
            serialized_clips.append({
                "clip_id": clip.clip_id,
                "task_id": clip.task_id,
                "start": clip.start,
                "end": clip.end,
                "duration_s": clip.duration_s,
                "caption": clip.caption or "",
                "viral_title": clip.viral_title or "",
                "description": getattr(clip, "description", None) or "",
                "hashtags": clip.hashtags or "",
                "file_size_mb": clip.file_size_mb or 0,
                "story_score": clip.story_score,
                "storage_url": resolved_url,
                "thumb_storage_url": resolved_thumb,
                "storage_key": clip.storage_key,
                "download_url": resolved_url or f"/download/{clip.clip_id}",
                "thumbnail_url": resolved_thumb or f"/thumbnail/{clip.clip_id}",
                "caption_words": clip.caption_words,
                "caption_style": clip.caption_style,
                "caption_layout": clip.caption_layout,
                "subject_track": clip.subject_track,
                "copyright_check": getattr(clip, "copyright_check", None),
                "created_at": clip.created_at.isoformat() if clip.created_at else None,
            })

        first_cloud_thumb = next(
            (c["thumb_storage_url"] for c in serialized_clips if c.get("thumb_storage_url")),
            None,
        )
        mem_thumb = mem.get("source_thumbnail_url")
        local_source_thumb = (OUTPUTS_DIR / f"{task.task_id}_source.jpg").is_file()
        if isinstance(mem_thumb, str) and mem_thumb.startswith("http"):
            source_thumbnail_url = mem_thumb
        elif yt_id:
            source_thumbnail_url = f"https://img.youtube.com/vi/{yt_id}/hqdefault.jpg"
        elif first_cloud_thumb:
            source_thumbnail_url = first_cloud_thumb
        elif local_source_thumb:
            source_thumbnail_url = f"/source-thumbnail/{task.task_id}"
        else:
            source_thumbnail_url = mem_thumb if isinstance(mem_thumb, str) else None

        if task.status == "complete":
            proj_status = "ready"
        elif task.status == "failed":
            proj_status = "failed"
        else:
            proj_status = "processing"

        created_at_ms = None
        if task.created_at:
            try:
                created_at_ms = int(task.created_at.timestamp() * 1000)
            except Exception:
                created_at_ms = None

        projects.append({
            "id": f"task-{task.task_id}",
            "folder_task_id": getattr(task, "folder_task_id", None),
            "task_id": task.task_id,
            "url": task.url,
            "title": title,
            "status": proj_status,
            "task_status": task.status,
            "progress": mem.get("progress", task.progress or (100 if proj_status == "ready" else 0)),
            "source_thumbnail_url": source_thumbnail_url,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "created_at_ms": created_at_ms,
            "clips": serialized_clips,
        })

    return {"projects": projects, "total": len(projects)}


async def _lookup_cloud_clip(
    clip_id: str,
    *,
    download: bool = False,
    session=None,
) -> tuple[Optional[str], Optional[str]]:
    """Look up durable cloud URLs for a clip in Postgres when local files are absent."""
    from .database import session as db_session
    from .database.repository import ClipRepository
    from .services.clip_storage import resolve_clip_urls

    if not db_session._DB_AVAILABLE:
        return (None, None)
    try:
        async with (nullcontext(session) if session is not None else db_session.async_session()) as session:
            clip = await ClipRepository.get_by_clip_id(session, clip_id)
            if clip is None:
                return (None, None)
            return resolve_clip_urls(
                clip.storage_key,
                clip.storage_url,
                clip.thumb_storage_url,
                download_filename=f"{clip_id}.mp4" if download else None,
            )
    except Exception as exc:
        print(f"[ClipStorage] Cloud clip lookup failed for {clip_id}: {exc}")
        return (None, None)


async def _require_media_owner(request: Request, *, clip_id=None, task_id=None, user_id=None, session=None):
    if dispatch.role() != "api":
        return
    from sqlalchemy import select
    from .database.session import async_session
    from .database.models import ClipModel, TaskModel

    async with (nullcontext(session) if session is not None else async_session()) as session:
        if user_id is None:
            user_id = (await auth_router.get_current_user(request, session)).id
        query = select(TaskModel.task_id).where(TaskModel.user_id == user_id)
        if clip_id is not None:
            query = query.join(ClipModel).where(ClipModel.clip_id == clip_id)
        else:
            query = query.where(TaskModel.task_id == task_id)
        if not await session.scalar(query):
            raise HTTPException(404, "Media not found")


@app.api_route("/download/{clip_id}", methods=["GET", "HEAD"])
@app.api_route("/api/v1/download/{clip_id}", methods=["GET", "HEAD"])
async def download_clip(
    clip_id: str,
    request: Request,
    download: bool = False,
    t: Optional[str] = None,
    session=Depends(auth_router.get_session),
):
    if not SAFE_CLIP_ID_REGEX.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip identifier")
    # Signed-ticket access (direct-from-origin streaming) is self-contained.
    # Without a ticket, the caller must be an authenticated user; clips are no
    # longer downloadable by anyone who guesses a filename.
    if t is not None:
        from .services.download_tokens import verify_download_token

        if not verify_download_token(t, clip_id=clip_id):
            raise HTTPException(status_code=403, detail="This media link has expired. Refresh the page.")
    else:
        viewer = await auth_router.get_current_user(request, session)
        await _require_media_owner(request, clip_id=clip_id, user_id=viewer.id, session=session)

    for ext in (".mp4", ".mov", ".m4v"):
        candidate = OUTPUTS_DIR / f"{clip_id}{ext}"
        if candidate.is_file():
            return stream_video_file(candidate, request, download=download)

    storage_url, _ = await _lookup_cloud_clip(clip_id, download=download, session=session)
    if storage_url:
        return RedirectResponse(url=storage_url, status_code=307)
    raise HTTPException(status_code=404, detail="Clip not found")


@app.get("/api/v1/download-ticket/{clip_id}")
async def download_ticket(
    clip_id: str,
    request: Request,
    download: bool = False,
    _user=Depends(auth_router.get_current_user),
    session=Depends(auth_router.get_session),
):
    """Issue a short-lived signed URL so media streams direct from origin.

    Browsers fetch this tiny JSON ticket through the Vercel proxy (bytes: ~0)
    and then load the actual MP4 straight from the backend server. This keeps
    Vercel Fast Origin Transfer (and Hobby-plan limits) out of the video path.
    """
    if not SAFE_CLIP_ID_REGEX.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip identifier")
    from .services.download_tokens import DOWNLOAD_TOKEN_TTL_SECONDS, backend_public_base, create_download_token
    await _require_media_owner(request, clip_id=clip_id, user_id=_user.id, session=session)

    found = any(
        (OUTPUTS_DIR / f"{clip_id}{ext}").is_file() for ext in (".mp4", ".mov", ".m4v")
    )
    if not found:
        storage_url, _ = await _lookup_cloud_clip(clip_id, download=download, session=session)
        if storage_url:
            return {
                "url": storage_url,
                "expires_in": DOWNLOAD_TOKEN_TTL_SECONDS,
                "direct": True,
                "storage": "cloud",
            }
        raise HTTPException(status_code=404, detail="Clip not found")

    token = create_download_token(clip_id=clip_id, user_id=_user.id)
    base = backend_public_base(request)
    if not base:
        # Fall back to the same-origin proxy path rather than failing.
        url = f"/api/proxy/download/{clip_id}" + ("?download=1" if download else "")
    else:
        url = f"{base}/download/{clip_id}?t={token}" + ("&download=1" if download else "")
    return {"url": url, "expires_in": DOWNLOAD_TOKEN_TTL_SECONDS, "direct": bool(base)}


async def get_source_thumbnail(task_id: str):
    """Serve a still frame captured from an uploaded source video."""
    if not SAFE_CLIP_ID_REGEX.match(task_id):
        raise HTTPException(status_code=400, detail="Invalid task identifier")
    thumb_path = OUTPUTS_DIR / f"{task_id}_source.jpg"
    if not thumb_path.is_file():
        raise HTTPException(status_code=404, detail="Source thumbnail not found")
    return FileResponse(path=thumb_path, media_type="image/jpeg")


@app.api_route("/source-thumbnail/{task_id}", methods=["GET", "HEAD"])
@app.api_route("/api/v1/source-thumbnail/{task_id}", methods=["GET", "HEAD"])
async def source_thumbnail_route(task_id: str, request: Request):
    await _require_media_owner(request, task_id=task_id)
    return await get_source_thumbnail(task_id)


@app.api_route("/thumbnail/{clip_id}", methods=["GET", "HEAD"])
@app.api_route("/api/v1/thumbnail/{clip_id}", methods=["GET", "HEAD"])
async def get_clip_thumbnail(clip_id: str, request: Request):
    """Return an extracted thumbnail screenshot for a clip."""
    await _require_media_owner(request, clip_id=clip_id)
    if not SAFE_CLIP_ID_REGEX.match(clip_id):
        raise HTTPException(status_code=400, detail="Invalid clip identifier")

    thumb_path = OUTPUTS_DIR / f"{clip_id}_thumb.jpg"
    if thumb_path.is_file():
        if request.method == "HEAD":
            return Response(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(thumb_path.stat().st_size)})
        return FileResponse(path=thumb_path, media_type="image/jpeg")

    # If thumbnail not yet extracted, extract on demand from the video file
    candidate_mp4 = OUTPUTS_DIR / f"{clip_id}.mp4"
    if candidate_mp4.is_file():
        try:
            import cv2
            cap = cv2.VideoCapture(str(candidate_mp4))
            cap.set(cv2.CAP_PROP_POS_MSEC, 1500)
            ret, frame = cap.read()
            if not ret:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = cap.read()
            cap.release()
            if ret and frame is not None:
                cv2.imwrite(str(thumb_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                if request.method == "HEAD":
                    return Response(status_code=200, headers={"Content-Type": "image/jpeg", "Content-Length": str(thumb_path.stat().st_size)})
                return FileResponse(path=thumb_path, media_type="image/jpeg")
        except Exception:
            pass

    _, thumb_storage_url = await _lookup_cloud_clip(clip_id, download=False)
    if thumb_storage_url:
        return RedirectResponse(url=thumb_storage_url, status_code=307)
    raise HTTPException(status_code=404, detail="Thumbnail not found")


@app.get("/clips")
async def list_clips(task_prefix: Optional[str] = None, limit: int = 50):
    """
    List available clips, optionally filtered by task_id prefix.

    NEW 2026-06-15: lets users re-discover their clips instead of
    relying on the in-memory task response (which vanishes on restart).

    Examples:
      GET /clips                          → latest 50 clips
      GET /clips?task_prefix=9837a8ae     → clips for that YouTube task
      GET /clips?limit=200                → 200 most recent

    Returns:
        {clips: [{name, size_mb, age_hours, url}, ...], total_count, total_mb}
    """
    from datetime import datetime as _dt
    clips = []
    files = sorted(OUTPUTS_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    for fp in files:
        if task_prefix and not fp.stem.startswith(task_prefix):
            continue
        age_s = (_dt.now() - _dt.fromtimestamp(fp.stat().st_mtime)).total_seconds()
        clips.append({
            "name": fp.name,
            "size_mb": round(fp.stat().st_size / (1024 * 1024), 2),
            "age_hours": round(age_s / 3600, 1),
            "url": f"/download/{fp.stem}",
        })
        if len(clips) >= limit:
            break
    return {
        "clips": clips,
        "total_count": len(clips),
        "total_mb": round(sum(c["size_mb"] for c in clips), 2),
        "retention_hours": FILE_RETENTION_HOURS,
    }


@app.get("/vram")
async def get_vram_status():
    # Lazy import: VRAM probe requires CUDA libs; not needed at startup
    from .utils.vram_manager import get_vram_usage
    return get_vram_usage()


@app.get("/admin/cache")
async def get_cache_stats():
    """
    NEW 2026-06-15: cache stats for monitoring.

    Returns:
        {results: {count, total_mb}, segments: {count, total_mb},
         total_count, total_mb, oldest_age_hours, retention_hours}
    """
    from .pipeline.cache import get_cache_stats
    stats = get_cache_stats()
    stats["retention_hours"] = FILE_RETENTION_HOURS
    return stats


@app.post("/admin/cache/clear")
async def clear_cache(target: Optional[str] = None):
    """
    NEW 2026-06-15: manually clear cache.

    Args (query param): target = "results" | "segments" | None (both)

    Returns: {deleted_count, deleted_mb}
    """
    from .pipeline.cache import cleanup_cache_files
    if target == "results":
        from .pipeline.cache import CACHE_DIR as _CACHE_DIR
        n = 0; b = 0
        for fp in (_CACHE_DIR / "youtube_results").glob("*"):
            try:
                b += fp.stat().st_size; fp.unlink(); n += 1
            except Exception:
                pass
        return {"deleted_count": n, "deleted_mb": round(b / 1024 / 1024, 2)}
    elif target == "segments":
        from .pipeline.cache import CACHE_DIR as _CACHE_DIR
        n = 0; b = 0
        for fp in (_CACHE_DIR / "segments").glob("*"):
            try:
                b += fp.stat().st_size; fp.unlink(); n += 1
            except Exception:
                pass
        return {"deleted_count": n, "deleted_mb": round(b / 1024 / 1024, 2)}
    else:
        result = cleanup_cache_files(0)  # 0 hours = delete everything
        return {"deleted_count": result["deleted_count"], "deleted_mb": result["deleted_mb"]}


# ─────────────────────────────────────────────────────────────────────────────
# File upload (powers /process/local — frontend drops a file, gets a path)
# ─────────────────────────────────────────────────────────────────────────────

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".flv", ".wmv"}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2GB hard cap


@app.post("/upload/clip-asset")
async def upload_clip_asset(file: UploadFile = File(...), user=Depends(auth_router.get_current_user)):
    from .pipeline.library_media import stage_asset
    return {"asset_id": await stage_asset(file, user.id)}


@app.post("/upload")
async def upload_video(
    file: UploadFile = File(...),
    _user=Depends(auth_router.get_current_user),
):
    """Accept an authenticated multipart video upload and return its saved path.

    The frontend then POSTs ``{file_path}`` to ``/process/local``. The filename
    is generated server-side and prefixed with the owner so one user cannot
    overwrite another user's uploads or escape the uploads directory.
    """
    filename = file.filename or "video.mp4"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format: {ext}. Allowed: {sorted(ALLOWED_VIDEO_EXTS)}",
        )

    owner = re.sub(r"[^A-Za-z0-9]", "", str(getattr(_user, "id", "")))[:12] or "user"
    save_id = f"{owner}_{uuid.uuid4().hex[:12]}"
    uploads_root = UPLOADS_DIR.resolve()
    save_path = (uploads_root / f"{save_id}{ext}").resolve()
    if not save_path.is_relative_to(uploads_root):
        raise HTTPException(status_code=400, detail="Invalid upload path")

    bytes_written = 0
    try:
        with open(save_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):  # 1MB chunks
                bytes_written += len(chunk)
                if bytes_written > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
                    )
                out.write(chunk)
    except HTTPException:
        save_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        save_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Upload failed") from exc
    finally:
        await file.close()

    return {
        "file_path": str(save_path),
        "task_id": save_id,
        "size_mb": round(save_path.stat().st_size / (1024 * 1024), 2),
    }


@app.get("/api/v1/debug-db")
async def debug_db():
    """Diagnostic endpoint that never returns credentials or connection details.

    The previous implementation exposed the database host, username, password
    length, and password prefix/suffix. That is not safe on a public host.
    """
    from .database.session import _DB_AVAILABLE

    return {"db_available": bool(_DB_AVAILABLE)}



if __name__ == "__main__":

    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9000)
