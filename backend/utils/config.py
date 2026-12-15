import os
from pathlib import Path
from typing import List, Optional, Dict

try:  # pragma: no cover - dotenv is a product dependency, optional for the edit engine
    from dotenv import load_dotenv
except ImportError:  # the edit-engine venv does not install python-dotenv
    def load_dotenv(*_args, **_kwargs):
        return False

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.server")
load_dotenv()
_work_dir = Path(os.environ.get("RELATIV_JOB_DIR", BASE_DIR))
OUTPUTS_DIR = _work_dir / "outputs"
TEMP_DIR = _work_dir / "temp"
# NEW 2026-06-15: cache directory for URL-keyed result + segment caches.
# Sibling to outputs/temp, persisted across restarts, 7d TTL.
CACHE_DIR = BASE_DIR / "cache"

# === Residential Downloader ===
# Empty by default so local runs execute yt-dlp directly on the host machine.
RESIDENTIAL_DOWNLOAD_URL = os.getenv("RESIDENTIAL_DOWNLOAD_URL", "")
RESIDENTIAL_DOWNLOAD_TIMEOUT = int(os.getenv("RESIDENTIAL_DOWNLOAD_TIMEOUT", "30"))
RESIDENTIAL_DOWNLOAD_TOKEN = os.getenv("RESIDENTIAL_DOWNLOAD_TOKEN", "").strip()

# === Monid free fallbacks (transcript + metadata) ===
# Key lives only in the server's .env — never in the repo. Flags default off.
MONID_ENABLED = os.getenv("MONID_ENABLED", "0").strip()
MONID_API_KEY = os.getenv("MONID_API_KEY", "").strip()
MONID_API_BASE_URL = os.getenv("MONID_API_BASE_URL", "https://api.monid.ai").strip()
MONID_TIMEOUT_SECONDS = float(os.getenv("MONID_TIMEOUT_SECONDS", "30") or 30)
MONID_TRANSCRIPT_FALLBACK = os.getenv("MONID_TRANSCRIPT_FALLBACK", "1").strip()
MONID_METADATA_FALLBACK = os.getenv("MONID_METADATA_FALLBACK", "1").strip()
MONID_MAX_CALLS_PER_TASK = int(os.getenv("MONID_MAX_CALLS_PER_TASK", "2") or 2)

OUTPUTS_DIR.mkdir(exist_ok=True)
TEMP_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

MAX_VRAM_GB = 8
VRAM_BUFFER_GB = 5
VRAM_MODEL_LIMIT_GB = MAX_VRAM_GB - VRAM_BUFFER_GB

MAX_CONCURRENT_TASKS = 1

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# Fixed by product policy. Model selection is intentionally not env-driven.
CLAUDE_MODEL = "claude-haiku-5-5"

# Strict OpenRouter fallback transport. Model IDs are fixed in
# backend.llm.openrouter_client and cannot be overridden by environment.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# --- DeepSeek API (cheaper alternative to Claude, ~30x cheaper) ---
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
# deepseek-chat/deepseek-reasoner were retired 2026-07-24; V4.1 Flash is current.
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4.1-flash-1017")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")

# --- Jarvislabs Token Factory (OpenAI-compatible; DeepSeek V4.1 Flash) ---
# Third link in the selection chain: same strict-JSON contract as OpenRouter,
# native JSON + 1M context, and it stays alive when Anthropic/OpenRouter keys
# are absent. Values live in the environment; never hard-code the key.
JARVISLABS_BASE_URL = os.getenv("JARVISLABS_BASE_URL", "https://models.jarvislabs.net/v1").strip()
JARVISLABS_API_KEY = os.getenv("JARVISLABS_API_KEY", "").strip()
JARVISLABS_MODEL = os.getenv("JARVISLABS_MODEL", "deepseek-v4.1-flash-1017").strip()

# Calibration routing is fixed in backend.llm.chain. These legacy values remain
# readable only so older modules can import them; they do not choose a model.
LLM_PROVIDER = "strict"
LLM_PROVIDER_PRIORITY = [
    "anthropic_direct_haiku_5_5",
    "openrouter_haiku_5_5",
    "jarvislabs_deepseek_v4_1_flash_1017",
    "openrouter_deepseek_v4_1_flash_1017",
]

