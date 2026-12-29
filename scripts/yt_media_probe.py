"""LOQ keeper subprocess. Use the listener runtime and a disposable session only."""
import os
from pathlib import Path
import subprocess
import sys


def decodes_audio(path):
    if not path.is_file() or path.stat().st_size == 0:
        return False
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
         "-i", str(path), "-map", "0:a:0", "-t", "0.1", "-ac", "1", "-ar", "8000",
         "-f", "s16le", "pipe:1"], capture_output=True, timeout=10,
    )
    return result.returncode == 0 and len(result.stdout) >= 1600


def check(candidate, url):
    os.environ["COOKIES_PATH"] = str(candidate)
    from backend.utils.ytagent_downloader import _apply_cookie_opts, _is_youtube_blocked
    from ytagent.methods._ytdlp_base import build_opts
    from yt_dlp import YoutubeDL

    sample = candidate.parent / "sample"
    opts = _apply_cookie_opts(build_opts(
        format="bestaudio[ext=m4a]/bestaudio/best", outtmpl=str(sample),
        extra={"test": True, "noplaylist": True, "ignoreerrors": False,
               "retries": 0, "fragment_retries": 0, "extractor_retries": 0,
               "socket_timeout": 20, "fixup": "never"},
    ))
    if not opts.get("cookiefile"):
        return "probe_failed"
    try:
        with YoutubeDL(opts) as client:
            if client.download([url]):
                return "probe_failed"
    except Exception as exc:
        return "manual_sign_in_required" if _is_youtube_blocked(str(exc)) else "probe_failed"
    return "verified" if decodes_audio(sample) else "probe_failed"


if __name__ == "__main__":
    try:
        status = check(Path(sys.argv[1]), sys.argv[2])
    except (ImportError, FileNotFoundError):
        status = "runtime_unavailable"
    except Exception:
        status = "probe_failed"
    sys.exit({"verified": 0, "manual_sign_in_required": 10, "runtime_unavailable": 11,
              "probe_failed": 12}[status])
