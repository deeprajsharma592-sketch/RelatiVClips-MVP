"""Process-local sandbox isolating experimental directories, caches, and logs."""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

_INFRA_PREFIXES = (
    "DATABASE_URL",
    "SUPABASE_",
    "R2_",
    "ANTHROPIC_",
    "JARVISLABS_",
    "FFMPEG_",
    "FFPROBE_",
    "YTDLP_",
    "BGUTIL_",
    "COOKIES_",
    "PROXY_",
    "WEBSHARE_",
    "EDIT_LLM_",
    "EDIT_JUDGE_",
    "CREATIVE_DIRECTOR_",
    "HYPERFRAMES_",
    "CLIP_DURATION_",
    "LLM_DAILY_",
    "RUNPOD_",
)


def ensure_server_tool_path() -> None:
    """Prepend server Node >= 22, venv/bin, and hyperframes node_modules/.bin to PATH if present."""
    candidates = [
        Path.home() / "node22" / "bin",
        Path.cwd() / "venv" / "bin",
        Path.cwd() / "hyperframes" / "node_modules" / ".bin",
    ]
    existing = [p for p in (os.environ.get("PATH") or "").split(os.pathsep) if p]
    prepend = [str(p) for p in candidates if p.is_dir() and str(p) not in existing]
    if prepend:
        os.environ["PATH"] = os.pathsep.join(prepend + existing)


def capture_env_openrouter_key() -> tuple[str, str]:
    """Read only process-provided rotated OpenRouter key before dotenv runs.

    Returns ``(api_key, source_var_name)``. Rejects reading stale OpenRouter keys
    indirectly out of ``.env``.
    """
    for var_name in ("OPENROUTER_AUDIT_API_KEY", "OPENROUTER_API_KEY"):
        val = (os.environ.get(var_name) or "").strip()
        if val:
            return val, var_name
    return "", ""


def load_infra_dotenv(env_path: Path = Path(".env")) -> None:
    """Load non-OpenRouter infra secrets (DB, R2, Anthropic LLM2) from .env if unset."""
    ensure_server_tool_path()
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if not key or not val or key in os.environ:
            continue
        if key.startswith(_INFRA_PREFIXES):
            os.environ[key] = val


@dataclass(frozen=True)
class AuditSandbox:
    root: Path
    ingest_dir: Path
    segments_dir: Path
    edit_cache_dir: Path
    edit_renders_dir: Path
    logs_dir: Path
    reports_dir: Path
    temp_root: Path
    outputs_root: Path
    cache_root: Path

    @classmethod
    def create(cls, run_id: str, base_dir: str | Path = Path("temp/model_audit")) -> "AuditSandbox":
        root = Path(base_dir).resolve() / run_id
        sb = cls(
            root=root,
            ingest_dir=root / "ingest",
            segments_dir=root / "segments",
            edit_cache_dir=root / "edit_cache",
            edit_renders_dir=root / "edit_renders",
            logs_dir=root / "logs",
            reports_dir=root / "reports",
            temp_root=root / "temp",
            outputs_root=root / "outputs",
            cache_root=root / "cache",
        )
        for p in (
            sb.root,
            sb.ingest_dir,
            sb.segments_dir,
            sb.edit_cache_dir,
            sb.edit_renders_dir,
            sb.logs_dir,
            sb.reports_dir,
            sb.temp_root,
            sb.outputs_root,
            sb.cache_root,
            sb.cache_root / "segments",
            sb.cache_root / "youtube_results",
        ):
            p.mkdir(parents=True, exist_ok=True)
        return sb

    def setup_logging(self, run_id: str) -> logging.Logger:
        log_path = self.logs_dir / f"audit_{run_id}.log"
        logger = logging.getLogger(f"experiments.model_audit.{run_id}")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
        logger.propagate = False
        return logger

    @contextmanager
    def isolated_paths(self, sub_key: str = "shared") -> Iterator[tuple[Path, Path]]:
        """Temporarily isolate backend TEMP_DIR/OUTPUTS_DIR/CACHE_DIR in this process only."""
        temp_dir = self.temp_root / sub_key
        out_dir = self.outputs_root / sub_key
        temp_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        env_targets = {
            "EDIT_CACHE_DIR": str(self.edit_cache_dir),
            "EDIT_RENDERS_DIR": str(self.edit_renders_dir),
        }
        prev_env = {k: os.environ.get(k) for k in env_targets}
        os.environ.update(env_targets)

        saved_attrs: list[tuple[Any, str, Any]] = []
        modules_to_patch = []
        for mod_path in (
            "backend.utils.config",
            "backend.pipeline.renderer",
            "backend.pipeline.surgical",
            "backend.pipeline.cache",
            "backend.pipeline.transcript_fetcher",
            "backend.routers.youtube_router",
        ):
            try:
                mod = __import__(mod_path, fromlist=["_"])
                modules_to_patch.append(mod)
            except Exception:
                pass

        attr_map = {"TEMP_DIR": temp_dir, "OUTPUTS_DIR": out_dir, "CACHE_DIR": self.cache_root}
        try:
            for mod in modules_to_patch:
                for attr, val in attr_map.items():
                    if hasattr(mod, attr):
                        saved_attrs.append((mod, attr, getattr(mod, attr)))
                        setattr(mod, attr, val)
            yield temp_dir, out_dir
        finally:
            for mod, attr, old_val in reversed(saved_attrs):
                setattr(mod, attr, old_val)
            for k, old_val in prev_env.items():
                if old_val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_val