# --- Circuit breaker for LLM calls ---
# After this many consecutive failures, an LLM provider is marked "open" and
# skipped for CIRCUIT_BREAKER_RESET_S seconds.
LLM_CIRCUIT_BREAKER_THRESHOLD = int(os.getenv("LLM_CIRCUIT_BREAKER_THRESHOLD", "3"))
LLM_CIRCUIT_BREAKER_RESET_S = int(os.getenv("LLM_CIRCUIT_BREAKER_RESET_S", "60"))

# --- RunPod Serverless (cloud Whisper) ---
# Provide EITHER the full endpoint URL OR the bare endpoint ID. The provider
# auto-extracts the ID from the URL if you give that. (URL is the format you
# get from the RunPod console's "Test" tab; ID is the `abc123def` in the path.)
RUNPOD_API_KEY = os.getenv("RUNPOD_API_KEY", "")
_RUNPOD_URL = os.getenv("RUNPOD_ENDPOINT_URL", "")
_RUNPOD_ID_RAW = os.getenv("RUNPOD_WHISPER_ENDPOINT_ID", "")
if _RUNPOD_ID_RAW:
    RUNPOD_WHISPER_ENDPOINT_ID = _RUNPOD_ID_RAW.strip()
elif _RUNPOD_URL:
    # Parse https://api.runpod.ai/v2/<ID>/run  → <ID>
    _parts = _RUNPOD_URL.rstrip("/").split("/")
    RUNPOD_WHISPER_ENDPOINT_ID = _parts[-2] if len(_parts) >= 2 and _parts[-1] == "run" else ""
else:
    RUNPOD_WHISPER_ENDPOINT_ID = ""
RUNPOD_WHISPER_MODEL = os.getenv("RUNPOD_WHISPER_MODEL", "turbo")

# Transcription provider mode: "auto" | "local" | "runpod"
#   auto = use RunPod if key+id are set, else local faster-whisper
TRANSCRIPTION_PROVIDER = os.getenv("TRANSCRIPTION_PROVIDER", "auto").lower().strip()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "turbo")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "float16")

TARGET_SAMPLE_RATE = 16000
# Narrative-aware variable-length clipping bounds (30s hard minimum)
CLIP_DURATION_HARD_MIN = float(os.getenv("CLIP_DURATION_HARD_MIN", "30"))
CLIP_DURATION_HARD_MAX = float(os.getenv("CLIP_DURATION_HARD_MAX", "90"))
# Legacy duration aliases kept for back-compat only
CLIP_DURATION_MIN = int(CLIP_DURATION_HARD_MIN)
CLIP_DURATION_MAX = int(CLIP_DURATION_HARD_MAX)

# Bump whenever cached rendered media must be regenerated for a new layout.
RENDER_VERSION = os.getenv("RENDER_VERSION", "caption-sync-tail-v5")
CTA_OUTRO_ENABLED = os.getenv("CTA_OUTRO_ENABLED", "true").lower() in ("1", "true", "yes", "on")
CTA_OUTRO_SECONDS = max(0.0, float(os.getenv("CTA_OUTRO_SECONDS", "4.0")))
NUM_CLIPS_LOCAL = 3
NUM_CLIPS_YOUTUBE = 3

# Never allow empty clip lists - this is a production rule
MIN_CLIPS = 3

PEAK_THRESHOLD_MULTIPLIER = 1.5
# A "valley" = RMS below mean × this factor. Lower = stricter (only dead silences).
# 0.5 = "this moment is at least half as quiet as the average frame."
VALLEY_THRESHOLD_MULTIPLIER = 0.5
# Minimum duration (seconds) of a low-energy region to count as a valley
VALLEY_MIN_DURATION_S = 1.0
# Padding around a valley to form a clip window (so the valley has context)
VALLEY_CONTEXT_PADDING_S = 4.0

# ─── STEEP EVENT DETECTION (NEW) ─────────────────────────────────────────
# A "steep" event is a sudden TRANSITION in energy, not a sustained region.
# It catches "wait for it" beats:
#   [loud] "I lost everything..." [DROP] [quiet] "...then made 10 Cr" [JUMP] [loud]
#
# These are different from peaks/valleys (which are sustained regions):
#   peak    = 1.5× mean energy for >1s
#   valley  = <0.5× mean energy for >1s
#   steep   = 0.3× mean energy DROP or RISE in <1s
#
# Lower values = more sensitive (catches smaller transitions). Default 0.3
# works well for podcast content; lower to 0.2 for music, raise to 0.5 for
# monotone content.
STEEP_MIN_RELATIVE_DROP = float(os.getenv("STEEP_MIN_RELATIVE_DROP", "0.3"))
STEEP_MIN_RELATIVE_RISE = float(os.getenv("STEEP_MIN_RELATIVE_RISE", "0.3"))

