"""Visual craft utilities: fonts, textured surfaces, cutout extraction, grading, and strokes.

Designed for sharp, repeatable 1080x1920 vertical video rendering using Pillow + NumPy.
"""
from __future__ import annotations

from dataclasses import dataclass
import functools
import hashlib
import math
from pathlib import Path
import re
import struct
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, features

from .schema import ArtDirectionLock, AssetRef, Palette


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ease_out_cubic(x: float) -> float:
    t = clamp01(x)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(x: float) -> float:
    t = clamp01(x)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


BUNDLED_FONTS_DIR = Path(__file__).resolve().parent / "fonts"
DEVANAGARI_FALLBACK_FONT = "NotoSansDevanagari-Bold"

DEVANAGARI_LINE_HEIGHT = 1.38
LATIN_SANS_LINE_HEIGHT = 1.16
LATIN_SERIF_LINE_HEIGHT = 1.14

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F\uA8E0-\uA8FF\u1CD0-\u1CFF\U00011B00-\U00011B5F]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]")
_SOFT_BREAK_RE = re.compile(r"([-–—/_]+|\u200b)")
_DEVANAGARI_VIRAMA = "\u094d"
_ZWNJ = "\u200c"
_ZWJ = "\u200d"
_IGNORED_COVERAGE_CHARS = frozenset({" ", "\t", "\r", "\n", "\u00a0", "\u200b", "\ufeff"})


def _repo_root() -> Path:
    parents = Path(__file__).resolve().parents
    return parents[3] if len(parents) > 3 else Path(__file__).resolve().parent


SHARED_REPO_FONTS_DIR = _repo_root() / "backend" / "assets" / "fonts"


@functools.lru_cache(maxsize=1)
def shaping_capabilities() -> Dict[str, Any]:
    """Report actual Pillow text-shaping engine availability (zero side effects)."""
    caps: Dict[str, bool] = {}
    for name in ("raqm", "harfbuzz", "fribidi", "freetype2"):
        try:
            caps[name] = bool(features.check(name))
        except Exception:
            caps[name] = False
    raqm_ok = caps["raqm"]
    return {
        **caps,
        "layout_engine": "raqm" if raqm_ok else "basic",
        "complex_shaping_available": raqm_ok,
    }


def _is_devanagari_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x0900 <= cp <= 0x097F
        or 0xA8E0 <= cp <= 0xA8FF
        or 0x1CD0 <= cp <= 0x1CFF
        or 0x11B00 <= cp <= 0x11B5F
    )


def has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text))


def detect_script_profile(text: str) -> str:
    """Classify normalized text as 'latin', 'devanagari', or 'mixed' (Hinglish)."""
    norm = unicodedata.normalize("NFC", text)
    deva = bool(_DEVANAGARI_RE.search(norm))
    latin = bool(_LATIN_LETTER_RE.search(norm))
    if deva and latin:
        return "mixed"
    if deva:
        return "devanagari"
    return "latin"


def get_line_height_for_text(
    text: str,
    font_name: str = "Inter-Bold",
    override: Optional[float] = None,
) -> float:
    """Return script-aware line height preventing Devanagari matra collisions."""
    if override is not None and math.isfinite(override) and override > 0:
        return float(override)
    if has_devanagari(text):
        return DEVANAGARI_LINE_HEIGHT
    key = font_name.lower()
    if "serif" in key or "playfair" in key or "italic" in key:
        return LATIN_SERIF_LINE_HEIGHT
    return LATIN_SANS_LINE_HEIGHT


def split_clusters(text: str) -> List[str]:
    """Split text into orthographic clusters that never break Devanagari matras,
    combining marks, ZWJ/ZWNJ joiners, or virama-linked conjuncts.
    """
    norm = unicodedata.normalize("NFC", text)
    if not norm:
        return []
    clusters: List[str] = []
    i = 0
    n = len(norm)
    while i < n:
        chunk = [norm[i]]
        i += 1
        while i < n:
            ch = norm[i]
            prev = norm[i - 1]
            is_mark = unicodedata.category(ch) in ("Mn", "Mc", "Me")
            is_joiner = ch in (_ZWNJ, _ZWJ)
            follows_virama = prev == _DEVANAGARI_VIRAMA
            follows_joiner = prev in (_ZWNJ, _ZWJ)
            if is_mark or is_joiner or ((follows_virama or follows_joiner) and _is_devanagari_char(ch)):
                chunk.append(ch)
                i += 1
            else:
                break
        clusters.append("".join(chunk))
    return clusters


@functools.lru_cache(maxsize=32)
def _inspect_font_file(path_str: str) -> Dict[str, Any]:
    """Inspect a TTF/OTF font's cmap coverage and OpenType layout tables (pure stdlib)."""
    empty: Dict[str, Any] = {
        "codepoints": frozenset(),
        "has_gsub": False,
        "has_gpos": False,
        "has_gdef": False,
        "upm": 0,
        "ascender_ratio": 0.0,
        "descender_ratio": 0.0,
        "line_gap_ratio": 0.0,
    }
    try:
        data = Path(path_str).read_bytes()
    except OSError:
        return empty
    if len(data) < 12:
        return empty
    sfnt = data[:4]
    if sfnt not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        return empty
    try:
        num_tables = struct.unpack_from(">H", data, 4)[0]
        tables: Dict[str, Tuple[int, int]] = {}
        for i in range(num_tables):
            off = 12 + i * 16
            if off + 16 > len(data):
                break
            tag, _, t_off, t_len = struct.unpack_from(">4sIII", data, off)
            tables[tag.decode("ascii", "replace")] = (t_off, t_len)

        codepoints: set[int] = set()
        if "cmap" in tables:
            c_off, _ = tables["cmap"]
            _, n_sub = struct.unpack_from(">HH", data, c_off)
            best: Optional[Tuple[int, int]] = None
            for i in range(n_sub):
                _, _, sub_off = struct.unpack_from(">HHI", data, c_off + 4 + i * 8)
                pos = c_off + sub_off
                if pos + 2 > len(data):
                    continue
                fmt = struct.unpack_from(">H", data, pos)[0]
                if fmt == 12:
                    best = (12, pos)
                    break
                if fmt == 4 and best is None:
                    best = (4, pos)
            if best is not None and best[0] == 4:
                pos = best[1]
                _, _, _, seg_count_x2 = struct.unpack_from(">HHHH", data, pos)
                seg_count = seg_count_x2 // 2
                ends = struct.unpack_from(f">{seg_count}H", data, pos + 14)
                starts = struct.unpack_from(f">{seg_count}H", data, pos + 16 + seg_count_x2)
                for s_cp, e_cp in zip(starts, ends):
                    if s_cp == 0xFFFF and e_cp == 0xFFFF:
                        break
                    codepoints.update(range(s_cp, e_cp + 1))
            elif best is not None and best[0] == 12:
                pos = best[1]
                _, _, _, _, n_groups = struct.unpack_from(">HHIII", data, pos)
                for g in range(n_groups):
                    s_cp, e_cp, _ = struct.unpack_from(">III", data, pos + 16 + g * 12)
                    codepoints.update(range(s_cp, min(e_cp, 0x10FFFF) + 1))

        upm = 0
        asc_r = 0.0
        desc_r = 0.0
        gap_r = 0.0
        if "head" in tables:
            h_off, _ = tables["head"]
            upm = struct.unpack_from(">H", data, h_off + 18)[0]
        if upm > 0 and "hhea" in tables:
            hh_off, _ = tables["hhea"]
            asc, desc, lgap = struct.unpack_from(">hhh", data, hh_off + 4)
            asc_r = asc / upm
            desc_r = desc / upm
            gap_r = lgap / upm

        return {
            "codepoints": frozenset(codepoints),
            "has_gsub": "GSUB" in tables,
            "has_gpos": "GPOS" in tables,
            "has_gdef": "GDEF" in tables,
            "upm": upm,
            "ascender_ratio": asc_r,
            "descender_ratio": desc_r,
            "line_gap_ratio": gap_r,
        }
    except (struct.error, ValueError, IndexError):
        return empty


