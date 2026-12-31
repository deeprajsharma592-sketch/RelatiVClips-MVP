#!/usr/bin/env python3
"""Automated Browser-vs-Export visual parity checker (Phase 5.4).

Compares paired top-row (browser preview) and bottom-row (decoded export MP4)
frames from a 2xN comparison contact sheet (or paired directories) across
corresponding regions (overall, upper header, middle visual/counter, lower caption)
to catch wrong numbers, broken transitions, framing drift, or missing assets
while allowing minor font rasterization and procedural film grain differences.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

import numpy as np
from PIL import Image, ImageFilter


def compare_frame_pair(browser_img: Image.Image, export_img: Image.Image) -> Dict[str, Any]:
    w, h = export_img.size
    b_im = browser_img.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
    e_im = export_img.convert("RGB")
    b = np.asarray(b_im, dtype=np.float32)
    e = np.asarray(e_im, dtype=np.float32)

    # Ignore top-left badge area where preview shows sceneCornerBadge (e.g. `scene_1`)
    mask = np.ones((h, w), dtype=bool)
    mask[: int(h * 0.06), : int(w * 0.25)] = False

    diff = np.abs(b - e)
    overall_mae = float(diff[mask].mean())

    def region_mae(y0: float, y1: float) -> float:
        r0, r1 = int(h * y0), max(int(h * y0) + 1, int(h * y1))
        return round(float(diff[r0:r1, :, :].mean()), 2)

    # Smoothed structural luminance correlation (radius=5 tolerates 1-2px font hinting/grain
    # while immediately failing wrong text/numbers, missing graphics, or framing drift).
    bs = np.asarray(b_im.convert("L").filter(ImageFilter.GaussianBlur(radius=5)), dtype=np.float32)[mask]
    es = np.asarray(e_im.convert("L").filter(ImageFilter.GaussianBlur(radius=5)), dtype=np.float32)[mask]
    luma_delta = abs(float(bs.mean() - es.mean()))
    if bs.std() < 2.0 and es.std() < 2.0:
        corr = 1.0 if luma_delta < 12.0 else 0.0
    elif bs.std() < 1e-3 or es.std() < 1e-3:
        corr = 0.0
    else:
        corr = float(np.corrcoef(bs, es)[0, 1])

    return {
        "overall_mae": round(overall_mae, 2),
        "header_mae": region_mae(0.12, 0.38),
        "center_mae": region_mae(0.38, 0.64),
        "caption_mae": region_mae(0.64, 0.88),
        "struct_corr": round(corr, 4),
        "mean_luma_delta": round(luma_delta, 2),
        "export_mean_luma": round(float(es.mean()), 2),
        "browser_mean_luma": round(float(bs.mean()), 2),
    }


def check_2xN_sheet(
    sheet_path: Path,
    *,
    cols: int = 6,
    max_mae: float = 18.0,
    min_corr: float = 0.85,
) -> Dict[str, Any]:
    im = Image.open(sheet_path).convert("RGB")
    W, H = im.size
    tile_w = W // cols
    tile_h = H // 2
    tiles: List[Dict[str, Any]] = []
    failures: List[str] = []

    for c in range(cols):
        x0, x1 = c * tile_w, (c + 1) * tile_w
        top_tile = im.crop((x0, 0, x1, tile_h))
        bot_tile = im.crop((x0, tile_h, x1, tile_h * 2))
        metrics = compare_frame_pair(top_tile, bot_tile)
        low_contrast_match = (
            metrics["overall_mae"] <= 8.0
            and metrics["mean_luma_delta"] <= 6.0
            and max(metrics["header_mae"], metrics["center_mae"], metrics["caption_mae"]) <= 14.0
        )
        ok = metrics["overall_mae"] <= max_mae and (
            metrics["struct_corr"] >= min_corr or low_contrast_match
        )
        if not ok:
            failures.append(
                f"col_{c}: overall_mae={metrics['overall_mae']} (max {max_mae}), "
                f"struct_corr={metrics['struct_corr']} (min {min_corr})"
            )
        tiles.append({"col": c, "ok": ok, **metrics})

    return {
        "sheet": str(sheet_path),
        "cols": cols,
        "passed": len(failures) == 0,
        "max_mae_threshold": max_mae,
        "min_corr_threshold": min_corr,
        "worst_mae": max(t["overall_mae"] for t in tiles),
        "worst_corr": min(t["struct_corr"] for t in tiles),
        "failures": failures,
        "tiles": tiles,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify browser-vs-export visual parity on a 2xN comparison sheet.")
    ap.add_argument("sheet", help="Path to 2xN comparison sheet JPG/PNG")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--max-mae", type=float, default=20.0)
    ap.add_argument("--min-corr", type=float, default=0.88)
    args = ap.parse_args()

    report = check_2xN_sheet(
        Path(args.sheet),
        cols=args.cols,
        max_mae=args.max_mae,
        min_corr=args.min_corr,
    )
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