CROP_WIDTH = 608
CROP_HEIGHT = 1080

FFMPEG_PRESET = os.getenv("FFMPEG_PRESET", "fast").strip() or "fast"
FFMPEG_CQ = 16
FFMPEG_AUDIO_BITRATE = "256k"

# BUGFIX 2026-06-15: 24h was too short — users come back to "download my
# clips" pages and find them gone. 7d is the sweet spot for a free tier
# (≈30MB × 20 runs/day × 7d = 4.2GB max). For paid tier or beyond 7d,
# use S3/Backblaze B2 cold storage (see docs/caching-strategy.md).
FILE_RETENTION_HOURS = 24 * 7  # 7 days
CLEANUP_INTERVAL_HOURS = 6    # 4×/day check is enough (was hourly = CPU waste)

YTDLP_FORMAT = "best[height>=720]/best"

# ─── YouTube anti-bot infrastructure (bgutil PO-token provider) ───
# Static client emulation no longer bypasses YouTube's bot checks (as of 2025+).
# The bgutil container runs a local PO-token provider on :4416; yt-dlp's
# `bgutil-ytdlp-pot-provider` plugin (pip-installed) calls it per video to
# generate a fresh token that YouTube treats as a real web/mobile-web client.
# See https://github.com/Brainicism/bgutil-ytdlp-pot-provider
BGUTIL_POT_BASE_URL = os.getenv("BGUTIL_POT_BASE_URL", "http://127.0.0.1:4416")
# Optional SOCKS5 proxy for cloud-IP reputation workarounds. Empty by default
# (no proxy). Set to e.g. "socks5://user:pass@home-ip:1080" at deploy time.
YT_PROXY = os.getenv("YT_PROXY", "")

import shutil as _shutil

FFMPEG_PATH = os.getenv("FFMPEG_PATH") or _shutil.which("ffmpeg")
FFPROBE_PATH = os.getenv("FFPROBE_PATH") or _shutil.which("ffprobe")

if not FFMPEG_PATH:
    try:
        import static_ffmpeg
        _ffmpeg_bins = list(Path(static_ffmpeg.__file__).parent.glob("bin/**/ffmpeg"))
        if _ffmpeg_bins and _ffmpeg_bins[0].exists():
            FFMPEG_PATH = str(_ffmpeg_bins[0])
            _ffprobe_bins = list(Path(static_ffmpeg.__file__).parent.glob("bin/**/ffprobe"))
            if _ffprobe_bins and _ffprobe_bins[0].exists():
                FFPROBE_PATH = str(_ffprobe_bins[0])
    except Exception:
        pass

if not FFMPEG_PATH:
    FFMPEG_PATH = "ffmpeg"
if not FFPROBE_PATH:
    FFPROBE_PATH = "ffprobe"

_SUPPORTS_JS_RUNTIMES = None

def ytdlp_supports_js_runtimes() -> bool:
    global _SUPPORTS_JS_RUNTIMES
    if _SUPPORTS_JS_RUNTIMES is None:
        try:
            import subprocess
            proc = subprocess.run([YTDLP_PATH, "--help"], capture_output=True, text=True, timeout=5)
            _SUPPORTS_JS_RUNTIMES = "--js-runtimes" in (proc.stdout or "")
        except Exception:
            _SUPPORTS_JS_RUNTIMES = False
    return bool(_SUPPORTS_JS_RUNTIMES)
# Pin to venv-installed yt-dlp (2026+ has --js-runtimes, --remote-components
# needed for YouTube's 2025+ challenge solver). System /usr/bin/yt-dlp is
# typically the old 2024 version from apt and breaks.
import sys
_py_dir = Path(sys.executable).parent
_cand_venv = _py_dir / ("yt-dlp.exe" if sys.platform == "win32" else "yt-dlp")
if _cand_venv.exists():
    _DEFAULT_YTDLP = str(_cand_venv)
else:
    _DEFAULT_YTDLP = _shutil.which("yt-dlp") or "yt-dlp"

_VENV_YTDLP = "/app/RelatiV/backend/.venv/bin/yt-dlp"
if os.path.exists(_VENV_YTDLP):
    _DEFAULT_YTDLP = _VENV_YTDLP
