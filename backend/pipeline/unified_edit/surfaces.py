"""Visual craft utilities: fonts, textured surfaces, cutout extraction, grading, and strokes.

Designed for sharp, repeatable 1080x1920 vertical video rendering using Pillow + NumPy.
"""
from __future__ import annotations

import functools
import hashlib
import math
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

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


@functools.lru_cache(maxsize=32)
def _file_sha256_12(path_str: str) -> str:
    h = hashlib.sha256()
    with open(path_str, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _candidate_font_paths(font_name: str, extra_dirs: Iterable[Path] = ()) -> list[Path]:
    """Build ordered candidate font paths: bundled fonts first, then extra/remotion/OS."""
    parents = Path(__file__).resolve().parents
    repo_root = parents[3] if len(parents) > 3 else Path(__file__).resolve().parent
    font_dirs = [
        BUNDLED_FONTS_DIR,
        *[Path(d) for d in extra_dirs],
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
    if "serif" in key or "playfair" in key or "italic" in key:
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
    # before falling back to extra_dirs, remotion-renderer/public/fonts, or OS system paths.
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

    def get(self, font_name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        size = max(12, int(round(size)))
        key = (font_name, size)
        if key not in self._cache:
            path = self.resolve(font_name)
            if path is not None:
                try:
                    self._cache[key] = ImageFont.truetype(str(path), size)
                except OSError:
                    self._cache[key] = ImageFont.load_default()
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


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
) -> Tuple[int, int, int, int]:
    """Draw centered text with automatic width fitting and return (left, top, right, bottom)."""
    if not text:
        cx = int(x if x is not None else im.width / 2)
        return (cx, int(y), cx, int(y))

    cx = float(x if x is not None else im.width / 2.0)
    limit = float(max_width if max_width is not None else im.width * 0.80)
    f = fonts.get(font_name, size)
    draw = ImageDraw.Draw(im)
    measured = draw.textlength(text, font=f)
    if measured > limit and measured > 0:
        fitted = max(18, int(size * (limit / measured)))
        f = fonts.get(font_name, fitted)

    l, t, r, b = draw.textbbox((0, 0), text, font=f)
    dx = cx - (l + r) / 2.0
    dy = y - (t + b) / 2.0

    fill = hex_to_rgb(color) if isinstance(color, str) else color
    if shadow_alpha > 0:
        # Tight-bbox shadow blur (~5x faster than blurring a full 1080x1920 RGBA buffer)
        pad = 16
        bw = max(1, int(math.ceil(r - l)) + pad * 2)
        bh = max(1, int(math.ceil(b - t)) + pad * 2)
        patch = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)
        pd.text((pad - l, pad - t + 4), text, font=f, fill=(5, 8, 16, shadow_alpha))
        patch = patch.filter(ImageFilter.GaussianBlur(radius=4))
        im.paste(patch, (int(round(dx + l - pad)), int(round(dy + t - pad))), patch)
        draw = ImageDraw.Draw(im)

    draw.text((dx, dy), text, font=f, fill=fill)
    return (int(dx + l), int(dy + t), int(dx + r), int(dy + b))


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
