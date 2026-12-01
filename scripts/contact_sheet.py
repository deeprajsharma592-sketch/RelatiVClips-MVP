#!/usr/bin/env python3
"""One-page contact sheet for every text-animation preset.

Builds a synthetic edit.json (no source video, so the sheet is independent of
any client media), renders it once through the same Hyperframes path the
product uses, and tiles three frames per preset: the entrance, the hold, and the
exit.

    .venv_edit/bin/python scripts/contact_sheet.py
    .venv_edit/bin/python scripts/contact_sheet.py --verify-determinism

Output (gitignored): ``data/renders/contact_sheet.png``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from composer import media  # noqa: E402
from composer.edit_document import build_edit_project  # noqa: E402
from composer.presets import TEXT_PRESETS  # noqa: E402
from composer.render import render  # noqa: E402
from composer.style import load_style  # noqa: E402

SLOT = 1.25
LEAD = 0.12
FRAME_W, FRAME_H = 200, 356
LABEL_W = 130


def _edit(fixtures: dict[str, str]) -> dict:
    presets = list(TEXT_PRESETS)
    duration = round(len(presets) * SLOT + 0.2, 3)
    captions = []
    for index, name in enumerate(presets):
        start = round(index * SLOT + LEAD, 3)
        end = round(start + 0.95, 3)
        captions.append(
            {
                "t0": start,
                "t1": end,
                "words": [
                    {"w": "MAKE", "t0": start, "t1": start + 0.28},
                    {"w": "IT", "t0": start + 0.28, "t1": start + 0.52},
                    {"w": "LOUD", "t0": start + 0.52, "t1": start + 0.82},
                ],
                "emphasis": [2],
                "anim": name,
            }
        )
    return {
        "clip_id": "contact_sheet",
        "fps": 30,
        "size": [1080, 1920],
        "duration": duration,
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "blur_fit",
                "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]}],
            }
        ],
        "captions": captions,
        "fx": [],
        "sfx": [],
    }


def _frame(mp4: Path, ts: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(mp4))
    assert cap.isOpened(), f"cannot open {mp4}"
    cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
    ok, frame = cap.read()
    cap.release()
    assert ok and frame is not None, f"no frame at {ts:.2f}s in {mp4}"
    return cv2.resize(frame, (FRAME_W, FRAME_H), interpolation=cv2.INTER_AREA)


def _labelled(label: str, height: int) -> np.ndarray:
    cell = np.full((height, LABEL_W, 3), 18, dtype=np.uint8)
    cv2.putText(cell, label, (10, height // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (240, 240, 240), 1, cv2.LINE_AA)
    return cell


def build_contact_sheet(edit: dict, style: dict, out_png: Path, workdir: Path) -> Path:
    project = build_edit_project(edit, style, None, out_dir=workdir / "project")
    assert project.ok, project.errors
    mp4 = workdir / "contact_sheet.mp4"
    result = render(project.project_dir, mp4, quality="draft", workers=1)
    assert result.ok, result.error or result.lint_errors

    rows = []
    for index, name in enumerate(TEXT_PRESETS):
        start = index * SLOT + LEAD
        timestamps = (start + 0.03, start + 0.62, start + 0.88)
        frames = [_frame(mp4, ts) for ts in timestamps]
        row = np.hstack([_labelled(name, FRAME_H), *frames])
        rows.append(row)
        cv2.line(row, (0, 0), (row.shape[1], 0), (70, 70, 70), 1)
    sheet = np.vstack(rows)
    header = np.full((48, sheet.shape[1], 3), 10, dtype=np.uint8)
    cv2.putText(
        header,
        "RelatiV text presets - in / hold / out",
        (12, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    sheet = np.vstack([header, sheet])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), sheet)
    return out_png


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "data" / "renders" / "contact_sheet.png"))
    parser.add_argument("--workdir", default=str(ROOT / "data" / "renders" / "contact_sheet_work"))
    parser.add_argument("--verify-determinism", action="store_true")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()

    style = load_style("hormozi")
    edit = _edit({})
    workdir = Path(args.workdir)
    out = build_contact_sheet(edit, style, Path(args.out), workdir)
    print(f"contact sheet: {out}")

    if args.verify_determinism:
        second = workdir / "contact_sheet_2.mp4"
        rendered = render(workdir / "project", second, quality="draft", workers=1)
        assert rendered.ok, rendered.error or rendered.lint_errors
        first = media.decoded_frame_hashes(workdir / "contact_sheet.mp4")
        again = media.decoded_frame_hashes(second)
        same = first.count == again.count and first.digest == again.digest
        print(f"determinism: {'OK' if same else 'FAIL'} ({first.count} frames, {first.digest[:12]})")
        if not same:
            return 2
    print(json.dumps({"presets": list(TEXT_PRESETS), "output": str(out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