YTDLP_PATH = os.getenv("YTDLP_PATH", _DEFAULT_YTDLP)

SURGICAL_DOWNLOAD_SECONDS = 90
SPIKE_ANALYSIS_SECONDS = 30
SURGICAL_TOP_N_CANDIDATES = 5
MAX_DISK_USAGE_MB = 150
AUDIO_ONLY_BITRATE = "128k"
MAX_SURGICAL_SEGMENTS = 3
# Number of concurrent yt-dlp workers for parallel segment download.
# 3 = 3 segments in parallel = ~3× speedup on the audio phase.
# Bounded by proxy pool size + outgoing socket count on the host.
PARALLEL_SURGICAL_WORKERS = int(os.getenv("PARALLEL_SURGICAL_WORKERS", "3"))
AUDIO_FALLBACK_LIMIT_MB = 50
SURGICAL_BUFFER_SECONDS = 10

_possible_cookies = [
    Path(os.getenv("COOKIES_PATH") or os.getenv("YOUTUBE_COOKIES_FILE", ""))
    if (os.getenv("COOKIES_PATH") or os.getenv("YOUTUBE_COOKIES_FILE")) else None,
    BASE_DIR / "cookies.txt",
    BASE_DIR / "backend" / "cookies.txt",
    BASE_DIR.parent / "cookies.txt",
    Path.home() / "Documents" / "youtube_cookies.txt",
    Path.home() / "youtube_cookies.txt",
    Path(r"C:\Users\Deepraj sharma\Documents\youtube_cookies.txt"),
    Path(r"C:\Users\DEEPRAJ\Documents\youtube_cookies.txt"),
]
COOKIES_PATH = next((p for p in _possible_cookies if p and p.exists()), BASE_DIR / "cookies.txt")

_CACHED_COOKIE_ARGS: Optional[List[str]] = None

def get_cookie_args() -> List[str]:
    """Returns the yt-dlp arguments for cookies.
    1. Checks if a known cookies.txt exists on disk.
    2. If not found, attempts to extract from Chrome / Edge to BASE_DIR / 'cookies.txt'.
    3. Caches the result so subsequent calls never incur disk / subprocess overhead.
    """
    global _CACHED_COOKIE_ARGS
    if _CACHED_COOKIE_ARGS is not None:
        return list(_CACHED_COOKIE_ARGS)

    import subprocess
    import shutil

    for p in _possible_cookies:
        if p and p.exists() and p.stat().st_size > 100:
            _working = TEMP_DIR / "youtube_cookies_working.txt"
            try:
                shutil.copy2(str(p), str(_working))
                _CACHED_COOKIE_ARGS = ["--cookies", str(_working)]
                return list(_CACHED_COOKIE_ARGS)
            except Exception:
                _CACHED_COOKIE_ARGS = ["--cookies", str(p)]
                return list(_CACHED_COOKIE_ARGS)

    # Attempt automatic extraction into BASE_DIR / "cookies.txt"
    target = BASE_DIR / "cookies.txt"
    for b in ("chrome", "edge", "brave", "firefox"):
        try:
            cmd = [
                YTDLP_PATH,
                "--cookies-from-browser", b,
                "--cookies", str(target),
                "--skip-download",
                "https://www.youtube.com",
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=10)
            if target.exists() and target.stat().st_size > 100:
                print(f"[Cookies] Extracted YouTube cookies from {b} to {target}")
                _CACHED_COOKIE_ARGS = ["--cookies", str(target)]
                return list(_CACHED_COOKIE_ARGS)
        except Exception:
            pass

    # If extraction is unavailable or DPAPI blocked, return empty list
    _CACHED_COOKIE_ARGS = []
    return []

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
VISION_ENABLED = os.getenv("VISION_ENABLED", "false").lower() == "true"

# --- Pipeline version switch ---
# 1 = legacy 6-stage pipeline (audio → transcribe → select → face → render)
# 2 = new 9-stage pipeline (analyze → energy → hooks → surgical → transcribe → taste → face → render → captions)
# Default: 2. The new pipeline is the strategic direction; old stays as fallback.
PIPELINE_VERSION = int(os.getenv("PIPELINE_VERSION", "2"))
if PIPELINE_VERSION not in (1, 2):
    raise ValueError(f"PIPELINE_VERSION must be 1 or 2, got {PIPELINE_VERSION}")

