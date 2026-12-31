"""Cross-host visual render parity verification via pure Pillow + NumPy SSIM.

Designed to run in minimal Docker workers and local environments without
scikit-image, verifying contact-sheet / frame parity across macOS, LOQ, and
Azure Linux containers on both NumPy 1.x and 2.x.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np
from PIL import Image


def _gaussian_kernel_1d(size: int = 11, sigma: float = 1.5) -> np.ndarray:
    """Return a normalized 1D Gaussian kernel compatible with NumPy 1.x and 2.x."""
    if size <= 1:
        return np.array([1.0], dtype=np.float64)
    half = size // 2
    x = np.arange(-half, half + 1, dtype=np.float64)
    kernel = np.exp(-(x * x) / (2.0 * sigma * sigma))
    kernel /= float(np.sum(kernel))
    return kernel


def _gaussian_blur_2d(arr: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Apply separable 2D Gaussian smoothing with edge replication padding."""
    pad = len(kernel) // 2
    if pad == 0:
        return arr.copy()
    h, w = arr.shape
    padded_x = np.pad(arr, ((0, 0), (pad, pad)), mode="edge")
    horiz = np.zeros((h, w), dtype=np.float64)
    for idx, weight in enumerate(kernel):
        horiz += float(weight) * padded_x[:, idx : idx + w]

    padded_y = np.pad(horiz, ((pad, pad), (0, 0)), mode="edge")
    out = np.zeros((h, w), dtype=np.float64)
    for idx, weight in enumerate(kernel):
        out += float(weight) * padded_y[idx : idx + h, :]
    return out


def _load_luma_array(path: str | Path) -> Tuple[np.ndarray, Tuple[int, int]]:
    """Load an image as a contiguous float64 luma array and return (array, (w, h))."""
    with Image.open(path) as im:
        luma = im.convert("L")
        arr = np.array(luma, dtype=np.float64, copy=True)
        return arr, luma.size


def _ssim_luma(a: np.ndarray, b: np.ndarray) -> float:
    """Compute Wang et al. (2004) mean SSIM on two float64 [0, 255] luma arrays."""
    if a.shape != b.shape:
        raise ValueError(
            f"Image dimensions differ: {a.shape[1]}x{a.shape[0]} vs {b.shape[1]}x{b.shape[0]}"
        )
    if a.size == 0:
        raise ValueError("Cannot compute SSIM on an empty image")
    if np.array_equal(a, b):
        return 1.0

    h, w = a.shape
    win = min(11, h, w)
    if win % 2 == 0:
        win = max(1, win - 1)
    kernel = _gaussian_kernel_1d(size=win, sigma=1.5)

    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2

    mu_a = _gaussian_blur_2d(a, kernel)
    mu_b = _gaussian_blur_2d(b, kernel)
    mu_a_sq = mu_a * mu_a
    mu_b_sq = mu_b * mu_b
    mu_ab = mu_a * mu_b

    sigma_a_sq = np.maximum(0.0, _gaussian_blur_2d(a * a, kernel) - mu_a_sq)
    sigma_b_sq = np.maximum(0.0, _gaussian_blur_2d(b * b, kernel) - mu_b_sq)
    sigma_ab = _gaussian_blur_2d(a * b, kernel) - mu_ab

    numerator = (2.0 * mu_ab + c1) * (2.0 * sigma_ab + c2)
    denominator = (mu_a_sq + mu_b_sq + c1) * (sigma_a_sq + sigma_b_sq + c2)
    ssim_val = float(np.mean(numerator / denominator))
    return max(-1.0, min(1.0, ssim_val))


def compare_images_ssim(path_a: str | Path, path_b: str | Path) -> float:
    """Return mean luma SSIM in [-1.0, 1.0] between two image files."""
    arr_a, _ = _load_luma_array(path_a)
    arr_b, _ = _load_luma_array(path_b)
    return _ssim_luma(arr_a, arr_b)


def verify_parity(
    baseline_sheet: str | Path,
    candidate_sheet: str | Path,
    min_ssim: float = 0.995,
) -> Dict[str, Any]:
    """Compare baseline and candidate render sheets and return a structured parity report."""
    base_path = Path(baseline_sheet)
    cand_path = Path(candidate_sheet)
    arr_a, size_a = _load_luma_array(base_path)
    arr_b, size_b = _load_luma_array(cand_path)

    threshold = float(min_ssim)
    if size_a != size_b:
        return {
            "ok": False,
            "baseline": str(base_path),
            "candidate": str(cand_path),
            "ssim": 0.0,
            "min_ssim": threshold,
            "baseline_size": [int(size_a[0]), int(size_a[1])],
            "candidate_size": [int(size_b[0]), int(size_b[1])],
            "error": f"Image dimensions differ: {size_a[0]}x{size_a[1]} vs {size_b[0]}x{size_b[1]}",
        }

    ssim = _ssim_luma(arr_a, arr_b)
    diff = np.abs(arr_a - arr_b)
    return {
        "ok": bool(ssim >= threshold),
        "baseline": str(base_path),
        "candidate": str(cand_path),
        "ssim": round(ssim, 6),
        "min_ssim": threshold,
        "width": int(size_a[0]),
        "height": int(size_a[1]),
        "mean_abs_diff": round(float(np.mean(diff)), 4),
        "max_abs_diff": round(float(np.max(diff)), 4),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify visual render parity between baseline and candidate contact sheets."
    )
    parser.add_argument("--baseline", required=True, help="Baseline image or contact sheet path")
    parser.add_argument("--candidate", required=True, help="Candidate image or contact sheet path")
    parser.add_argument(
        "--min-ssim",
        type=float,
        default=0.995,
        help="Minimum passing mean luma SSIM (default: 0.995)",
    )
    args = parser.parse_args(argv)

    report = verify_parity(args.baseline, args.candidate, min_ssim=args.min_ssim)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
