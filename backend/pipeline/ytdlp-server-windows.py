"""Compatibility entrypoint for the authenticated yt-agent residential service."""
from pathlib import Path
from runpy import run_path

if __name__ == "__main__":
    run_path(str(Path(__file__).resolve().parents[1] / "ytdlp-server.py"), run_name="__main__")