@functools.lru_cache(maxsize=32)
def _file_sha256_12(path_str: str) -> str:
    h = hashlib.sha256()
    with open(path_str, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _candidate_font_paths(font_name: str, extra_dirs: Iterable[Path] = ()) -> list[Path]:
    """Build ordered candidate font paths: bundled fonts first, then extra/shared/remotion/OS."""
    repo_root = _repo_root()
    font_dirs = [
        BUNDLED_FONTS_DIR,
        *[Path(d) for d in extra_dirs],
        SHARED_REPO_FONTS_DIR,
        repo_root / "remotion-renderer" / "public" / "fonts",
        Path.cwd() / "remotion-renderer" / "public" / "fonts",
        Path.cwd().parent / "remotion-renderer" / "public" / "fonts",
    ]

    exact = Path(font_name)
    candidates: list[Path] = []
    if exact.is_file():
        candidates.append(exact)

    key = font_name.lower().replace(" ", "").replace("_", "-")
    known_alias = False
    if "devanagari" in key or "noto" in key or "hindi" in key:
        known_alias = True
        names = [
            "NotoSansDevanagari-Bold.ttf",
            "Poppins-ExtraBold.ttf",
        ]
        sys_paths = [
            Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"),
            Path("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf"),
            Path("/System/Library/Fonts/Kohinoor.ttc"),
            Path("/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc"),
            Path("/System/Library/Fonts/Supplemental/ITFDevanagari.ttc"),
        ]
    elif "serif" in key or "playfair" in key or "italic" in key:
        known_alias = True
        names = [
            "PlayfairDisplay-Italic.ttf",
            "LiberationSerif-Italic.ttf",
            "NimbusRoman-Italic.otf",
            "PlayfairDisplay-Variable.ttf",
        ]
        sys_paths = [
            Path("/usr/share/fonts/opentype/urw-base35/NimbusRoman-Italic.otf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"),
            Path("/usr/share/fonts/opentype/urw-base35/P052-Italic.otf"),
            Path("/usr/share/fonts/opentype/urw-base35/P052-BoldItalic.otf"),
            Path("/usr/share/fonts/opentype/urw-base35/C059-Italic.otf"),
            Path("/System/Library/Fonts/Supplemental/Georgia Italic.ttf"),
            Path("/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"),
        ]
    elif "anton" in key or "display" in key:
        known_alias = True
        names = ["Anton-Regular.ttf", "Inter-ExtraBold.ttf", "Inter-Bold.ttf"]
        sys_paths = [
            Path("/usr/share/fonts/opentype/urw-base35/NimbusSans-Bold.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Black.ttf"),
            Path("/System/Library/Fonts/Helvetica.ttc"),
        ]
    elif "extrabold" in key:
        known_alias = True
        names = ["Inter-ExtraBold.ttf", "Inter-Bold.ttf"]
        sys_paths = [
            Path("/usr/share/fonts/opentype/urw-base35/NimbusSans-Bold.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Helvetica.ttc"),
        ]
    else:
        known_alias = any(tok in key for tok in ("inter", "sans", "bold"))
        names = ["Inter-Bold.ttf", "Inter-ExtraBold.ttf"]
        sys_paths = [
            Path("/usr/share/fonts/opentype/urw-base35/NimbusSans-Bold.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Helvetica.ttc"),
        ]

    # For custom font names not matching built-in aliases, try exact filename matches first.
    if not known_alias:
        stem = Path(font_name).name
        for d in font_dirs:
            for ext_name in (stem, f"{stem}.ttf", f"{stem}.otf"):
                candidates.append(d / ext_name)

    # Always prioritize bundled fonts directory FIRST for all font families (including serif-italic)
    # before falling back to extra_dirs, shared backend/assets/fonts, remotion-renderer/public/fonts,
    # or OS system paths.
    for d in font_dirs:
        for n in names:
            candidates.append(d / n)
    candidates.extend(sys_paths)

    return candidates


class FontBank:
    """Cached font loader prioritizing bundled static fonts for cross-OS parity."""

    def __init__(self, extra_dirs: Iterable[Path] = ()) -> None:
        self._extra_dirs = tuple(Path(d) for d in extra_dirs)
        self._resolved: Dict[str, Optional[Path]] = {}
        self._cache: Dict[Tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

    def resolve(self, font_name: str) -> Optional[Path]:
        if font_name not in self._resolved:
            found = next(
                (p for p in _candidate_font_paths(font_name, self._extra_dirs) if p.is_file()),
                None,
            )
            self._resolved[font_name] = found
        return self._resolved[font_name]

    def manifest(self) -> Dict[str, Dict[str, str]]:
        """Return {logical_name: {'filename': ..., 'sha256_12': ...}} for resolved fonts."""
        out: Dict[str, Dict[str, str]] = {}
        for logical_name, path in self._resolved.items():
            if path is not None and path.is_file():
                out[logical_name] = {
                    "filename": path.name,
                    "sha256_12": _file_sha256_12(str(path)),
                }
        return out

    def coverage_report(self, font_name: str, text: str) -> Dict[str, Any]:
        """Inspect cmap coverage & OpenType layout tables for text in a resolved font."""
        path = self.resolve(font_name)
        info = _inspect_font_file(str(path)) if path is not None else _inspect_font_file("")
        codepoints: frozenset[int] = info["codepoints"]
        norm = unicodedata.normalize("NFC", text)
        missing: List[str] = []
        seen: set[int] = set()
        for ch in norm:
            if ch in _IGNORED_COVERAGE_CHARS:
                continue
            cp = ord(ch)
            if cp not in codepoints and cp not in seen:
                seen.add(cp)
                missing.append(f"U+{cp:04X}")
        deva_count = sum(1 for cp in range(0x0900, 0x0980) if cp in codepoints)
        return {
            "font": font_name,
            "path": str(path) if path is not None else None,
            "covered": bool(codepoints) and not missing,
            "missing_codepoints": missing,
            "devanagari_block_covered": deva_count,
            "has_devanagari": deva_count > 0,
            "has_gsub": bool(info["has_gsub"]),
            "has_gpos": bool(info["has_gpos"]),
            "has_gdef": bool(info["has_gdef"]),
        }

    def supports_text(self, font_name: str, text: str) -> bool:
        """Return True iff the resolved TTF/OTF font covers all non-whitespace chars in text."""
        if not text:
            return True
        path = self.resolve(font_name)
        if path is None:
            return False
        codepoints: frozenset[int] = _inspect_font_file(str(path))["codepoints"]
        if not codepoints:
            return False
        for ch in unicodedata.normalize("NFC", text):
            if ch in _IGNORED_COVERAGE_CHARS:
                continue
            if ord(ch) not in codepoints:
                return False
        return True

    def get(self, font_name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        size = max(12, int(round(size)))
        key = (font_name, size)
        if key not in self._cache:
            path = self.resolve(font_name)
            if path is not None:
                use_raqm = bool(shaping_capabilities()["raqm"])
                layout = ImageFont.Layout.RAQM if use_raqm else ImageFont.Layout.BASIC
                try:
                    self._cache[key] = ImageFont.truetype(str(path), size, layout_engine=layout)
                except TypeError:
                    try:
                        self._cache[key] = ImageFont.truetype(str(path), size)
                    except OSError:
                        self._cache[key] = ImageFont.load_default()
                except OSError:
                    self._cache[key] = ImageFont.load_default()
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


@dataclass(frozen=True)
class TextRun:
    text: str
    font_name: str
    script: str  # "latin" | "devanagari"


@dataclass(frozen=True)
class TextFitPlan:
    lines: Tuple[str, ...]
    line_runs: Tuple[Tuple[TextRun, ...], ...]
    font_size: int
    line_height: float
    line_widths: Tuple[float, ...]
    total_height: float
    max_width: float
    script_profile: str  # "latin" | "devanagari" | "mixed"
    wrapped: bool
    truncated: bool
    overflow: bool
    shaping_engine: str
    fonts_used: Tuple[str, ...]


def _classify_cluster(cluster: str) -> str:
    if _DEVANAGARI_RE.search(cluster):
        return "devanagari"
    if _LATIN_LETTER_RE.search(cluster):
        return "latin"
    return "neutral"


def split_script_runs(
    text: str,
    base_font: str,
    fallback_font: str = DEVANAGARI_FALLBACK_FONT,
    fonts: Optional[FontBank] = None,
) -> Tuple[TextRun, ...]:
    """Split text into contiguous script runs so Latin keeps its styled face and
    Devanagari resolves to an existing licensed Devanagari font without tofu boxes.
    """
    norm = unicodedata.normalize("NFC", text)
    if not norm:
        return ()

    profile = detect_script_profile(norm)
    if profile == "latin":
        # Avoid resolving the Devanagari font for pure Latin strings that base_font covers.
        if fonts is not None and not fonts.supports_text(base_font, norm):
            if fonts.supports_text(fallback_font, norm):
                return (TextRun(text=norm, font_name=fallback_font, script="latin"),)
        return (TextRun(text=norm, font_name=base_font, script="latin"),)

    use_fallback = fallback_font
    if fonts is not None:
        if fonts.resolve(fallback_font) is None:
            use_fallback = base_font

    if profile == "devanagari":
        # Keep the entire Devanagari phrase in a single run for intact shaping.
        chosen = base_font if (fonts is not None and fonts.supports_text(base_font, norm)) else use_fallback
        return (TextRun(text=norm, font_name=chosen, script="devanagari"),)

    # Mixed (Hinglish): preserve styled Latin face on English runs and Devanagari face on Indic runs.
    clusters = split_clusters(norm)
    raw_kinds = [_classify_cluster(c) for c in clusters]
    first_script = next((k for k in raw_kinds if k != "neutral"), "latin")

    runs: List[TextRun] = []
    active_script = first_script
    buf: List[str] = []

    def flush() -> None:
        if not buf:
            return
        chunk = "".join(buf)
        chosen = use_fallback if active_script == "devanagari" else base_font
        if active_script == "latin" and fonts is not None and not fonts.supports_text(base_font, chunk):
            if fonts.supports_text(use_fallback, chunk):
                chosen = use_fallback
        runs.append(TextRun(text=chunk, font_name=chosen, script=active_script))
        buf.clear()

    for cluster, kind in zip(clusters, raw_kinds):
        if kind == "neutral":
            buf.append(cluster)
            continue
        if kind != active_script and buf:
            flush()
        active_script = kind
        buf.append(cluster)
    flush()
    return tuple(runs)


def _run_draw_kwargs(script: str, use_raqm: bool) -> Dict[str, Any]:
    if use_raqm and script == "devanagari":
        return {"language": "hi"}
    return {}


def _measure_runs_line(
    draw: ImageDraw.ImageDraw,
    fonts: FontBank,
    runs: Sequence[TextRun],
    size: int,
    use_raqm: bool,
) -> Tuple[float, Tuple[int, int, int, int]]:
    """Measure advance width and baseline-relative union ink bbox for a line of runs."""
    if not runs:
        return (0.0, (0, 0, 0, 0))
    cursor = 0.0
    min_l = float("inf")
    min_t = float("inf")
    max_r = float("-inf")
    max_b = float("-inf")
    for run in runs:
        rf = fonts.get(run.font_name, size)
        extra = _run_draw_kwargs(run.script, use_raqm)
        adv = float(draw.textlength(run.text, font=rf, **extra))
        l, t, r, b = draw.textbbox((cursor, 0.0), run.text, font=rf, anchor="ls", **extra)
        min_l = min(min_l, l)
        min_t = min(min_t, t)
        max_r = max(max_r, r)
        max_b = max(max_b, b)
        cursor += adv
    if not math.isfinite(min_l):
        return (cursor, (0, 0, int(round(cursor)), 0))
    ink_w = max_r - min_l
    return (max(cursor, ink_w), (int(math.floor(min_l)), int(math.floor(min_t)), int(math.ceil(max_r)), int(math.ceil(max_b))))


def measure_text_width(
    fonts: FontBank,
    text: str,
    size: int,
    font_name: str,
    fallback_font: str = DEVANAGARI_FALLBACK_FONT,
) -> float:
    """Measure rendered width of Latin, Devanagari, or mixed Hinglish text."""
    if not text:
        return 0.0
    dummy = Image.new("RGB", (8, 8))
    draw = ImageDraw.Draw(dummy)
    use_raqm = bool(shaping_capabilities()["raqm"])
    runs = split_script_runs(text, font_name, fallback_font=fallback_font, fonts=fonts)
    width, _ = _measure_runs_line(draw, fonts, runs, max(12, int(round(size))), use_raqm)
    return width


def _tokenize_words(segment: str) -> List[str]:
    return [tok for tok in segment.strip().split() if tok]


def _expand_soft_break_tokens(tokens: Sequence[str]) -> List[str]:
    out: List[str] = []
    for tok in tokens:
        if not _SOFT_BREAK_RE.search(tok):
            out.append(tok)
            continue
        parts = [p for p in _SOFT_BREAK_RE.split(tok) if p and p != "\u200b"]
        current = ""
        for part in parts:
            if _SOFT_BREAK_RE.fullmatch(part):
                current += part
                out.append(current)
                current = ""
            else:
                if current:
                    out.append(current)
                current = part
        if current:
            out.append(current)
    return out


def _join_tokens(tokens: Sequence[str]) -> str:
    if not tokens:
        return ""
    out = [tokens[0]]
    for i in range(1, len(tokens)):
        prev = tokens[i - 1]
        if prev[-1] in "-–—/_":
            out.append(tokens[i])
        else:
            out.append(" ")
            out.append(tokens[i])
    return "".join(out)


def _split_balanced_lines(
    tokens: Sequence[str],
    target_line_count: int,
    measure_probe: Any,
) -> List[str]:
    n = len(tokens)
    if target_line_count <= 1 or n <= 1:
        return [_join_tokens(tokens)]

    if target_line_count == 2:
        best_score = float("inf")
        best = [_join_tokens(tokens)]
        for i in range(1, n):
            a = _join_tokens(tokens[:i])
            b = _join_tokens(tokens[i:])
            wa = float(measure_probe(a))
            wb = float(measure_probe(b))
            max_w = max(wa, wb)
            imbalance = abs(wa - wb)
            orphan_penalty = max_w * 0.08 if (i == n - 1 and n >= 3 and wb < wa * 0.42) else 0.0
            score = max_w + imbalance * 0.06 + orphan_penalty
            if score < best_score:
                best_score = score
                best = [a, b]
        return best

    if target_line_count == 3 and n <= 20:
        best_score = float("inf")
        best = [_join_tokens(tokens)]
        for i in range(1, n - 1):
            a = _join_tokens(tokens[:i])
            wa = float(measure_probe(a))
            for j in range(i + 1, n):
                b = _join_tokens(tokens[i:j])
                c = _join_tokens(tokens[j:])
                wb = float(measure_probe(b))
                wc = float(measure_probe(c))
                max_w = max(wa, wb, wc)
                avg = (wa + wb + wc) / 3.0
                spread = max(abs(wa - avg), abs(wb - avg), abs(wc - avg))
                orphan_penalty = max_w * 0.08 if (j == n - 1 and n >= 4 and wc < avg * 0.45) else 0.0
                score = max_w + spread * 0.05 + orphan_penalty
                if score < best_score:
                    best_score = score
                    best = [a, b, c]
        return best

    widths = [float(measure_probe(tok)) for tok in tokens]
    total = sum(widths)
    target = total / float(target_line_count)
    result: List[str] = []
    start = 0
    remaining = target_line_count
    while start < n and remaining > 1:
        acc = 0.0
        cut = start + 1
        while cut < n - (remaining - 1):
            next_acc = acc + widths[cut - 1]
            if next_acc >= target and cut > start:
                break
            acc = next_acc
            cut += 1
        result.append(_join_tokens(tokens[start:cut]))
        start = cut
        remaining -= 1
    if start < n:
        result.append(_join_tokens(tokens[start:]))
    return result


def _split_clusters_balanced(
    text: str,
    target_line_count: int,
    measure_probe: Any,
) -> List[str]:
    clusters = split_clusters(text)
    n = len(clusters)
    if target_line_count <= 1 or n <= 1:
        return [text]

    count = min(target_line_count, n)
    widths = [max(0.01, float(measure_probe(c))) for c in clusters]
    target = sum(widths) / float(count)

    lines: List[str] = []
    start = 0
    remaining = count
    while start < n and remaining > 1:
        acc = 0.0
        cut = start
        while cut < n - (remaining - 1):
            w = widths[cut]
            if cut > start and acc + w > target and abs(acc - target) <= abs(acc + w - target):
                break
            acc += w
            cut += 1
        lines.append("".join(clusters[start:cut]))
        start = cut
        remaining -= 1
    if start < n:
        lines.append("".join(clusters[start:]))
    return lines


def _fit_lines_to_bounds(
    draw: ImageDraw.ImageDraw,
    fonts: FontBank,
    lines: Sequence[str],
    line_runs: Sequence[Tuple[TextRun, ...]],
    base_size: int,
    max_width: float,
    max_height: Optional[float],
    line_height: float,
    hard_min_size: int,
    use_raqm: bool,
) -> Tuple[int, Tuple[float, ...], bool, bool]:
    widths = [
        _measure_runs_line(draw, fonts, runs, base_size, use_raqm)[0]
        for runs in line_runs
    ]
    max_line_w = max(widths, default=0.0)
    fitted = base_size
    if max_line_w > max_width and max_line_w > 0:
        fitted = min(fitted, int(base_size * (max_width / max_line_w)))
    if max_height is not None and max_height > 0 and lines:
        height_cap = int(max_height / (len(lines) * line_height))
        fitted = min(fitted, height_cap)
    fitted = max(hard_min_size, fitted)

    for _ in range(8):
        widths = [
            _measure_runs_line(draw, fonts, runs, fitted, use_raqm)[0]
            for runs in line_runs
        ]
        max_line_w = max(widths, default=0.0)
        fits_w = max_line_w <= max_width + 0.5
        fits_h = max_height is None or (len(lines) * fitted * line_height <= max_height + 0.5)
        if (fits_w and fits_h) or fitted <= hard_min_size:
            return (fitted, tuple(widths), fits_w, fits_h)
        if not fits_w and max_line_w > 0:
            fitted = max(hard_min_size, min(fitted - 1, int(fitted * (max_width / max_line_w))))
        else:
            fitted = max(hard_min_size, fitted - 1)

    fits_w = max(widths, default=0.0) <= max_width + 0.5
    fits_h = max_height is None or (len(lines) * fitted * line_height <= max_height + 0.5)
    return (fitted, tuple(widths), fits_w, fits_h)


def fit_text_block(
    fonts: FontBank,
    text: str,
    size: int,
    font_name: str,
    max_width: float,
    *,
    max_lines: Optional[int] = None,
    max_height: Optional[float] = None,
    min_size: Optional[int] = None,
    line_spacing: Optional[float] = None,
    wrap: bool = True,
    fallback_font: str = DEVANAGARI_FALLBACK_FONT,
    draw: Optional[ImageDraw.ImageDraw] = None,
) -> TextFitPlan:
    """Compute adaptive font size and balanced, Devanagari-safe line wrapping."""
    caps = shaping_capabilities()
    use_raqm = bool(caps["raqm"])
    shaping_engine = str(caps["layout_engine"])

    norm = unicodedata.normalize("NFC", text)
    profile = detect_script_profile(norm)
    line_height = get_line_height_for_text(norm, font_name, override=line_spacing)
    safe_base = max(12, int(round(size)))
    safe_limit = max(1.0, float(max_width))
    hard_min = max(12, min(safe_base, int(round(min_size if min_size is not None else 18))))

    if not norm.strip():
        return TextFitPlan(
            lines=(),
            line_runs=(),
            font_size=safe_base,
            line_height=line_height,
            line_widths=(),
            total_height=0.0,
            max_width=safe_limit,
            script_profile=profile,
            wrapped=False,
            truncated=False,
            overflow=False,
            shaping_engine=shaping_engine,
            fonts_used=(),
        )

    meas_draw = draw if draw is not None else ImageDraw.Draw(Image.new("RGB", (8, 8)))

    def make_runs(line: str) -> Tuple[TextRun, ...]:
        return split_script_runs(line, font_name, fallback_font=fallback_font, fonts=fonts)

    def probe(s: str) -> float:
        return _measure_runs_line(meas_draw, fonts, make_runs(s), safe_base, use_raqm)[0]

    hard_segments = re.split(r"\r?\n", norm)
    if max_lines is not None:
        effective_max_lines = max(1, int(max_lines))
    elif not wrap:
        effective_max_lines = len(hard_segments)
    else:
        effective_max_lines = max(len(hard_segments), 3)

    if len(hard_segments) > 1 or not wrap or effective_max_lines == 1:
        chosen_lines: List[str] = []
        for seg in hard_segments:
            clean = seg.strip()
            if not clean:
                continue
            if wrap and len(chosen_lines) + 1 < effective_max_lines:
                words = _tokenize_words(clean)
                if len(words) > 1 and probe(clean) > safe_limit * 1.22:
                    chosen_lines.extend(_split_balanced_lines(words, 2, probe))
                    continue
            chosen_lines.append(clean)
        if not chosen_lines:
            chosen_lines = [norm.strip()]
        chosen_runs = tuple(make_runs(ln) for ln in chosen_lines)
        fit_sz, fit_ws, fits_w, fits_h = _fit_lines_to_bounds(
            meas_draw, fonts, chosen_lines, chosen_runs, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
        )
        if wrap and not fits_w and len(chosen_lines) == 1 and effective_max_lines > 1:
            target_cap = min(effective_max_lines, 3)
            for count in range(2, target_cap + 1):
                c_lines = _split_clusters_balanced(chosen_lines[0], count, probe)
                c_runs = tuple(make_runs(ln) for ln in c_lines)
                csz, cws, cfw, cfh = _fit_lines_to_bounds(
                    meas_draw, fonts, c_lines, c_runs, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
                )
                if csz >= fit_sz or cfw:
                    chosen_lines, chosen_runs = c_lines, c_runs
                    fit_sz, fit_ws, fits_w, fits_h = csz, cws, cfw, cfh
                    if cfw:
                        break
    else:
        clean = hard_segments[0].strip()
        words = _tokenize_words(clean)
        soft_tokens = _expand_soft_break_tokens(words)

        chosen_lines = [clean]
        chosen_runs = (make_runs(clean),)
        fit_sz, fit_ws, fits_w, fits_h = _fit_lines_to_bounds(
            meas_draw, fonts, chosen_lines, chosen_runs, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
        )

        # Keep a single crisp line if it fits within <= 18% shrink (preserves short-line parity).
        keep_single = fits_w and fits_h and fit_sz >= safe_base * 0.82
        if not keep_single and effective_max_lines >= 2:
            break_tokens: List[str] = words if len(words) >= 2 else (soft_tokens if len(soft_tokens) >= 2 else [])
            if len(break_tokens) >= 2:
                cand2 = _split_balanced_lines(break_tokens, 2, probe)
                runs2 = tuple(make_runs(ln) for ln in cand2)
                sz2, ws2, fw2, fh2 = _fit_lines_to_bounds(
                    meas_draw, fonts, cand2, runs2, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
                )
                if sz2 > fit_sz * 1.12 or (not fits_w and fw2):
                    chosen_lines, chosen_runs = cand2, runs2
                    fit_sz, fit_ws, fits_w, fits_h = sz2, ws2, fw2, fh2

                if (
                    effective_max_lines >= 3
                    and len(break_tokens) >= 3
                    and (fit_sz < safe_base * 0.66 or not fits_w)
                ):
                    cand3 = _split_balanced_lines(break_tokens, 3, probe)
                    runs3 = tuple(make_runs(ln) for ln in cand3)
                    sz3, ws3, fw3, fh3 = _fit_lines_to_bounds(
                        meas_draw, fonts, cand3, runs3, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
                    )
                    can_fit_3_h = max_height is None or (len(cand3) * sz3 * line_height <= max_height + 0.5)
                    if can_fit_3_h and (sz3 > fit_sz * 1.15 or (not fits_w and fw3)):
                        chosen_lines, chosen_runs = cand3, runs3
                        fit_sz, fit_ws, fits_w, fits_h = sz3, ws3, fw3, fh3

            if (not fits_w or fit_sz < safe_base * 0.45) and len(chosen_lines) == 1:
                for count in range(2, effective_max_lines + 1):
                    c_lines = _split_clusters_balanced(clean, count, probe)
                    c_runs = tuple(make_runs(ln) for ln in c_lines)
                    csz, cws, cfw, cfh = _fit_lines_to_bounds(
                        meas_draw, fonts, c_lines, c_runs, safe_base, safe_limit, max_height, line_height, hard_min, use_raqm
                    )
                    can_fit_c_h = max_height is None or (len(c_lines) * csz * line_height <= max_height + 0.5)
                    gain_threshold = 1.35 if len(chosen_lines) == 1 else 1.15
                    if can_fit_c_h and (csz > fit_sz * gain_threshold or (not fits_w and cfw)):
                        chosen_lines, chosen_runs = c_lines, c_runs
                        fit_sz, fit_ws, fits_w, fits_h = csz, cws, cfw, cfh
                        if fits_w and fit_sz >= safe_base * 0.45:
                            break

    used_fonts: List[str] = []
    for runs in chosen_runs:
        for run in runs:
            if run.font_name not in used_fonts:
                used_fonts.append(run.font_name)

    return TextFitPlan(
        lines=tuple(chosen_lines),
        line_runs=chosen_runs,
        font_size=fit_sz,
        line_height=line_height,
        line_widths=fit_ws,
        total_height=len(chosen_lines) * fit_sz * line_height,
        max_width=safe_limit,
        script_profile=profile,
        wrapped=len(chosen_lines) > 1,
        truncated=False,
        overflow=not (fits_w and fits_h),
        shaping_engine=shaping_engine,
        fonts_used=tuple(used_fonts),
    )


def draw_centered_text(
    im: Image.Image,
    fonts: FontBank,
    text: str,
    y: float,
    size: int,
    font_name: str,
    color: str | Tuple[int, int, int],
    x: Optional[float] = None,
    max_width: Optional[float] = None,
    shadow_alpha: int = 0,
    *,
    max_lines: Optional[int] = None,
    max_height: Optional[float] = None,
    min_size: Optional[int] = None,
    line_spacing: Optional[float] = None,
    wrap: bool = True,
    fallback_font: str = DEVANAGARI_FALLBACK_FONT,
) -> Tuple[int, int, int, int]:
    """Draw centered Latin/Devanagari/Hinglish text with adaptive sizing & wrapping.

    Returns the tight visual bounding box (left, top, right, bottom).
    """
    if not text or not text.strip():
        cx = int(x if x is not None else im.width / 2)
        return (cx, int(y), cx, int(y))

    cx = float(x if x is not None else im.width / 2.0)
    limit = float(max_width if max_width is not None else im.width * 0.80)
    draw = ImageDraw.Draw(im)
    use_raqm = bool(shaping_capabilities()["raqm"])
    fill = hex_to_rgb(color) if isinstance(color, str) else color

    plan = fit_text_block(
        fonts,
        text,
        size,
        font_name,
        limit,
        max_lines=max_lines,
        max_height=max_height,
        min_size=min_size,
        line_spacing=line_spacing,
        wrap=wrap,
        fallback_font=fallback_font,
        draw=draw,
    )
    if not plan.lines:
        return (int(cx), int(y), int(cx), int(y))

    # Single-line pure Latin fast path preserves pixel-exact legacy parity.
    if (
        len(plan.lines) == 1
        and len(plan.line_runs[0]) == 1
        and plan.line_runs[0][0].script == "latin"
    ):
        single_run = plan.line_runs[0][0]
        f = fonts.get(single_run.font_name, plan.font_size)
        l, t, r, b = draw.textbbox((0, 0), single_run.text, font=f)
        dx = cx - (l + r) / 2.0
        dy = y - (t + b) / 2.0
        if shadow_alpha > 0:
            pad = 16
            bw = max(1, int(math.ceil(r - l)) + pad * 2)
            bh = max(1, int(math.ceil(b - t)) + pad * 2)
            patch = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            pd = ImageDraw.Draw(patch)
            pd.text((pad - l, pad - t + 4), single_run.text, font=f, fill=(5, 8, 16, shadow_alpha))
            patch = patch.filter(ImageFilter.GaussianBlur(radius=4))
            im.paste(patch, (int(round(dx + l - pad)), int(round(dy + t - pad))), patch)
            draw = ImageDraw.Draw(im)
        draw.text((dx, dy), single_run.text, font=f, fill=fill)
        return (int(dx + l), int(dy + t), int(dx + r), int(dy + b))

    # Multi-line / Devanagari / mixed-script Hinglish baseline-aligned layout.
    step = plan.font_size * plan.line_height
    n_lines = len(plan.lines)
    top_center = y - ((n_lines - 1) * step) / 2.0

    # Collect per-run placements relative to the target image canvas.
    placements: List[Tuple[float, float, ImageFont.FreeTypeFont | ImageFont.ImageFont, TextRun]] = []
    min_l = float("inf")
    min_t = float("inf")
    max_r = float("-inf")
    max_b = float("-inf")

    for line_idx, runs in enumerate(plan.line_runs):
        line_cy = top_center + line_idx * step
        _, (bl, bt, br, bb) = _measure_runs_line(draw, fonts, runs, plan.font_size, use_raqm)
        baseline_y = line_cy - (bt + bb) / 2.0
        line_start_x = cx - (bl + br) / 2.0
        cursor = line_start_x
        for run in runs:
            rf = fonts.get(run.font_name, plan.font_size)
            extra = _run_draw_kwargs(run.script, use_raqm)
            rl, rt, rr, rb = draw.textbbox((cursor, baseline_y), run.text, font=rf, anchor="ls", **extra)
            min_l = min(min_l, rl)
            min_t = min(min_t, rt)
            max_r = max(max_r, rr)
            max_b = max(max_b, rb)
            placements.append((cursor, baseline_y, rf, run))
            cursor += float(draw.textlength(run.text, font=rf, **extra))

    if shadow_alpha > 0 and math.isfinite(min_l):
        pad = 16
        bw = max(1, int(math.ceil(max_r - min_l)) + pad * 2)
        bh = max(1, int(math.ceil(max_b - min_t)) + pad * 2)
        patch = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)
        for rx, ry, rf, run in placements:
            extra = _run_draw_kwargs(run.script, use_raqm)
            pd.text(
                (rx - min_l + pad, ry - min_t + pad + 4),
                run.text,
                font=rf,
                anchor="ls",
                fill=(5, 8, 16, shadow_alpha),
                **extra,
            )
        patch = patch.filter(ImageFilter.GaussianBlur(radius=4))
        im.paste(patch, (int(round(min_l - pad)), int(round(min_t - pad))), patch)
        draw = ImageDraw.Draw(im)

    for rx, ry, rf, run in placements:
        extra = _run_draw_kwargs(run.script, use_raqm)
        draw.text((rx, ry), run.text, font=rf, anchor="ls", fill=fill, **extra)

    if not math.isfinite(min_l):
        return (int(cx), int(y), int(cx), int(y))
    return (int(min_l), int(min_t), int(max_r), int(max_b))


def draw_organic_stroke(
    im: Image.Image,
    x_start: float,
    y: float,
    width: float,
    progress: float,
    color: str | Tuple[int, int, int],
    thickness: int = 7,
    seed_phase: float = 0.0,
) -> None:
    """Draw an animated hand-drawn pen stroke (underline or strikethrough)."""
    p = clamp01(progress)
    if p <= 0.01 or width <= 4:
        return
    steps = max(2, int(100 * p))
    pts = [
        (
            x_start + (i * width / 100.0),
            y - 5.5 * math.sin(i * 0.028 + seed_phase) + 1.6 * math.sin(i * 0.21 + seed_phase),
        )
        for i in range(steps)
    ]
    if len(pts) >= 2:
        fill = hex_to_rgb(color) if isinstance(color, str) else color
        ImageDraw.Draw(im).line(pts, fill=fill, width=thickness, joint="curve")


@functools.lru_cache(maxsize=16)
def make_textured_surface(
    width: int,
    height: int,
    hex_color: str,
    grain_strength: float = 0.25,
    vignette_strength: float = 0.35,
    seed: int = 51,
) -> Image.Image:
    """Generate a cached textured editorial canvas (radial vignette + subtle film grain)."""
    r0, g0, b0 = hex_to_rgb(hex_color)
    yy, xx = np.ogrid[:height, :width]
    nx = (xx - width * 0.49) / (width * 0.78)
    ny = (yy - height * 0.46) / (height * 0.65)
    rad = nx * nx + ny * ny

    # Keep light paper subtly shaded and dark/cobalt canvases rich with depth
    luminance = (0.299 * r0 + 0.587 * g0 + 0.114 * b0) / 255.0
    vig_drop = vignette_strength * (0.12 if luminance > 0.7 else 0.38)
    factor = np.clip(1.0 - rad * vig_drop, 0.55, 1.05)

    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 14.0 * grain_strength, (height, width))

    channels = [
        np.clip(c * factor + noise, 0, 255).astype(np.uint8)
        for c in (r0, g0, b0)
    ]
    return Image.fromarray(np.stack(channels, axis=2))


@functools.lru_cache(maxsize=16)
def make_gradient_shade(
    width: int,
    height: int,
    zone: str = "bottom",
    strength: float = 0.70,
) -> Image.Image:
    """Create a smooth vertical alpha mask for caption readability over video/B-roll."""
    peak = int(round(225 * clamp01(strength)))
    y = np.arange(height, dtype=np.float32)
    if zone == "top":
        profile = np.interp(
            y,
            [0, height * 0.24, height * 0.40, height * 0.58, height],
            [peak, int(peak * 0.88), int(peak * 0.34), 0, 0],
        )
    elif zone == "both":
        top = np.interp(y, [0, height * 0.22, height * 0.42], [peak * 0.82, peak * 0.45, 0])
        bot = np.interp(y, [height * 0.55, height * 0.78, height], [0, peak * 0.85, peak])
        profile = np.maximum(top, bot)
    else:  # bottom
        profile = np.interp(
            y,
            [0, height * 0.46, height * 0.63, height * 0.76, height],
            [0, 0, int(peak * 0.36), int(peak * 0.88), peak],
        )
    col = np.clip(profile, 0.0, 255.0).astype(np.uint8).reshape(height, 1)
    return Image.fromarray(col).resize((width, height), Image.Resampling.BILINEAR)


def apply_shade(im: Image.Image, zone: str, strength: float, dark_hex: str = "#060A14") -> None:
    if zone == "none" or strength <= 0.01:
        return
    mask = make_gradient_shade(im.width, im.height, zone, strength)
    im.paste(hex_to_rgb(dark_hex), (0, 0, im.width, im.height), mask)


def apply_color_grade(im: Image.Image, grade: str) -> Image.Image:
    """Harmonize photography/B-roll to match the reel's editorial look."""
    if grade == "clean":
        return im
    if grade == "bw":
        g = ImageOps.grayscale(im)
        g = ImageOps.autocontrast(g, cutoff=1)
        return ImageOps.colorize(g, black="#101218", white="#EFECE4")
    if grade == "moody":
        out = ImageEnhance.Color(im).enhance(0.74)
        out = ImageEnhance.Contrast(out).enhance(1.12)
        out = ImageEnhance.Brightness(out).enhance(0.86)
        return out
    if grade == "warm":
        rgb = im if im.mode == "RGB" else im.convert("RGB")
        arr = np.array(rgb, dtype=np.float32)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.07 + 4.0, 0.0, 255.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.01, 0.0, 255.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.90, 0.0, 255.0)
        out = Image.fromarray(arr.astype(np.uint8))
        return ImageEnhance.Contrast(out).enhance(1.06)
    if grade == "cool":
        rgb = im if im.mode == "RGB" else im.convert("RGB")
        arr = np.array(rgb, dtype=np.float32)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.91, 0.0, 255.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.98, 0.0, 255.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.10 + 5.0, 0.0, 255.0)
        out = Image.fromarray(arr.astype(np.uint8))
        return ImageEnhance.Contrast(out).enhance(1.08)
    return im