NUM_SNAPSHOTS_PER_CLIP = 3
SNAPSHOT_JPEG_QUALITY = 90
SNAPSHOT_OUTPUT_SIZE = (720, 1280)

# --- Proxy pool (rotating residential) ---
# YT_PROXY_POOL="http://u:p@h:p,http://u:p@h:p,..." rotates per yt-dlp call
# Falls back to single YT_PROXY (legacy) for back-compat.
import random as _random
_PROXY_POOL_RAW = os.getenv("YT_PROXY_POOL", "").strip()
if _PROXY_POOL_RAW:
    _PROXY_POOL = [p.strip() for p in _PROXY_POOL_RAW.split(",") if p.strip()]
else:
    _PROXY_POOL = [YT_PROXY] if YT_PROXY else []


def get_proxy():
    """Pick a random proxy from the pool. Returns None if pool is empty."""
    if not _PROXY_POOL:
        return None
    return _random.choice(_PROXY_POOL)


# ─── ENGAGEMENT HEATMAP & NARRATIVE CLIPPING CONFIG ───────────────────────
# Feature flags
ENABLE_YT_REPLAY = os.getenv("ENABLE_YT_REPLAY", "true").lower() in ("true", "1", "yes")
ENABLE_TWITCH_SIGNALS = os.getenv("ENABLE_TWITCH_SIGNALS", "true").lower() in ("true", "1", "yes")

# Signal fusion weights (tunable, default: external 0.40, audio 0.30, transcript 0.30)
SIGNAL_WEIGHT_EXTERNAL = float(os.getenv("SIGNAL_WEIGHT_EXTERNAL", "0.40"))
SIGNAL_WEIGHT_AUDIO = float(os.getenv("SIGNAL_WEIGHT_AUDIO", "0.30"))
SIGNAL_WEIGHT_TRANSCRIPT = float(os.getenv("SIGNAL_WEIGHT_TRANSCRIPT", "0.30"))

# Heatmap grid & detection parameters
HEATMAP_GRID_STEP_S = float(os.getenv("HEATMAP_GRID_STEP_S", "5.0"))
HEATMAP_WINDOW_S = float(os.getenv("HEATMAP_WINDOW_S", "300.0"))  # 5 min rolling median
HEATMAP_MASK_PCT = float(os.getenv("HEATMAP_MASK_PCT", "0.03"))   # mask first/last 3%
HEATMAP_PEAK_MIN_DISTANCE_S = float(os.getenv("HEATMAP_PEAK_MIN_DISTANCE_S", "60.0"))
HEATMAP_MAX_COVERAGE_PCT = float(os.getenv("HEATMAP_MAX_COVERAGE_PCT", "0.35"))  # max 35% of video
LONG_VIDEO_THRESHOLD_S = float(os.getenv("LONG_VIDEO_THRESHOLD_S", "1200.0"))     # 20 minutes

# Narrative-aware unit & boundary rules
NARRATIVE_PADDING_START_S = float(os.getenv("NARRATIVE_PADDING_START_S", "0.30"))  # ~300ms pre-sentence lead-in
NARRATIVE_PADDING_END_S = float(os.getenv("NARRATIVE_PADDING_END_S", "0.25"))    # 150-300ms audio breath
DEAD_AIR_MAX_S = float(os.getenv("DEAD_AIR_MAX_S", "0.40"))
PAUSE_BOUNDARY_THRESHOLD_S = float(os.getenv("PAUSE_BOUNDARY_THRESHOLD_S", "0.70"))

# Final ranking weights (sum to 1.0)
RANK_WEIGHT_STANDALONE = float(os.getenv("RANK_WEIGHT_STANDALONE", "0.30"))
RANK_WEIGHT_COMPLETENESS = float(os.getenv("RANK_WEIGHT_COMPLETENESS", "0.25"))
RANK_WEIGHT_HOOK = float(os.getenv("RANK_WEIGHT_HOOK", "0.25"))
RANK_WEIGHT_HEAT = float(os.getenv("RANK_WEIGHT_HEAT", "0.20"))

# Closing, reward & CTA configuration
ENABLE_CLOSING_CTA = os.getenv("ENABLE_CLOSING_CTA", "false").lower() in ("true", "1", "yes")
CLOSING_CTA_TEXT = os.getenv("CLOSING_CTA_TEXT", "Follow for more")
CLOSING_PADDING_S = float(os.getenv("CLOSING_PADDING_S", "0.30"))

