#!/usr/bin/env python3
"""Landing-page demo clip batch.

Generates a target number of unique vertical clips per YouTube source through
the production API, copies them into ``outputs/demo/<video_id>/``, creates
540px-wide public thumbnails, and maintains ``outputs/demo/manifest.json``.

The script is resumable and idempotent: a source that already has the target
number of clips plus manifest entries is skipped.

Usage (on the homelab):
    ./venv/bin/python scripts/demo_batch.py                 # all sources
    ./venv/bin/python scripts/demo_batch.py --only tjfaAsbaayc
    ./venv/bin/python scripts/demo_batch.py --dry-run

Credentials: ``/tmp/demo-account.env`` (DEMO_SUPABASE_EMAIL /
DEMO_SUPABASE_PASSWORD) plus SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY from the
repo ``.env``. Nothing secret is ever logged.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ─── Editable batch configuration ────────────────────────────────────────────
REPO = Path(os.environ.get("RELATIV_REPO", "/home/deeprajsharma/relativ server"))
API_BASE = os.environ.get("RELATIV_API_BASE", "https://api.relativclips.com")

SOURCES = [
    {
        "id": "tjfaAsbaayc",
        "url": "https://youtu.be/tjfaAsbaayc",
        "title": "How I Made $20M with AI in One Year",
        "duration_s": 1004,
        "target": 10,
    },
    {
        "id": "FUtgcOxRrqY",
        "url": "https://youtu.be/FUtgcOxRrqY",
        "title": "NYC's Worst Blizzard in a Decade, hour by hour",
        "duration_s": 568,
        "target": 10,
    },
    {
        "id": "E9P8rXGnzHc",
        "url": "https://youtu.be/E9P8rXGnzHc",
        "title": "I Assembled The Asian Avengers! (ft. Kimchi & Ray)",
        "duration_s": 2878,
        "target": 10,
    },
    {
        "id": "AhP7zqoNbe8",
        "url": "https://youtu.be/AhP7zqoNbe8",
        "title": "JasonTheWeen Hits 100,000 Twitch Subscribers!",
        "duration_s": 914,
        "target": 10,
    },
    {
        "id": "NQ6gWHMvna8",
        "url": "https://youtu.be/NQ6gWHMvna8",
        "title": "INDIA'S GOT LATENT S2 Bonus EP 4 ft. Ayushmann Khurrana, Suhani Shah, Kullu, Rajat Sood",
        "duration_s": 2049,
        "target": 10,
    },
    # Explore batch. Targets are deliberately uneven (4-7) so the gallery
    # shows different source lengths instead of a constant per-video count.
    {
        "id": "bEqtbBYGbqQ",
        "url": "https://youtu.be/bEqtbBYGbqQ",
        "title": "SONG WARS: UNDERGROUND EDITION ft. Baby Osama, Iyrus, JayBay & more!",
        "duration_s": 3496,
        "target": 6,
    },
    {
        "id": "QGIY1frbVik",
        "url": "https://youtu.be/QGIY1frbVik",
        "title": "Why the Internet is Dying.",
        "duration_s": 1484,
        "target": 4,
    },
    {
        "id": "mIq16gw7kQ4",
        "url": "https://youtu.be/mIq16gw7kQ4",
        "title": "How a Group of Interns Became Billionaires",
        "duration_s": 583,
        "target": 7,
    },
    {
        "id": "xWk9MP4ed-4",
        "url": "https://youtu.be/xWk9MP4ed-4",
        "title": "Harvard Just Discovered AI Isn’t Actually Working",
        "duration_s": 867,
        "target": 4,
    },
    {
        "id": "psF4pveajSI",
        "url": "https://youtu.be/psF4pveajSI",
        "title": "rakai is officially a lamb bro..",
        "duration_s": 3433,
        "target": 5,
    },
    {
        "id": "xGoQcOIONVs",
        "url": "https://youtu.be/xGoQcOIONVs",
        "title": "Joe & Matt Walsh Go Back and Forth on the Moon Landing Conspiracy",
        "duration_s": 894,
        "target": 4,
    },
    {
        "id": "bASwlpgUBR8",
        "url": "https://youtu.be/bASwlpgUBR8",
        "title": "Inside Nettspend’s Vans Half Cab Release in Los Angeles",
        "duration_s": 338,
        "target": 4,
    },
    {
        "id": "CVh_dWt0KW0",
        "url": "https://youtu.be/CVh_dWt0KW0",
        "title": "I Bought a $10,000,000 House!",
        "duration_s": 913,
        "target": 7,
    },
    {
        "id": "EXbbK6FqAk8",
        "url": "https://youtu.be/EXbbK6FqAk8",
        "title": "Clix x Madison Beer",
        "duration_s": 976,
        "target": 5,
    },
    {
        "id": "moRYAnvYBYw",
        "url": "https://youtu.be/moRYAnvYBYw",
        "title": "I Helped Rakai Shop For His First Car!",
        "duration_s": 1830,
        "target": 6,
    },
]

TARGET_PER_SOURCE = 10
CREDITS_PER_CLIP = 200
MAX_JOBS_PER_SOURCE = 6
JOB_PLAN = [4, 4, 2]          # first three jobs; extras are 4 clips each
EXTRA_JOB_SIZE = 4
POLL_SECONDS = 12
JOB_TIMEOUT_S = 25 * 60
DEDUPE_WINDOW_S = 1.5

OUTPUTS = REPO / "outputs"
DEMO = OUTPUTS / "demo"
PUBLIC_DEMO = REPO / "frontend-next" / "public" / "landing" / "demo"
MANIFEST = DEMO / "manifest.json"
LOG_PATH = REPO / "logs" / "demo_batch.log"
LOCK_PATH = REPO / "logs" / "demo_batch.lock"
CREDS_PATH = Path("/tmp/demo-account.env")

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


# ─── Logging ─────────────────────────────────────────────────────────────────
def log(message: str, level: str = "INFO") -> None:
    line = f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} [{level}] {message}"
    print(line, flush=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ─── HTTP / auth ─────────────────────────────────────────────────────────────
class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class Api:
    def __init__(self) -> None:
        self.token: str | None = None
        self._env: dict[str, str] | None = None
        self._creds: dict[str, str] | None = None

    def _config(self) -> tuple[str, str, str, str]:
        if self._env is None:
            self._env = _read_env(REPO / ".env")
        if self._creds is None:
            self._creds = _read_env(CREDS_PATH)
        supabase = self._env.get("SUPABASE_URL", "").rstrip("/")
        apikey = self._env.get("SUPABASE_PUBLISHABLE_KEY") or self._env.get("SUPABASE_ANON_KEY", "")
        email = self._creds.get("DEMO_SUPABASE_EMAIL", "")
        password = self._creds.get("DEMO_SUPABASE_PASSWORD", "")
        missing = [
            name
            for name, value in (
                ("SUPABASE_URL", supabase),
                ("SUPABASE_PUBLISHABLE_KEY", apikey),
                ("DEMO_SUPABASE_EMAIL", email),
                ("DEMO_SUPABASE_PASSWORD", password),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(f"missing configuration: {', '.join(missing)}")
        return supabase, apikey, email, password

    def mint(self) -> None:
        supabase, apikey, email, password = self._config()
        body = json.dumps({"email": email, "password": password}).encode()
        req = urllib.request.Request(
            f"{supabase}/auth/v1/token?grant_type=password",
            data=body,
            headers={
                "apikey": apikey,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            raise ApiError(exc.code, "supabase token request failed") from None
        token = payload.get("access_token")
        if not token:
            raise RuntimeError("supabase token response had no access_token")
        self.token = token
        log("minted demo access token")

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        auth: bool = True,
        timeout: int = 90,
        retries: int = 3,
    ) -> dict:
        if auth and not self.token:
            self.mint()
        url = f"{API_BASE}{path}"
        data = json.dumps(body).encode() if body is not None else None
        last_error = "unknown"
        for attempt in range(retries + 1):
            headers = {
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            }
            if data is not None:
                headers["Content-Type"] = "application/json"
            if auth and self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    raw = response.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as exc:
                raw = exc.read()
                try:
                    parsed = json.loads(raw)
                    detail = parsed.get("detail", parsed) if isinstance(parsed, dict) else parsed
                    detail = json.dumps(detail)[:400] if not isinstance(detail, str) else detail[:400]
                except Exception:
                    detail = raw[:200].decode("utf-8", "replace")
                last_error = f"HTTP {exc.code}: {detail}"
                if exc.code == 401 and auth:
                    log("access token rejected; re-minting", "WARN")
                    self.mint()
                    continue
                if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                    delay = 15 * (attempt + 1)
                    log(f"{method} {path} -> {last_error}; retrying in {delay}s", "WARN")
                    time.sleep(delay)
                    continue
                raise ApiError(exc.code, detail) from None
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = f"network error: {exc}"
                if attempt < retries:
                    delay = 10 * (attempt + 1)
                    log(f"{method} {path} -> {last_error}; retrying in {delay}s", "WARN")
                    time.sleep(delay)
                    continue
                raise ApiError(0, last_error) from None
        raise ApiError(0, last_error)

    def me(self) -> dict:
        return self.request("GET", "/api/v1/auth/me").get("user", {})

    def active_tasks(self) -> list:
        payload = self.request("GET", "/api/v1/process/active")
        return payload.get("tasks") or []


def wait_for_idle(api: Api, max_wait_s: int = 3600) -> None:
    started = time.time()
    last = None
    while True:
        tasks = api.active_tasks()
        if not tasks:
            return
        description = ", ".join(
            f"{str(t.get('task_id', '?'))[:8]}:{t.get('status')}" for t in tasks
        )
        if description != last:
            log(f"pipeline busy ({description}); waiting for idle", "WAIT")
            last = description
        if time.time() - started > max_wait_s:
            raise RuntimeError("pipeline stayed busy for too long")
        time.sleep(10)


# ─── Manifest / media helpers ────────────────────────────────────────────────
def load_manifest() -> dict:
    if MANIFEST.exists():
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8"))
        except Exception as exc:
            backup = MANIFEST.with_suffix(f".corrupt-{int(time.time())}.json")
            shutil.copy2(MANIFEST, backup)
            log(f"manifest unreadable ({exc}); backed up to {backup.name}", "WARN")
    return {
        "generated_at": utc_now(),
        "account_balance_start": None,
        "account_balance_end": None,
        "sources": [],
    }


def save_manifest(manifest: dict) -> None:
    manifest["generated_at"] = utc_now()
    DEMO.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, MANIFEST)


def source_entry(manifest: dict, source: dict) -> dict:
    for entry in manifest["sources"]:
        if entry.get("id") == source["id"]:
            entry.setdefault("url", source["url"])
            entry.setdefault("title", source["title"])
            entry.setdefault("duration_s", source["duration_s"])
            entry.setdefault("attempts", 0)
            entry.setdefault("failures", 0)
            if "jobs" not in entry:
                # Migration for manifests written before jobs/attempts split.
                entry["jobs"] = max(0, int(entry.get("attempts", 0)) - int(entry.get("failures", 0)))
            entry.setdefault("clips", [])
            return entry
    entry = {
        "id": source["id"],
        "url": source["url"],
        "title": source["title"],
        "duration_s": source["duration_s"],
        "attempts": 0,
        "failures": 0,
        "jobs": 0,
        "clips": [],
    }
    manifest["sources"].append(entry)
    return entry


def clip_key_start(clip: dict) -> float:
    try:
        value = clip.get("source_start")
        if value is None:
            value = clip.get("start")
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def run_ffmpeg(args: list[str]) -> bool:
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode != 0:
        log(f"ffmpeg failed: {result.stderr.strip()[:300]}", "WARN")
        return False
    return True


def extract_frame(video: Path, destination: Path) -> bool:
    return run_ffmpeg(
        ["-ss", "1.5", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(destination)]
    ) and destination.exists() and destination.stat().st_size > 1024


def make_public_thumb(source_image: Path, destination: Path) -> bool:
    destination.parent.mkdir(parents=True, exist_ok=True)
    return run_ffmpeg(
        [
            "-i",
            str(source_image),
            "-vf",
            "scale=540:-2:flags=lanczos",
            "-q:v",
            "3",
            str(destination),
        ]
    ) and destination.exists() and destination.stat().st_size > 1024


def probe_media(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if result.returncode != 0:
        return {"error": result.stderr.strip()[:200]}
    try:
        streams = json.loads(result.stdout).get("streams", [])
    except Exception:
        return {"error": "unreadable ffprobe output"}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "video_codec": (video or {}).get("codec_name"),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "audio_codec": (audio or {}).get("codec_name"),
    }


def ensure_source_assets(video_id: str, entry: dict) -> None:
    """Copy/repair demo files and regenerate public thumbs for existing clips."""
    demo_dir = DEMO / video_id
    demo_dir.mkdir(parents=True, exist_ok=True)
    kept = []
    for clip in entry["clips"]:
        clip_id = str(clip.get("clip_id") or "")
        if not clip_id:
            continue
        demo_video = demo_dir / f"{clip_id}.mp4"
        output_video = OUTPUTS / f"{clip_id}.mp4"
        if not demo_video.exists():
            if output_video.exists():
                shutil.copy2(output_video, demo_video)
            else:
                log(f"dropping manifest clip with no media: {clip_id}", "WARN")
                continue
        demo_thumb = demo_dir / f"{clip_id}_thumb.jpg"
        output_thumb = OUTPUTS / f"{clip_id}_thumb.jpg"
        if not demo_thumb.exists():
            if output_thumb.exists():
                shutil.copy2(output_thumb, demo_thumb)
            elif not extract_frame(demo_video, demo_thumb):
                log(f"could not create thumb for {clip_id}", "WARN")
        clip["video_path"] = str(demo_video)
        clip["thumb_path"] = str(demo_thumb) if demo_thumb.exists() else None
        clip["index"] = len(kept) + 1
        clip["public_thumb"] = f"/landing/demo/{video_id}-{clip['index']:02d}.jpg"
        kept.append(clip)
    entry["clips"] = kept
    rebuild_public_thumbs(video_id, entry)


def rebuild_public_thumbs(video_id: str, entry: dict) -> None:
    for clip in entry["clips"]:
        thumb = clip.get("thumb_path")
        if not thumb:
            continue
        thumb_path = Path(thumb)
        if not thumb_path.exists():
            continue
        target = PUBLIC_DEMO / f"{video_id}-{int(clip['index']):02d}.jpg"
        if not target.exists() or target.stat().st_mtime < thumb_path.stat().st_mtime:
            make_public_thumb(thumb_path, target)


def collect_new_clips(
    raw_clips: list,
    existing: list,
    video_id: str,
    limit: int,
) -> list[dict]:
    demo_dir = DEMO / video_id
    accepted: list[dict] = []
    seen_keys = [clip_key_start(clip) for clip in existing]
    seen_ids = {str(clip.get("clip_id")) for clip in existing}

    for raw in raw_clips or []:
        if len(accepted) >= limit:
            break
        clip_id = str(raw.get("clip_id") or "")
        if not clip_id:
            download = str(raw.get("download_url") or "")
            candidate = os.path.basename(download.split("?")[0])
            if candidate.endswith(".mp4"):
                clip_id = candidate[:-4]
        if not clip_id or clip_id in seen_ids:
            continue
        start = float(raw.get("start") or raw.get("source_start") or 0.0)
        end = float(raw.get("end") or raw.get("source_end") or 0.0)
        key_start = raw.get("source_start")
        key_start = float(key_start) if key_start is not None else start
        if any(abs(key_start - key) < DEDUPE_WINDOW_S for key in seen_keys):
            log(f"  duplicate moment {clip_id} @ {key_start:.1f}s skipped")
            continue

        output_video = OUTPUTS / f"{clip_id}.mp4"
        if not output_video.exists():
            download = str(raw.get("download_url") or "")
            filename = os.path.basename(download.split("?")[0])
            for candidate in (OUTPUTS / filename, OUTPUTS / f"{filename}.mp4", OUTPUTS / f"{clip_id}.mp4"):
                if candidate.exists():
                    output_video = candidate
                    break
        if not output_video.exists():
            log(f"  clip {clip_id} has no local mp4; skipped", "WARN")
            continue

        demo_video = demo_dir / f"{clip_id}.mp4"
        demo_dir.mkdir(parents=True, exist_ok=True)
        if not demo_video.exists():
            shutil.copy2(output_video, demo_video)

        output_thumb = OUTPUTS / f"{clip_id}_thumb.jpg"
        demo_thumb = demo_dir / f"{clip_id}_thumb.jpg"
        if not demo_thumb.exists():
            if output_thumb.exists():
                shutil.copy2(output_thumb, demo_thumb)
            elif not extract_frame(demo_video, demo_thumb):
                log(f"  no thumbnail available for {clip_id}", "WARN")

        title = raw.get("viral_title") or raw.get("title") or raw.get("caption") or f"Clip {len(existing) + len(accepted) + 1}"
        accepted.append(
            {
                "clip_id": clip_id,
                "index": len(existing) + len(accepted) + 1,
                "start": round(start, 2),
                "end": round(end, 2),
                "duration_s": round(float(raw.get("duration_s") or (end - start)), 2),
                "title": str(title)[:300],
                "hook_text": str(raw.get("hook_text") or raw.get("caption") or "")[:500],
                "source_start": round(key_start, 2),
                "source_end": round(float(raw.get("source_end") or end), 2),
                "video_path": str(demo_video),
                "thumb_path": str(demo_thumb) if demo_thumb.exists() else None,
                "public_thumb": "",
                "storage_key": raw.get("storage_key") or None,
            }
        )
        seen_keys.append(key_start)
        seen_ids.add(clip_id)
    return accepted


# ─── Job execution ───────────────────────────────────────────────────────────
def submit_job(api: Api, source: dict, clip_count: int) -> tuple[str, int | None]:
    body = {
        "url": source["url"],
        "platform": "shorts",
        "clip_count": clip_count,
        "enable_editing": False,
        "enable_motion_graphics": False,
    }
    for attempt in range(6):
        wait_for_idle(api)
        try:
            response = api.request("POST", "/api/v1/process/youtube", body, timeout=120)
            task_id = response.get("task_id")
            if not task_id:
                raise ApiError(0, "process response had no task_id")
            log(
                f"submitted job {task_id[:8]} clip_count={clip_count} "
                f"credits_remaining={response.get('credits_remaining')}"
            )
            return str(task_id), response.get("credits_remaining")
        except ApiError as exc:
            if exc.status == 409 or "ACTIVE_JOB_LIMIT" in exc.detail:
                log("active job limit hit; waiting before resubmit", "WAIT")
                time.sleep(15)
                continue
            if exc.status in (429, 503) and attempt < 5:
                time.sleep(30)
                continue
            raise
    raise ApiError(0, "could not submit job after retries")


def poll_job(api: Api, task_id: str) -> tuple[dict | None, str | None]:
    started = time.time()
    last_line = None
    last_clips_ready = None
    while True:
        elapsed = int(time.time() - started)
        if elapsed > JOB_TIMEOUT_S:
            log(f"job {task_id[:8]} timed out after {JOB_TIMEOUT_S // 60} minutes", "ERROR")
            return None, f"timeout after {JOB_TIMEOUT_S // 60}m"
        try:
            status = api.request("GET", f"/api/v1/status/{task_id}")
        except ApiError as exc:
            if exc.status in (404, 500, 502, 503, 504) and elapsed < JOB_TIMEOUT_S:
                log(f"status {task_id[:8]} transient error: {exc.detail}", "WARN")
                time.sleep(POLL_SECONDS)
                continue
            return None, f"status error: {exc.detail}"
        state = status.get("status")
        step = str(status.get("current_step") or status.get("step_name") or "")
        line = f"{state} {status.get('progress')}% {step[:120]}"
        if line != last_line:
            log(f"  [{task_id[:8]}] {line}")
            last_line = line
        ready = status.get("clips_ready")
        if ready is not None and ready != last_clips_ready:
            log(f"  [{task_id[:8]}] {ready}/{status.get('clips_total') or '?'} clips ready")
            last_clips_ready = ready
        if state == "complete":
            return status, None
        if state == "failed":
            return None, f"job failed: {status.get('error')}"
        time.sleep(POLL_SECONDS)


def run_one_source(api: Api, manifest: dict, source: dict, dry_run: bool) -> dict:
    entry = source_entry(manifest, source)
    target = int(source.get("target") or TARGET_PER_SOURCE)
    if target > int(entry.get("target") or target):
        entry["prior_jobs"] = entry["jobs"]
        entry["prior_attempts"] = entry["attempts"]
    prior_jobs = int(entry.get("prior_jobs", 0))
    attempt_limit = int(entry.get("prior_attempts", 0)) + MAX_JOBS_PER_SOURCE * 2
    entry["target"] = target
    ensure_source_assets(source["id"], entry)
    save_manifest(manifest)

    if len(entry["clips"]) >= target:
        log(f"source {source['id']} already has {len(entry['clips'])} clips; skipping")
        return entry

    log(f"source {source['id']} starting with {len(entry['clips'])}/{target} clips")
    retry_size: int | None = None
    retry_used = False

    while len(entry["clips"]) < target and int(entry["jobs"]) - prior_jobs < MAX_JOBS_PER_SOURCE:
        attempts = int(entry.get("attempts", 0))
        jobs = int(entry["jobs"]) - prior_jobs
        if attempts >= attempt_limit:
            log(f"submission safety cap reached for {source['id']}", "ERROR")
            break
        remaining = target - len(entry["clips"])
        if retry_size is not None:
            size = min(retry_size, remaining)
        elif jobs < len(JOB_PLAN):
            size = min(JOB_PLAN[jobs], remaining)
        else:
            size = min(EXTRA_JOB_SIZE, remaining)
        retry_size = None
        size = max(1, size)

        if dry_run:
            log(f"dry-run: would submit clip_count={size} for {source['id']}")
            break

        if int(manifest["account_balance_end"]) < size * CREDITS_PER_CLIP:
            log(f"insufficient credits for {size} clips; stopping batch", "ERROR")
            raise SystemExit(1)

        entry["attempts"] = attempts + 1
        save_manifest(manifest)
        job_started = time.time()
        raw_clips: list = []
        error: str | None = None
        task_id = "?"
        try:
            task_id, credits_remaining = submit_job(api, source, size)
            if credits_remaining is not None:
                manifest["account_balance_end"] = credits_remaining
            status, error = poll_job(api, task_id)
            if status is not None:
                raw_clips = status.get("clips") or []
        except ApiError as exc:
            error = f"submit/status error: {exc.detail}"

        elapsed = int(time.time() - job_started)
        if error:
            entry["failures"] = int(entry.get("failures", 0)) + 1
            log(f"job {str(task_id)[:8]} for {source['id']} failed after {elapsed}s: {error}", "ERROR")
            save_manifest(manifest)
            if not retry_used and int(entry["attempts"]) < attempt_limit:
                log(f"retrying {source['id']} once at clip_count={size}")
                retry_size = size
                retry_used = True
            else:
                retry_used = False
            continue

        retry_used = False
        entry["jobs"] = int(entry.get("jobs", 0)) + 1
        new_clips = collect_new_clips(
            raw_clips,
            entry["clips"],
            source["id"],
            target - len(entry["clips"]),
        )
        entry["clips"].extend(new_clips)
        ensure_source_assets(source["id"], entry)
        save_manifest(manifest)
        log(
            f"job {task_id[:8]} done in {elapsed}s: +{len(new_clips)} new unique "
            f"({len(entry['clips'])}/{target})"
        )

    if len(entry["clips"]) < target:
        missing = target - len(entry["clips"])
        entry["shortfall"] = (
            f"only {len(entry['clips'])}/{target} unique clips "
            f"after {entry.get('jobs', 0)} completed job(s) ({entry.get('attempts', 0)} submissions); "
            f"{missing} short"
        )
        log(f"SOURCE SHORTFALL {source['id']}: {entry['shortfall']}", "WARN")
    else:
        entry.pop("shortfall", None)

    save_manifest(manifest)
    thumbs = len([c for c in entry["clips"] if c.get("thumb_path")])
    log(
        f"SOURCE COMPLETE {source['id']}: unique={len(entry['clips'])} "
        f"thumbs={thumbs} jobs={entry.get('jobs', 0)} "
        f"attempts={entry.get('attempts', 0)} failures={entry.get('failures', 0)}"
    )
    return entry


def validate_manifest(manifest: dict) -> None:
    total = 0
    for source in SOURCES:
        entry = next((e for e in manifest["sources"] if e.get("id") == source["id"]), None)
        if not entry:
            log(f"VALIDATE {source['id']}: missing from manifest", "ERROR")
            continue
        count = len(entry.get("clips", []))
        total += count
        problems = []
        for clip in entry.get("clips", []):
            path = Path(clip.get("video_path") or "")
            if not path.exists():
                problems.append(f"{clip.get('clip_id')}: missing mp4")
                continue
            info = probe_media(path)
            if info.get("width") != 1080 or info.get("height") != 1920:
                problems.append(f"{clip.get('clip_id')}: {info.get('width')}x{info.get('height')}")
            if info.get("video_codec") != "h264":
                problems.append(f"{clip.get('clip_id')}: video {info.get('video_codec')}")
            if info.get("audio_codec") != "aac":
                problems.append(f"{clip.get('clip_id')}: audio {info.get('audio_codec')}")
            public = REPO / "frontend-next" / "public" / str(clip.get("public_thumb", "")).lstrip("/")
            if not public.exists():
                problems.append(f"{clip.get('clip_id')}: missing public thumb")
        log(
            f"VALIDATE {source['id']}: clips={count} "
            f"problems={len(problems)}" + (f" :: {problems[:6]}" if problems else "")
        )
    log(f"VALIDATE total clips in manifest={total}")
    manifest["validated_at"] = utc_now()
    manifest["validated_clip_count"] = total
    save_manifest(manifest)


# ─── Entry point ─────────────────────────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(description="Landing demo clip batch")
    parser.add_argument("--only", action="append", default=[], help="video id to run (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="print the plan without submitting")
    parser.add_argument("--keep-creds", action="store_true", help="do not delete /tmp/demo-account.env when done")
    args = parser.parse_args()

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_PATH.open("w")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another demo_batch process is already running; exiting", "ERROR")
        return 1

    api = Api()
    selected = SOURCES
    if args.only:
        wanted = {value.strip() for value in args.only}
        selected = [s for s in SOURCES if s["id"] in wanted]
        unknown = wanted - {s["id"] for s in SOURCES}
        if unknown:
            log(f"unknown source id(s): {', '.join(sorted(unknown))}", "ERROR")
            return 2

    manifest = load_manifest()
    user = api.me()
    balance = user.get("credit_balance")
    log(
        f"batch start: role={user.get('role')} plan={user.get('plan_tier')} "
        f"balance={balance} verified={user.get('is_verified')}"
    )
    if manifest.get("account_balance_start") is None:
        manifest["account_balance_start"] = balance
    manifest["account_balance_end"] = balance
    save_manifest(manifest)

    for source in selected:
        try:
            run_one_source(api, manifest, source, args.dry_run)
        except Exception as exc:
            log(f"source {source['id']} aborted: {exc}", "ERROR")
        finally:
            save_manifest(manifest)

    try:
        balance_end = api.me().get("credit_balance")
        manifest["account_balance_end"] = balance_end
        log(f"batch end: balance={balance_end}")
    except Exception as exc:
        log(f"could not read ending balance: {exc}", "WARN")
    save_manifest(manifest)

    if not args.dry_run:
        validate_manifest(manifest)

    complete = all(
        len(next((e for e in manifest["sources"] if e.get("id") == s["id"]), {}).get("clips", []))
        >= int(s.get("target") or TARGET_PER_SOURCE)
        for s in SOURCES
    )
    if complete and not args.keep_creds:
        try:
            CREDS_PATH.unlink(missing_ok=True)
            log("removed /tmp/demo-account.env")
        except Exception as exc:
            log(f"could not remove credentials file: {exc}", "WARN")
    else:
        log("batch incomplete; /tmp/demo-account.env kept for the next run", "WARN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