def extract_etching_cutout(
    im: Image.Image,
    ink_hex: str,
    paper_hex: str,
    crop_box: Optional[Tuple[float, float, float, float]] = None,
) -> Image.Image:
    """Turn a white-ground illustration/etching into a crisp RGBA cutout with no white halo seam.

    Uses border flood-fill so bright interior highlights inside the artwork remain opaque
    while the outer white paper melts cleanly into any background canvas.
    """
    gray = im.convert("L")
    if crop_box is not None:
        w, h = gray.size
        x0, y0, x1, y1 = crop_box
        gray = gray.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))

    # Tight bounding box around drawn strokes, then expand with a guaranteed white margin
    # so border flood-fill always wraps cleanly around edge-touching artwork.
    ink_mask = gray.point(lambda v: 255 if v < 150 else 0)
    bbox = ink_mask.getbbox()
    if bbox:
        gray = gray.crop(bbox)
    gray = ImageOps.expand(gray, border=16, fill=255)

    # Close small line gaps for flood-fill, flood outer background, then erode back onto the
    # true ink boundary so zero white sticker halo remains around the artwork.
    sil = gray.point(lambda v: 255 if v < 200 else 0).filter(ImageFilter.MaxFilter(5))
    w, h = sil.size
    step = max(6, min(w, h) // 50)
    for x in range(0, w, step):
        for y in (0, h - 1):
            if sil.getpixel((x, y)) == 0:
                ImageDraw.floodfill(sil, (x, y), 100)
    for y in range(0, h, step):
        for x in (0, w - 1):
            if sil.getpixel((x, y)) == 0:
                ImageDraw.floodfill(sil, (x, y), 100)

    # Erode 2px back inward to strip outer white paper fringe while preserving interior highlights
    alpha = sil.point(lambda v: 0 if v == 100 else 255)
    alpha = alpha.filter(ImageFilter.MinFilter(5))
    # Defringe residual bright boundary pixels that survived erosion
    g_arr = np.asarray(gray, dtype=np.uint8)
    a_arr = np.asarray(alpha, dtype=np.uint8).copy()
    inner_core = np.asarray(alpha.filter(ImageFilter.MinFilter(7)), dtype=np.uint8)
    border_ring = (a_arr > 0) & (inner_core == 0)
    a_arr[border_ring & (g_arr > 215)] = 0
    alpha = Image.fromarray(a_arr).filter(ImageFilter.GaussianBlur(radius=0.8))

    colored = ImageOps.colorize(gray, black=ink_hex, white=paper_hex)
    colored.putalpha(alpha)
    return colored


def extract_white_to_alpha(
    im: Image.Image,
    crop_box: Optional[Tuple[float, float, float, float]] = None,
    threshold: int = 235,
) -> Image.Image:
    """Convert pure white background pixels to transparent alpha."""
    rgba = im.convert("RGBA")
    if crop_box is not None:
        w, h = rgba.size
        x0, y0, x1, y1 = crop_box
        rgba = rgba.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    is_bg = (arr[:, :, 0] > threshold) & (arr[:, :, 1] > threshold) & (arr[:, :, 2] > threshold)
    arr[is_bg, 3] = 0
    return Image.fromarray(arr)


def cover_crop_with_motion(
    im: Image.Image,
    target_w: int,
    target_h: int,
    focal_x: float = 0.5,
    focal_y: float = 0.5,
    motion: str = "ken_burns_in",
    progress: float = 0.0,
) -> Image.Image:
    """Full-bleed aspect-ratio-safe cover crop with smooth Ken Burns zoom or pan."""
    p = clamp01(progress)
    if motion == "ken_burns_in":
        zoom = 1.0 + 0.09 * p
        u, v = focal_x, focal_y
    elif motion == "ken_burns_out":
        zoom = 1.09 - 0.09 * p
        u, v = focal_x, focal_y
    elif motion == "pan_left":
        zoom = 1.10
        u = clamp01(focal_x + 0.06 * (0.5 - p))
        v = focal_y
    elif motion == "pan_right":
        zoom = 1.10
        u = clamp01(focal_x - 0.06 * (0.5 - p))
        v = focal_y
    else:
        zoom = 1.0
        u, v = focal_x, focal_y

    src_w, src_h = im.size
    target_ar = target_w / target_h
    src_ar = src_w / src_h

    if src_ar > target_ar:
        base_h = src_h
        base_w = src_h * target_ar
    else:
        base_w = src_w
        base_h = src_w / target_ar

    crop_w = base_w / zoom
    crop_h = base_h / zoom

    cx = u * src_w
    cy = v * src_h
    x0 = max(0.0, min(src_w - crop_w, cx - crop_w / 2.0))
    y0 = max(0.0, min(src_h - crop_h, cy - crop_h / 2.0))

    cropped = im.crop((int(x0), int(y0), int(x0 + crop_w), int(y0 + crop_h)))
    return cropped.resize((target_w, target_h), Image.Resampling.BICUBIC)


class AssetCache:
    """Loads, crops, cuts out, and caches visual assets once per render job."""

    def __init__(
        self,
        assets: Dict[str, AssetRef],
        art: ArtDirectionLock,
        base_dir: Optional[Path] = None,
    ) -> None:
        self._assets = assets
        self._art = art
        self._base_dir = base_dir or Path.cwd()
        self._loaded: Dict[Tuple[str, str], Image.Image] = {}

    def _resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        if p.is_file():
            return p
        rel = (self._base_dir / raw_path).resolve()
        if rel.is_file():
            return rel
        raise FileNotFoundError(f"Asset file not found: {raw_path!r} (searched {self._base_dir})")

    def get_cutout(self, asset_id: str, tint_ink: Optional[str] = None, tint_paper: Optional[str] = None) -> Image.Image:
        ink = tint_ink or self._art.palette.ink
        paper = tint_paper or self._art.palette.paper
        cache_key = (asset_id, f"cutout:{ink}:{paper}")
        if cache_key not in self._loaded:
            ref = self._assets[asset_id]
            raw = Image.open(self._resolve_path(ref.path))
            if ref.cutout_mode == "edge_flood_etching":
                img = extract_etching_cutout(raw, ink, paper, crop_box=ref.crop_box)
            elif ref.cutout_mode == "white_to_alpha":
                img = extract_white_to_alpha(raw, crop_box=ref.crop_box)
            elif ref.cutout_mode == "rgba":
                img = raw.convert("RGBA")
                if ref.crop_box is not None:
                    w, h = img.size
                    x0, y0, x1, y1 = ref.crop_box
                    img = img.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
            else:
                rgb = raw.convert("RGB")
                if ref.crop_box is not None:
                    w, h = rgb.size
                    x0, y0, x1, y1 = ref.crop_box
                    rgb = rgb.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
                img = rgb.convert("RGBA")
            self._loaded[cache_key] = img
        return self._loaded[cache_key]

    def get_photo(self, asset_id: str, grade: str = "moody") -> Image.Image:
        cache_key = (asset_id, f"photo:{grade}")
        if cache_key not in self._loaded:
            ref = self._assets[asset_id]
            raw = Image.open(self._resolve_path(ref.path)).convert("RGB")
            if ref.crop_box is not None:
                w, h = raw.size
                x0, y0, x1, y1 = ref.crop_box
                raw = raw.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
            self._loaded[cache_key] = apply_color_grade(raw, grade)
        return self._loaded[cache_key]


def surface_colors(surface: str, pal: Palette) -> Tuple[str, str, str]:
    """Return (bg_hex, default_text_hex, default_accent_hex) for a surface key."""
    if surface == "paper":
        return (pal.paper, pal.ink, pal.primary)
    if surface == "dark":
        return (pal.dark, pal.light_text, pal.accent)
    return (pal.primary, pal.light_text, pal.accent)
