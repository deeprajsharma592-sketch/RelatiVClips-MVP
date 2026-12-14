#!/usr/bin/env python3
"""Sync the RelatiV demo batch into the homepage gallery.

The batch agent writes its source of truth on the render box:

    <remote-root>/outputs/demo/manifest.json
    <remote-root>/outputs/demo/<source-id>/<clip-id>_thumb.jpg
    <remote-root>/outputs/demo/<source-id>/<clip-id>.mp4

The render box is read-only. Missing previews require ffmpeg and a temporary MP4 download.
It caches YouTube originals as source.jpg, copies the manifest and clip thumbnails, then
generates a clean, typed-friendly JSON payload for the gallery.
On macOS with a Python installation missing CA certificates, set SSL_CERT_FILE=/etc/ssl/cert.pem.

Typical run (after the batch has produced a few more sources):

    python3 scripts/sync_demo_gallery.py

Options:
    --host HOST             SSH host (default: relativserver, env RELATIV_DEMO_HOST)
    --remote-root PATH      Repo root on the render box
                            (default: "/home/deeprajsharma/relativ server",
                            env RELATIV_SERVER_ROOT)
    --source-dir PATH       Read from a local demo directory instead of SSH
    --keep-stale            Do not prune thumbnails that left the manifest
    --dry-run               Report what would change without writing

Exit codes: 0 on success, 1 on a manifest/transport failure.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.request import urlopen

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_MANIFEST = REPO_ROOT / "outputs" / "demo" / "manifest.json"
PUBLIC_DEMO = REPO_ROOT / "frontend-next" / "public" / "demo"
DATA_FILE = REPO_ROOT / "frontend-next" / "src" / "data" / "demoClips.json"

DEFAULT_HOST = os.environ.get("RELATIV_DEMO_HOST", "relativserver")
DEFAULT_REMOTE_ROOT = os.environ.get(
    "RELATIV_SERVER_ROOT", "/home/deeprajsharma/relativ server"
)
REMOTE_DEMO_SUBDIR = Path("outputs") / "demo"

MIN_JPEG_BYTES = 4 * 1024
MAX_TITLE_CHARS = 74
MAX_TITLE_WORDS = 14
MAX_HOOK_CHARS = 118

DISPLAY_TARGETS = {
    "tjfaAsbaayc": 8,
    "FUtgcOxRrqY": 6,
    "E9P8rXGnzHc": 9,
    "AhP7zqoNbe8": 5,
    "NQ6gWHMvna8": 7,
    "bEqtbBYGbqQ": 6,
    "QGIY1frbVik": 4,
    "mIq16gw7kQ4": 7,
    "xWk9MP4ed-4": 4,
    "psF4pveajSI": 5,
    "xGoQcOIONVs": 4,
    "bASwlpgUBR8": 4,
    "CVh_dWt0KW0": 7,
    "EXbbK6FqAk8": 5,
    "moRYAnvYBYw": 6,
}

ACRONYMS = {
    "AI",
    "API",
    "CEO",
    "CFO",
    "CTO",
    "DIY",
    "GPU",
    "KSI",
    "MTV",
    "NBA",
    "NFL",
    "NYC",
    "TV",
    "UFO",
    "UK",
    "US",
    "USA",
    "USD",
    "VLM",
}

# Words that make a title look unfinished when they land at the end.
DANGLING_TAIL = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "but",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "of",
    "on",
    "only",
    "or",
    "over",
    "so",
    "than",
    "that",
    "the",
    "then",
    "to",
    "using",
    "was",
    "when",
    "where",
    "which",
    "while",
    "with",
}

# Filler that adds nothing when a transcript fragment becomes a title.
FILLER_PREFIX = re.compile(
    r"^(?:(?:yeah|yep|okay|ok|so|well|um|uh|hey|and|but|i mean)\b[\s,.;:\-–—]*)+",
    re.IGNORECASE,
)

PHRASE_FIXES = ((re.compile(r"\bafter when\b", re.IGNORECASE), "after"),)

MASKED_PROFANITY = re.compile(r"\[\s*_+\s*\]", re.IGNORECASE)

SMALL_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "but",
    "by",
    "for",
    "from",
    "in",
    "into",
    "nor",
    "of",
    "on",
    "or",
    "the",
    "to",
    "vs",
    "with",
}

SUBORDINATE_CLAUSE = re.compile(
    r"\b(after|before|when|while|because|if|though|although)\b", re.IGNORECASE
)

QUESTION_START = re.compile(
    r"^(who|what|when|where|why|how|do|does|did|can|could|would|should|"
    r"is|are|was|were|will|have|has|had)\b",
    re.IGNORECASE,
)

ABBREVIATION = re.compile(r"\b([ap])\.m\.", re.IGNORECASE)

# Hand-polished titles for the first snapshot where an automatic trim would
# land on a dangling phrase. New clips fall through to the generic cleaner.
TITLE_OVERRIDES = {
    # How I Started The UK's Fastest Growing Company: My Gymshark Story
    "MpftE7RwQnM_1_77s": "Between the gym and the brand",
    "MpftE7RwQnM_2_128s": "Nothing like it existed yet",
    "MpftE7RwQnM_3_196s": "Learning it all from YouTube",
    # $10,980,000 Oceanfront Estate in West Vancouver
    "s1Zt8lA8c7E_1_456s": "My favourite neighbourhood",
    "s1Zt8lA8c7E_2_240s": "Whale watching from bed",
    "s1Zt8lA8c7E_3_333s": "The room with no view",
    # Before God Sends You, He'll Interrupt You | Sarah Jakes Roberts
    "_w_bjzQ3yV0_1_100s": "Conviction you can't shrug off",
    "_w_bjzQ3yV0_2_220s": "He can carry himself",
    "_w_bjzQ3yV0_3_905s": "Nothing could separate us",
    # Ultimate Nintendo Switch 2 Unboxing!
    "Dlbv8VVBgnM_1_697s": "Smaller than I expected",
    "Dlbv8VVBgnM_2_637s": "Day-one system updates",
    "Dlbv8VVBgnM_3_316s": "Upgrades over the Pro Controller",
    # Tour a Creative Agency - The Futur HQ w/ Chris Do
    "4IOAbfXuv9s_1_143s": "Awards don't change anything",
    "4IOAbfXuv9s_1_45s": "Make a modern space old",
    "4IOAbfXuv9s_2_84s": "A new casual show format",
    # The Only Marketing Strategy That Is Working In 2026
    "UlfniLzuwa0_1_134s": "Google put it in writing",
    "UlfniLzuwa0_2_340s": "Backlinks scored 1.9",
    "UlfniLzuwa0_3_456s": "Inconsistent brands get skipped",
    # How I Made $20M with AI in One Year
    "tjfaAsbaayc_1_540s": "Pulsia's founder responds to the AI slop critics",
    "tjfaAsbaayc_2_639s": "What happened when Pulsia cut its price from $50 to $20?",
    "tjfaAsbaayc_3_940s": "We're in Tokyo",
    "tjfaAsbaayc_4_430s": "The plan to cut a $1M AI bill to $50K",
    "tjfaAsbaayc_1_500s": "By May",
    # NYC's Worst Blizzard in a Decade, hour by hour
    "FUtgcOxRrqY_2_71s": "Will there be enough snow for tubing?",
    # I Assembled The Asian Avengers! (ft. Kimchi & Ray)
    "E9P8rXGnzHc_1_1391s": "Who gets to be Captain America?",
    "E9P8rXGnzHc_2_1597s": "Was it game one or game seven against Chet?",
    "E9P8rXGnzHc_4_1754s": "One win and he's calling out KSI",
    "E9P8rXGnzHc_1_1370s": "Yo, what up?",
    "E9P8rXGnzHc_2_1811s": "Delete that footage",
    "E9P8rXGnzHc_fill_92_2198s": "Chinese or Vietnamese? Settling the debate",
    "E9P8rXGnzHc_4_2644s": "See you",
    # JasonTheWeen Hits 100,000 Twitch Subscribers!
    "AhP7zqoNbe8_2_156s": "From college classes to 100K subscribers",
    "AhP7zqoNbe8_3_2s": "Joining FaZe Without Hesitation",
    # SONG WARS: UNDERGROUND EDITION
    "bEqtbBYGbqQ_1_2531s": "The song was already out",
    "bEqtbBYGbqQ_2_651s": "I don't know how to race",
    "bEqtbBYGbqQ_1_3102s": "He made the beat himself",
    "bEqtbBYGbqQ_1_3136s": "The Zelda beat takedown",
    "bEqtbBYGbqQ_3_246s": "Between nine and ten",
    "bEqtbBYGbqQ_1_3291s": "The judges forget names",
    # Why the Internet is Dying
    "QGIY1frbVik_1_94s": "The Dead Internet Theory",
    "QGIY1frbVik_2_1221s": "The AI medical advice problem",
    "QGIY1frbVik_1_665s": "Follow the money online",
    "QGIY1frbVik_1_0s": "The AI creator who doesn't exist",
    # How a Group of Interns Became Billionaires
    "mIq16gw7kQ4_1_110s": "The lunch that started the PayPal Mafia",
    "mIq16gw7kQ4_2_169s": "The group Wang was talking about",
    "mIq16gw7kQ4_3_413s": "FTX collapsed. He built the fix",
    "mIq16gw7kQ4_4_0s": "The intern photo nobody expected",
    # Harvard Just Discovered AI Isn't Actually Working
    "xWk9MP4ed-4_1_810s": "The prompt factory",
    "xWk9MP4ed-4_1_729s": "The AI productivity question",
    "xWk9MP4ed-4_2_459s": "Amazon's six-hour outage",
    "xWk9MP4ed-4_3_294s": "Does AI speed up coding?",
    # rakai is officially a lamb bro..
    "psF4pveajSI_1_3103s": "The age math backfires",
    "psF4pveajSI_2_2588s": "The age guess, corrected",
    "psF4pveajSI_3_2166s": "Thirteen cars, counted out",
    "psF4pveajSI_1_2429s": "Five jobs before the fame",
    "psF4pveajSI_2_2031s": "The real estate broker plan",
    # Joe & Matt Walsh Go Back and Forth on the Moon Landing Conspiracy
    "xGoQcOIONVs_1_30s": "Why not the Russians?",
    "xGoQcOIONVs_2_846s": "Can we survive space?",
    # Inside Nettspend's Vans Half Cab Release in Los Angeles
    "bASwlpgUBR8_1_108s": "Best friend Laila is a fan",
    "bASwlpgUBR8_2_252s": "Fan meets his idol",
    # I Bought a $10,000,000 House!
    "CVh_dWt0KW0_1_883s": "Five years of streaming",
    "CVh_dWt0KW0_1_801s": "The glasses I'll never wear again",
    "CVh_dWt0KW0_1_575s": "First crib with a pool",
    "CVh_dWt0KW0_1_360s": "The living situation lie",
    "CVh_dWt0KW0_1_807s": "A million streams in three days",
    # Clix x Madison Beer
    "EXbbK6FqAk8_1_910s": "This one's all about you",
    "EXbbK6FqAk8_2_189s": "I need a better shotgun",
    "EXbbK6FqAk8_2_269s": "Nerves fade with time",
    "EXbbK6FqAk8_2_739s": "Nervous before the push",
    # I Helped Rakai Shop For His First Car!
    "moRYAnvYBYw_1_97s": "You can't return a car",
    "moRYAnvYBYw_2_180s": "Trying to get in the Lamb Bros chat",
    "moRYAnvYBYw_3_418s": "If you crash, you buy two cars",
    "moRYAnvYBYw_1_104s": "The cheap car costs more",
    "moRYAnvYBYw_1_372s": "What the Lambo warranty covers",
    "moRYAnvYBYw_2_648s": "Minor accident, major resale hit",
}

# Near-duplicate cuts that should not appear twice in the same source.
EXCLUDED_CLIPS = {
    "bASwlpgUBR8_2_254s",
}

# An explicit empty string suppresses a hook that only repeats a fragment.
HOOK_OVERRIDES = {
    "FUtgcOxRrqY_2_71s": "",
    "FUtgcOxRrqY_fill_90_129s": "Can you take me to get my car?",
    "E9P8rXGnzHc_1_1391s": "",
    "E9P8rXGnzHc_2_1597s": "",
    "AhP7zqoNbe8_1_781s": "",
    "AhP7zqoNbe8_2_156s": "",
    "AhP7zqoNbe8_3_2s": "",
    "bEqtbBYGbqQ_1_3102s": "",
    "bEqtbBYGbqQ_1_3136s": "",
    "bEqtbBYGbqQ_3_246s": "",
    "bEqtbBYGbqQ_1_3291s": "",
    "psF4pveajSI_3_2166s": "",
    "psF4pveajSI_1_2429s": "",
    "psF4pveajSI_2_2031s": "",
    "bASwlpgUBR8_1_108s": "",
    "bASwlpgUBR8_2_252s": "About to meet Nettspend. How are you feeling?",
    "EXbbK6FqAk8_2_269s": "",
    "EXbbK6FqAk8_1_910s": "",
    "EXbbK6FqAk8_2_189s": "You want to go fight Madison?",
    "moRYAnvYBYw_1_372s": "",
    "moRYAnvYBYw_2_648s": "",
}

# Short labels used in tabs and clip cards; the full source title stays in
# the detail dialog. New sources fall back to an automatic short title.
SOURCE_CATEGORIES = {
    "tjfaAsbaayc": "Business",
    "FUtgcOxRrqY": "Documentary",
    "E9P8rXGnzHc": "Entertainment",
    "AhP7zqoNbe8": "Gaming",
    "NQ6gWHMvna8": "Podcast",
    "bEqtbBYGbqQ": "Music",
    "QGIY1frbVik": "Tech",
    "mIq16gw7kQ4": "Business",
    "xWk9MP4ed-4": "Tech",
    "psF4pveajSI": "Entertainment",
    "xGoQcOIONVs": "Podcast",
    "bASwlpgUBR8": "Documentary",
    "CVh_dWt0KW0": "Entertainment",
    "EXbbK6FqAk8": "Gaming",
    "moRYAnvYBYw": "Entertainment",
}

SOURCE_SHORT_OVERRIDES = {
    "tjfaAsbaayc": "How I Made $20M with AI",
    "FUtgcOxRrqY": "NYC's Worst Blizzard",
    "E9P8rXGnzHc": "The Asian Avengers",
    "AhP7zqoNbe8": "JasonTheWeen Hits 100K",
    "bEqtbBYGbqQ": "Song Wars: Underground",
    "QGIY1frbVik": "Why the Internet Is Dying",
    "mIq16gw7kQ4": "How Interns Became Billionaires",
    "xWk9MP4ed-4": "Harvard on AI",
    "psF4pveajSI": "Rakai Is a Lamb",
    "xGoQcOIONVs": "The Moon Landing Debate",
    "bASwlpgUBR8": "Nettspend's Vans Release",
    "CVh_dWt0KW0": "I Bought a $10M House",
    "EXbbK6FqAk8": "Clix x Madison Beer",
    "moRYAnvYBYw": "Rakai's First Car",
}



def log(message: str) -> None:
    print(message, flush=True)


def run(command: list[str], *, input_bytes: bytes | None = None) -> bytes:
    result = subprocess.run(command, input=input_bytes, capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"{' '.join(command)} failed: {detail[:400]}")
    return result.stdout


def read_manifest(
    host: str | None, remote_root: str, source_dir: Path | None
) -> tuple[dict[str, Any], str]:
    """Read the live manifest, retrying because the batch may be mid-write."""
    attempts = 3
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            if source_dir is not None:
                raw = (source_dir / "manifest.json").read_bytes()
            else:
                remote_manifest = remote_root.rstrip("/") + "/outputs/demo/manifest.json"
                command = f"cat {shlex.quote(remote_manifest)}"
                raw = run(["ssh", "-o", "BatchMode=yes", host or DEFAULT_HOST, command])
            manifest = json.loads(raw.decode("utf-8"))
            if not isinstance(manifest, dict) or not isinstance(
                manifest.get("sources"), list
            ):
                raise ValueError("manifest has no sources[] array")
            return manifest, "local" if source_dir is not None else f"ssh:{host}"
        except (RuntimeError, OSError, ValueError, json.JSONDecodeError) as error:
            last_error = error
            if attempt < attempts:
                log(f"  manifest read attempt {attempt} failed; retrying…")
                time.sleep(1.2)
    raise RuntimeError(f"could not read demo manifest: {last_error}")


def collect_remote_thumbs(
    host: str, remote_root: str, relative_paths: Iterable[str]
) -> dict[tuple[str, str], bytes]:
    """Pull only the requested thumbnails over one SSH tar stream."""
    paths = sorted(set(relative_paths))
    if not paths:
        return {}

    remote_demo = remote_root.rstrip("/") + "/outputs/demo"
    quoted = " ".join(shlex.quote(path) for path in paths)
    command = f"cd {shlex.quote(remote_demo)} && tar -cf - {quoted}"

    files: dict[tuple[str, str], bytes] = {}
    try:
        archive = run(["ssh", "-o", "BatchMode=yes", host, command])
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                parsed = PurePosixPath(member.name)
                if parsed.is_absolute() or ".." in parsed.parts:
                    continue
                source_id = parsed.parent.name
                data = tar.extractfile(member)
                if data is not None:
                    files[(source_id, parsed.name)] = data.read()
        return files
    except RuntimeError:
        # Fall back to one read per file; slower but works on minimal boxes.
        log("  tar stream failed; falling back to per-thumbnail reads")
        for relative in paths:
            try:
                files[tuple(Path(relative).parts[-2:])] = run(
                    [
                        "ssh",
                        "-o",
                        "BatchMode=yes",
                        host,
                        f"cat {shlex.quote(remote_demo + '/' + relative)}",
                    ]
                )
            except RuntimeError as error:
                log(f"  missing thumbnail {relative}: {error}")
        return files


def is_jpeg(data: bytes) -> bool:
    return len(data) >= MIN_JPEG_BYTES and data.startswith(b"\xff\xd8")


def source_thumbnail(source_id: str) -> bytes:
    cached = PUBLIC_DEMO / source_id / "source.jpg"
    if cached.is_file():
        data = cached.read_bytes()
        if is_jpeg(data):
            return data
    for quality in ("maxresdefault", "hqdefault"):
        try:
            with urlopen(f"https://i.ytimg.com/vi/{source_id}/{quality}.jpg", timeout=12) as response:
                data = response.read()
            if is_jpeg(data):
                return data
        except OSError as error:
            log(f"  {source_id} {quality}: {error}")
    raise RuntimeError(f"no original thumbnail for {source_id}")


def load_local_thumbs(
    source_dir: Path, relative_paths: Iterable[str]
) -> dict[tuple[str, str], bytes]:
    files: dict[tuple[str, str], bytes] = {}
    for relative in relative_paths:
        path = source_dir / relative
        try:
            files[tuple(Path(relative).parts[-2:])] = path.read_bytes()
        except OSError:
            log(f"  missing thumbnail {relative}")
    return files


def clean_space(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = MASKED_PROFANITY.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t\r\n,;:-–—")


def is_headline(text: str) -> bool:
    letters = [char for char in text if char.isalpha()]
    if len(letters) < 8:
        return False
    words = text.split()
    if len(words) < 2:
        return False
    uppercase = sum(char.isupper() for char in letters)
    return uppercase / len(letters) >= 0.72


def sentence_case(text: str) -> str:
    """Convert an all-caps pipeline headline into readable title case."""
    words = text.split()
    output: list[str] = []
    for index, word in enumerate(words):
        match = re.match(r"^([^A-Za-z0-9$]*)(.*?)([^A-Za-z0-9]*)$", word)
        if not match:
            output.append(word)
            continue
        lead, core, tail = match.groups()
        if not core:
            output.append(word)
            continue
        upper_core = core.upper()
        possessive = ""
        if upper_core.endswith("'S") and upper_core[:-2] in ACRONYMS:
            possessive = "'s"
            upper_core = upper_core[:-2]
            core = core[:-2]
        if upper_core in ACRONYMS:
            cleaned = upper_core + possessive
        elif any(char.isdigit() for char in core) and core.isupper():
            cleaned = core
        else:
            cleaned = core.lower()
            if (
                index == 0
                or index == len(words) - 1
                or cleaned.lower() not in SMALL_WORDS
            ):
                cleaned = cleaned[:1].upper() + cleaned[1:]
            cleaned += possessive
        output.append(lead + cleaned + tail)
    return clean_space(" ".join(output))


def strip_filler(text: str) -> str:
    previous = None
    current = clean_space(text)
    while current != previous:
        previous = current
        current = FILLER_PREFIX.sub("", current).strip()
        current = clean_space(current)
        if current.startswith("I mean "):
            current = current[7:].strip()
    return current


def trim_dangling(text: str) -> str:
    words = text.split()
    while len(words) > 1 and words[-1].lower().strip(".,!?") in DANGLING_TAIL:
        words.pop()
    return clean_space(" ".join(words))


def strip_unfinished_subclause(text: str) -> str:
    words = text.split()
    if len(words) <= 4:
        return text
    match = SUBORDINATE_CLAUSE.search(text)
    if not match:
        return text
    prefix = text[: match.start()].strip(" ,;:-")
    if len(prefix.split()) >= 4:
        return prefix
    return text


def clamp_words(
    text: str, max_chars: int, max_words: int, *, trim_tail: bool = True
) -> str:
    words = text.split()
    kept: list[str] = []
    for word in words[:max_words]:
        candidate = " ".join([*kept, word])
        if len(candidate) > max_chars and kept:
            break
        kept.append(word)
    joined = " ".join(kept)
    return trim_dangling(joined) if trim_tail else clean_space(joined)


def finish_title(text: str, *, guess_question: bool = True) -> str:
    for pattern, replacement in PHRASE_FIXES:
        text = pattern.sub(replacement, text)
    text = strip_filler(text)
    terminal = text.endswith((".", "?", "!"))
    if not terminal:
        text = strip_unfinished_subclause(text)
    text = clamp_words(
        text, MAX_TITLE_CHARS, MAX_TITLE_WORDS, trim_tail=not terminal
    )
    text = text.strip(" \t\r\n,;:-–—\"'")
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    if guess_question and not text.endswith((".", "?", "!")) and QUESTION_START.match(
        text
    ):
        text += "?"
    if text.endswith(".") and not re.search(r"\b[ap]\.m\.$", text, re.IGNORECASE):
        text = text[:-1].rstrip()
    return text


def complete_sentences(text: str) -> list[str]:
    """Return sentence-sized pieces, keeping a.m./p.m. abbreviations intact."""
    protected = ABBREVIATION.sub(lambda match: match.group(1) + "‹m›", text)
    pieces = re.findall(r"[^.!?]+[.!?]+", protected)
    restored = [piece.replace("‹m›", ".m.") for piece in pieces]
    if not restored:
        restored = [protected.replace("‹m›", ".m.")]
    return [clean_space(piece) for piece in restored if clean_space(piece)]


def score_sentence(sentence: str) -> int:
    words = sentence.split()
    if not 2 <= len(words) <= 18:
        return -99
    letters = [char for char in sentence if char.isalpha()]
    if not letters:
        return -99
    if len(set(word.lower().strip(".,!?") for word in words)) == 1:
        return -99
    score = 0
    if sentence[0].isupper() or sentence[0].isdigit():
        score += 2
    if sentence.startswith("I "):
        score += 1
    if sentence.endswith((".", "?", "!")):
        score += 1
    if 3 <= len(words) <= 12:
        score += 1
    if not (sentence[0].isupper() or sentence[0].isdigit()):
        score -= 2
    if words[0].lower().strip(".,!?") in {
        "couple",
        "myself",
        "born",
        "want",
        "listening",
        "to",
        "and",
        "but",
    }:
        score -= 1
    if words[-1].lower().strip(".,!?") in DANGLING_TAIL:
        score -= 2
    return score


def dedupe_repeats(text: str) -> str:
    words = text.split()
    output: list[str] = []
    for word in words:
        if output and word.lower() == output[-1].lower():
            continue
        output.append(word)
    return " ".join(output)


def clean_title(raw_title: str, raw_hook: str, position: int) -> tuple[str, str | None]:
    raw_title = clean_space(raw_title)
    raw_hook = clean_space(raw_hook)

    sentences = complete_sentences(raw_title)
    best: tuple[int, str] | None = None
    for sentence in sentences:
        score = score_sentence(sentence)
        if score > -99 and (best is None or score > best[0]):
            best = (score, sentence)

    if is_headline(raw_title):
        title = sentence_case(raw_title)
    elif best is not None and best[0] >= 0:
        title = finish_title(best[1])
    elif raw_hook:
        title = finish_title(raw_hook)
    else:
        # No complete sentence: use the first readable piece. Filler removal
        # and whole-word clamping keep this from showing a half word.
        segments = re.split(r"(?<=[.!?])\s+", raw_title)
        chosen = ""
        for segment in segments:
            candidate = finish_title(segment)
            if len(candidate.split()) >= 2:
                chosen = candidate
                break
        title = chosen or f"Cut {position:02d}"

    title = dedupe_repeats(title)

    hook = ""
    if raw_hook:
        hook = finish_title(raw_hook, guess_question=False)
        hook = dedupe_repeats(hook)
        if hook and not hook.endswith((".", "?", "!")) and len(hook.split()) >= 8:
            # A long hook without a stop looks like a raw transcript slice.
            hook = ""
        if hook.lower().strip(" .,!?") == title.lower().strip(" .,!?"):
            hook = ""
        if hook and not is_headline(raw_title):
            # When the title already came from the hook, don't repeat it.
            if title.lower().strip(" .,!?") in hook.lower():
                hook = ""

    return title, hook or None


def source_short_title(title: str, max_chars: int = 40) -> str:
    text = clean_space(title)
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    if len(text) > max_chars:
        text = re.split(r",\s+(?!\d)", text, maxsplit=1)[0].strip()
    if len(text) > max_chars:
        words = text.split()
        kept: list[str] = []
        for word in words:
            candidate = " ".join([*kept, word])
            if len(candidate) > max_chars and kept:
                break
            kept.append(word)
        text = " ".join(kept)
    return text.rstrip(" ,;:-–—") or title


def clock(seconds: float) -> str:
    total = max(0, int(round(float(seconds))))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def build_payload(
    manifest: dict[str, Any], thumbs: dict[tuple[str, str], bytes]
) -> tuple[dict[str, Any], dict[tuple[str, str], bytes]]:
    source_entries: list[dict[str, Any]] = []
    clip_entries: list[dict[str, Any]] = []
    used_thumbs: dict[tuple[str, str], bytes] = {}
    skipped: list[str] = []
    now = datetime.now().astimezone()

    for source in manifest.get("sources", []):
        source_id = str(source.get("id") or "").strip()
        if not source_id:
            continue
        source_title = clean_space(str(source.get("title") or source_id))
        source_url = str(source.get("url") or "")
        source_duration = float(source.get("duration_s") or 0)
        source_clips: list[dict[str, Any]] = []

        clips = [
            clip for clip in (source.get("clips") or [])
            if str(clip.get("clip_id") or "") not in EXCLUDED_CLIPS
        ]
        target = DISPLAY_TARGETS.get(source_id, len(clips))
        if len(clips) > target:
            rng = random.Random(f"demo-display:{source_id}")
            picked = sorted(rng.sample(range(len(clips)), target))
            clips = [clips[index] for index in picked]
        for clip in sorted(clips, key=lambda item: float(item.get("start") or item.get("source_start") or 0)):
            clip_id = str(clip.get("clip_id") or "").strip()
            thumb_path = str(clip.get("thumb_path") or "")
            if not clip_id or not thumb_path:
                skipped.append(f"{source_id}/{clip_id or '?'} (missing path)")
                continue
            filename = Path(thumb_path).name
            key = (source_id, filename)
            data = thumbs.get(key)
            if not data:
                skipped.append(f"{source_id}/{clip_id} (thumbnail not copied)")
                continue
            if not is_jpeg(data):
                skipped.append(f"{source_id}/{clip_id} (thumbnail still writing)")
                continue

            position = len(source_clips) + 1
            raw_title = str(clip.get("title") or "")
            raw_hook = str(clip.get("hook_text") or "")
            title, auto_hook = clean_title(raw_title, raw_hook, position)
            if clip_id in TITLE_OVERRIDES:
                title = TITLE_OVERRIDES[clip_id]
            if clip_id in HOOK_OVERRIDES:
                hook = HOOK_OVERRIDES[clip_id] or None
            else:
                hook = auto_hook or None

            start = float(clip.get("start") or clip.get("source_start") or 0)
            end = float(clip.get("end") or clip.get("source_end") or 0)
            duration = float(clip.get("duration_s") or max(0, end - start))
            duration = round(duration, 1)
            destination = f"/demo/{source_id}/{clip_id}.jpg"
            used_thumbs[(source_id, f"{clip_id}.jpg")] = data
            source_short = SOURCE_SHORT_OVERRIDES.get(
                source_id, source_short_title(source_title)
            )

            source_clips.append(
                {
                    "id": clip_id,
                    "sourceId": source_id,
                    "sourceTitle": source_title,
                    "sourceShortTitle": source_short,
                    "sourceUrl": source_url,
                    "position": position,
                    "index": int(clip.get("index") or position),
                    "title": title,
                    "hook": hook,
                    "durationS": duration,
                    "durationLabel": clock(duration),
                    "startS": round(start, 2),
                    "startLabel": clock(start),
                    "endS": round(end, 2),
                    "endLabel": clock(end),
                    "thumb": destination,
                }
            )

        if len(source_clips) < target:
            log(f"  shortfall: {source_id} has {len(source_clips)}/{target} displayable clips")
        if not source_clips:
            continue
        source_entries.append(
            {
                "id": source_id,
                "category": SOURCE_CATEGORIES.get(source_id, "Video"),
                "thumb": f"/demo/{source_id}/source.jpg",
                "title": source_title,
                "shortTitle": SOURCE_SHORT_OVERRIDES.get(
                    source_id, source_short_title(source_title)
                ),
                "url": source_url,
                "durationS": round(source_duration, 1),
                "durationLabel": clock(source_duration),
                "clipCount": len(source_clips),
            }
        )
        clip_entries.extend(source_clips)

    payload = {
        "generatedAt": manifest.get("generated_at") or "",
        "syncedAt": now.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "snapshotDate": f"{now:%b} {now.day}, {now.year}",
        "totalClips": len(clip_entries),
        "sources": source_entries,
        "clips": clip_entries,
    }
    return payload, used_thumbs


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        handle.write(data)
        temp_name = Path(handle.name)
    os.chmod(temp_name, 0o644)
    temp_name.replace(path)


def demo_preview_path(source_id: str, clip_id: str) -> Path:
    return REPO_ROOT / "outputs" / "demo" / "previews" / source_id / f"{clip_id}.preview.mp4"


def upload_preview_to_r2(preview: Path, source_id: str, clip_id: str) -> bool:
    import os
    import ssl
    import urllib.parse
    import urllib.request

    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    bucket = os.environ.get("R2_DEMO_BUCKET", "relativ-demo-media").strip() or "relativ-demo-media"
    if not token or not account_id:
        return False
    key = f"demo/{source_id}/{clip_id}.preview.mp4"
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/r2/buckets/{bucket}/objects/{urllib.parse.quote(key, safe='/')}"
    )
    req = urllib.request.Request(
        url,
        data=preview.read_bytes(),
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "video/mp4",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
    ca_file = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context(cafile=ca_file) if Path(ca_file).exists() else ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
        res = json.loads(resp.read().decode())
    if not res.get("success"):
        raise RuntimeError(f"R2 upload failed for {key}: {res}")
    return True


def upload_preview_with_r2_keys(preview: Path, source_id: str, clip_id: str) -> bool:
    """Fallback uploader for boxes that hold R2 S3 keys but no API token."""
    import sys

    sys.path.insert(0, str(REPO_ROOT))
    from backend.services import clip_storage

    cfg = clip_storage._r2_config()
    if not cfg:
        return False
    cfg = dict(cfg)
    cfg["bucket"] = (
        os.environ.get("R2_DEMO_BUCKET", "relativ-demo-media").strip()
        or "relativ-demo-media"
    )
    key = f"demo/{source_id}/{clip_id}.preview.mp4"
    url = clip_storage._upload_to_r2(
        preview,
        key,
        content_type="video/mp4",
        cfg=cfg,
        enforce_budget=False,
    )
    return bool(url)


def ensure_preview(clip: dict, source_dir: Path | None, host: str, remote_root: str) -> None:
    source_id, clip_id = clip["sourceId"], clip["id"]
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in (source_id, clip_id)):
        raise ValueError("Invalid demo media ID")
    relative = Path(source_id) / f"{clip_id}.mp4"
    destination = demo_preview_path(source_id, clip_id)
    if destination.is_file() and destination.stat().st_size:
        return
    log(f"  encoding {clip_id}")
    with tempfile.TemporaryDirectory() as folder:
        if source_dir:
            original = source_dir / relative
        else:
            original = Path(folder) / "original.mp4"
            remote = Path(remote_root) / REMOTE_DEMO_SUBDIR / relative
            with original.open("wb") as stream:
                subprocess.run(
                    ["ssh", "-o", "BatchMode=yes", host, f"cat {shlex.quote(str(remote))}"],
                    stdout=stream, check=True,
                )
        preview = Path(folder) / "preview.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(original),
            "-map", "0:v:0", "-map", "0:a:0", "-vf", "scale=432:768:flags=lanczos,setsar=1",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "80k", "-movflags", "+faststart", str(preview),
        ], check=True)
        atomic_write(destination, preview.read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--remote-root", default=DEFAULT_REMOTE_ROOT)
    parser.add_argument("--source-dir", type=Path, default=None)
    parser.add_argument("--keep-stale", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    source_dir = args.source_dir.resolve() if args.source_dir else None
    if source_dir is not None and not source_dir.is_dir():
        log(f"error: source directory not found: {source_dir}")
        return 1

    log("RelatiV demo gallery sync")
    log(f"  repo:   {REPO_ROOT}")
    log(
        "  source: "
        + (str(source_dir) if source_dir else f"ssh://{args.host}{args.remote_root}")
    )

    try:
        manifest, origin = read_manifest(args.host, args.remote_root, source_dir)
    except RuntimeError as error:
        log(f"error: {error}")
        return 1

    log(f"  manifest read from {origin}")

    relative_paths: list[str] = []
    for source in manifest.get("sources", []):
        source_id = str(source.get("id") or "")
        for clip in source.get("clips") or []:
            thumb_path = str(clip.get("thumb_path") or "")
            if source_id and thumb_path:
                relative_paths.append(f"{source_id}/{Path(thumb_path).name}")

    if source_dir is not None:
        thumbs = load_local_thumbs(source_dir, relative_paths)
    else:
        thumbs = collect_remote_thumbs(args.host, args.remote_root, relative_paths)

    payload, used_thumbs = build_payload(manifest, thumbs)
    if payload["totalClips"] == 0:
        log("error: no clips with valid thumbnails; leaving gallery untouched")
        for source in manifest.get("sources", []):
            log(
                f"  {source.get('id')}: {len(source.get('clips') or [])} clips in manifest"
            )
        return 1

    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )

    if args.dry_run:
        log("  dry run: no files written")
        for source in payload["sources"]:
            log(f"  {source['id']}: {source['clipCount']} clips")
        log(f"  total: {payload['totalClips']} clips")
        return 0

    for source in payload["sources"]:
        try:
            used_thumbs[(source["id"], "source.jpg")] = source_thumbnail(source["id"])
        except RuntimeError as error:
            log(f"error: {error}; leaving gallery untouched")
            return 1

    uploaded_count = 0
    for clip in payload["clips"]:
        ensure_preview(clip, source_dir, args.host, args.remote_root)
        preview = demo_preview_path(clip["sourceId"], clip["id"])
        if upload_preview_to_r2(preview, clip["sourceId"], clip["id"]) or upload_preview_with_r2_keys(
            preview, clip["sourceId"], clip["id"]
        ):
            uploaded_count += 1
        duration = float(run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(preview),
        ]))
        clip["durationS"] = round(duration, 1)
        clip["durationLabel"] = clock(duration)
    if uploaded_count:
        print(f"Uploaded {uploaded_count} demo preview(s) to R2.")
    else:
        print("Note: skipped R2 upload (set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID to upload previews to R2).")

    data_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    atomic_write(LOCAL_MANIFEST, manifest_bytes)
    log(f"  snapshot: {LOCAL_MANIFEST.relative_to(REPO_ROOT)}")

    written = 0
    unchanged = 0
    PUBLIC_DEMO.mkdir(parents=True, exist_ok=True)
    expected_paths: set[Path] = set()
    for (source_id, filename), data in used_thumbs.items():
        if filename != "source.jpg":
            data = run([
                "ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1",
                "-vf", "scale=540:-2:flags=lanczos", "-q:v", "3", "-f", "mjpeg", "pipe:1",
            ], input_bytes=data)
        destination = PUBLIC_DEMO / source_id / filename
        expected_paths.add(destination.resolve())
        if destination.exists() and destination.read_bytes() == data:
            unchanged += 1
            os.chmod(destination, 0o644)
            continue
        atomic_write(destination, data)
        written += 1
    log(f"  thumbnails: {written} written, {unchanged} unchanged")

    pruned = 0
    if not args.keep_stale:
        for candidate in PUBLIC_DEMO.rglob("*.jpg"):
            if candidate.resolve() not in expected_paths:
                candidate.unlink()
                pruned += 1
        for directory in sorted(PUBLIC_DEMO.rglob("*"), reverse=True):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        if pruned:
            log(f"  stale thumbnails pruned: {pruned}")

    atomic_write(DATA_FILE, data_bytes)
    log(f"  data: {DATA_FILE.relative_to(REPO_ROOT)}")
    log("")
    for source in payload["sources"]:
        log(f"  {source['clipCount']:>2}  {source['id']}  {source['title']}")
    log(f"  {payload['totalClips']:>2}  total clips")

    skipped = []
    for source in manifest.get("sources", []):
        manifest_count = len(source.get("clips") or [])
        synced = next(
            (
                entry["clipCount"]
                for entry in payload["sources"]
                if entry["id"] == source.get("id")
            ),
            0,
        )
        if min(manifest_count, DISPLAY_TARGETS.get(source.get("id"), manifest_count)) != synced:
            skipped.append(
                f"{source.get('id')}: {manifest_count} in manifest, {synced} synced"
            )
    if skipped:
        log("  note: " + "; ".join(skipped))

    return 0


if __name__ == "__main__":
    sys.exit(main())
