"""Conservative rights review for opt-in YouTube runs. Never promises clearance."""
import logging
from pathlib import Path
import re
import subprocess

from . import rights_media
from ..utils.config import FFMPEG_PATH

log = logging.getLogger(__name__)
MAX_EXPORT = 59.0
# Leave a little room for codec priming and frame rounding.
BUDGET = MAX_EXPORT - .25
BROADCAST = re.compile(
    r"\b(ufc\s*\d+|wwe|espn|netflix|premier league|official (music video|highlights)|"
    r"full fight|match highlights|movie (scene|clip)|broadcast footage|all rights reserved)\b", re.I,
)


def _review(report, reason, *, high=False):
    report["hold"] = True
    if high or report["risk"] == "high":
        report["risk"] = "high"
    else:
        report["risk"] = "uncertain"
    if reason not in report["reasons"]:
        report["reasons"].append(reason)


def _inspect(report, path, offset, length):
    try:
        match, count, music = rights_media.scan(path, offset, length)
        report["reference_count"] = count
        if match:
            _review(report, f"Possible {match} match in the reference library.", high=True)
        if music is None:
            _review(report, "Music analysis was unavailable. Review the audio manually.")
        elif music:
            _review(report, "Music detected. Check recording and composition rights.")
    except Exception as exc:
        log.warning("Copyright media scan incomplete (%s)", type(exc).__name__)
        _review(report, "Media analysis was incomplete. Check the footage and audio manually.")


def _end_before(clip, budget):
    start = float(clip["start"])
    limit = start + budget
    segments = (clip.get("transcript") or {}).get("segments", [])
    near = [s for s in segments if limit - 12 <= float(s.get("end", 0)) <= limit]
    complete = [s for s in near if re.search(r"[.!?。！？।][’”\"']?\s*$", str(s.get("text", "")))]
    return max((float(s["end"]) for s in complete or near), default=limit)


def prepare(clip, path, source_start, metadata, options):
    """Inspect the selected source interval before captions and framing are built."""
    context = options.get("rights_context") or {}
    report = {"risk": "lower", "hold": False, "shortened": False, "reasons": [],
              "source_id": context.get("source_id"), "reference_count": 0,
              "channel_id": metadata.get("channel_id")}
    start, end = float(clip["start"]), float(clip["end"])
    if (not context.get("source_id") or not metadata.get("channel_id")
            or metadata["channel_id"] not in context.get("channels", [])):
        _review(report, "Source ownership could not be linked to your connected YouTube channel.")
    if context.get("incomplete_history"):
        _review(report, "Previous claim history is incomplete. Check this source manually.")
    for left, right in context.get("claims", []):
        if start < right and end > left:
            _review(report, "You previously reported a claim on overlapping footage.", high=True)
            break
    segments = (clip.get("transcript") or {}).get("segments", [])
    text = " ".join(str(v or "") for v in [
        metadata.get("title"), metadata.get("channel"), clip.get("viral_title"), clip.get("caption"),
        *(s.get("text") for s in segments),
    ])
    if BROADCAST.search(text):
        _review(report, "Source or transcript mentions a commercial broadcast or release.")
    if options.get("library_media"):
        _review(report, "Check the rights for the added media assets.")
    if "creative commons" in str(metadata.get("license") or "").lower():
        _review(report, "Check Creative Commons attribution and third-party material.")
    _inspect(report, path, max(0, start - source_start), end - start)
    if report["hold"]:
        outro = max(0., min(4., float(clip.get("thumbnail_outro_seconds", 0))))
        if end - start + outro > BUDGET:
            # Preserve the complete story ahead of the optional end card.
            if end - start > BUDGET:
                end = _end_before(clip, BUDGET)
                clip.update(end=end, source_end=end, duration_s=end-start, narrative_end=end,
                            tail_buffer_seconds=0)
                clip["transcript"] = {**(clip.get("transcript") or {}), "segments": [
                    s for s in segments if float(s.get("start", 0)) < end
                ]}
            clip["thumbnail_outro_seconds"] = min(outro, max(0., BUDGET - (end - start)))
            report["shortened"] = True
    return report


def validate_export(out, clip, report):
    """Recheck the encoded MP4, including added audio, CTA and graphics."""
    path = Path(out["file_path"])
    length = rights_media.duration(path)
    if length < clip["end"] - clip["start"] - 1:
        raise ValueError("Incomplete rendered clip")
    _inspect(report, path, 0, length)
    if report["hold"] and length > MAX_EXPORT:
        # Late music match or muxer overshoot. Re-encode to a sibling and
        # measure it before replacing the original. Never return an unverified cut.
        tmp = path.with_suffix(".checked.mp4")
        # If only the outro overflowed, retain the original narrative ending.
        target = BUDGET
        if clip["end"] - clip["start"] > BUDGET:
            target = _end_before(clip, BUDGET) - clip["start"]
        try:
            subprocess.run([
                FFMPEG_PATH, "-nostdin", "-y", "-v", "error", "-i", str(path),
                "-t", str(target), "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "aac",
                "-movflags", "+faststart", str(tmp),
            ], check=True, timeout=180, stderr=subprocess.PIPE)
            length = rights_media.duration(tmp)
            if not target - .5 <= length <= MAX_EXPORT:
                raise ValueError("Unable to verify shortened clip")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        report["shortened"] = True
        end = min(clip["end"], clip["start"] + target)
        clip.update(end=end, source_end=end)
        out.update(source_duration_s=end-clip["start"], file_size_mb=round(path.stat().st_size/1048576, 2),
                   cta_duration_s=max(0., target-(end-clip["start"])), cta_added=target > end-clip["start"]+.001)
    if not report["hold"]:
        report["reasons"].append("Connected source channel. No warning signals found in the checks performed.")
    report["measured_seconds"] = round(length, 3)
    out.update(copyright_check=report, duration_s=report["measured_seconds"])
