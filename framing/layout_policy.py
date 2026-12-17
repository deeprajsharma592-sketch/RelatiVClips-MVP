"""Content-aware layout policy for vertical clip rendering.

The policy intentionally stays deterministic.  Visual analysis can recommend a
scene-preserving layout, while explicit product metadata always wins.  This
keeps a four-clip batch visually varied without allowing the renderer to flip
layouts unpredictably inside an individual clip.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import random
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import cv2
import numpy as np


CONTEXT_HINTS = {
    "gaming", "gameplay", "game", "esports", "irl", "stream", "streamer",
    "sports", "tutorial", "screen", "screencast", "presentation", "education",
    "motion_graphics", "motion", "graphics", "animation", "broll", "b_roll",
    "reaction", "explainer", "video_essay", "review",
}
CONVERSATION_HINTS = {"podcast", "interview", "conversation", "panel"}


@dataclass(frozen=True)
class ContextSignals:
    landscape: bool
    sampled_frames: int
    edge_density: float
    scene_change: float
    face_count: int
    face_coverage: float
    same_subject_in_scene: bool = False
    distinct_identities_count: int = 1
    coexistence_fraction: float = 0.0


@dataclass(frozen=True)
class LayoutDecision:
    mode: str
    context_position: str
    reason: str
    signals: Dict[str, Any]


def batch_context_position(clip_index: int, seed: str = "relativ") -> str:
    """Return a stable, shuffled 2-up/2-down order for each four-clip batch.

    The task seed makes batches look varied while remaining reproducible during
    retries. Every full group still contains two context-top and two
    context-bottom renders.
    """
    index = max(1, int(clip_index)) - 1
    group, slot = divmod(index, 4)
    digest = hashlib.blake2b(f"{seed}:{group}".encode(), digest_size=8).digest()
    rng = random.Random(int.from_bytes(digest, "big"))
    positions = ["top", "top", "bottom", "bottom"]
    rng.shuffle(positions)
    return positions[slot]


def _normalise_hint(content_hint: Optional[str]) -> str:
    return str(content_hint or "").strip().lower().replace("-", "_")


class LayoutSamples:
    """Save only the exact thumbnails needed later, during the tracking pass."""

    def __init__(self, shots, total, fps):
        from .inset_detector import sample_indices

        self.context = set(np.linspace(0, total - 1, min(9, total), dtype=int))
        self.inset = set()
        for shot in shots:
            self.inset.update(sample_indices(total, fps, shot["start_s"], shot["end_s"], 4))
        self.frames = {}
        self.remaining = 16 * 1024 * 1024

    def wanted(self, index):
        return self.remaining > 0 and (index in self.context or index in self.inset)

    def capture(self, index, frame):
        height = max(1, int(320 * frame.shape[0] / frame.shape[1]))
        for kind, indices, h, interpolation in (
            ("context", self.context, height, cv2.INTER_LINEAR),
            ("inset", self.inset, max(64, round(320 * frame.shape[0] / frame.shape[1])), cv2.INTER_AREA),
        ):
            size = 320 * h * 3
            if index in indices and size <= self.remaining:
                self.frames[index, kind] = cv2.resize(frame, (320, h), interpolation=interpolation)
                self.remaining -= size

    def get(self, index, kind):
        return self.frames.get((index, kind))


def analyze_visual_context(
    video_path: str | Path,
    tracks: Iterable[Dict[str, Any]],
    sample_count: int = 9,
    samples=None,
) -> ContextSignals:
    """Estimate whether losing the landscape canvas would lose information.

    Edge density catches slides, UI, HUDs and large graphic/text layouts. Scene
    change catches active IRL/game footage. Face coverage keeps a normal talking
    head in the simpler portrait crop when it already dominates the frame.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return ContextSignals(False, 0, 0.0, 0.0, 0, 0.0)

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    frame_count = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
    positions = np.linspace(0, frame_count - 1, min(sample_count, frame_count), dtype=int)
    edges = []
    changes = []
    previous = None
    sampled = 0
    for position in positions:
        small = samples.get(position, "context") if samples else None
        if small is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            small = cv2.resize(frame, (320, max(1, int(320 * height / max(1, width)))))
        sampled += 1
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        edge_map = cv2.Canny(gray, 80, 180)
        edges.append(float(np.mean(edge_map > 0)))
        if previous is not None:
            changes.append(float(np.mean(cv2.absdiff(gray, previous))) / 255.0)
        previous = gray
    cap_fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()

    track_list = list(tracks)
    face_areas = []
    identity_ids = set()
    for track in track_list:
        ident = track.get("identity_id")
        if ident is not None:
            identity_ids.add(ident)
        for sample in track.get("samples", []):
            box = sample.get("box") or []
            if len(box) >= 4 and width > 0 and height > 0:
                face_areas.append(float(box[2] * box[3]) / float(width * height))

    # For context mode: estimate whether the tracked face would be visibly
    # duplicated inside the scene panel. The scene panel always contains the
    # tracked face's pixels (same source frame), so the question is whether it
    # is PROMINENT: a talking head filling 5%+ of the frame duplicates itself
    # offensively, while a small gameplay facecam overlay (< 5%) is a normal
    # stream layout, not a defect.
    same_subject = (float(np.median(face_areas)) if face_areas else 0.0) >= 0.05

    distinct_ids = len(identity_ids) if identity_ids else len({t.get("panel_label") for t in track_list if t.get("panel_label")})

    fps = float(cap_fps) if cap_fps > 0 else 30.0
    # Count simultaneous labeled tracks, not identities accumulated across cuts.
    intervals = {label: [(float(t.get("start_s", 0)), float(t.get("end_s", 0))) for t in track_list if t.get("panel_label") == label] for label in ("P1", "P2")}
    duration = frame_count / fps
    points = np.linspace(0, duration, min(frame_count, 1000), endpoint=False)
    coexistence = sum(all(any(a <= t <= b for a, b in intervals[label]) for label in ("P1", "P2")) for t in points) / max(1, len(points))

    return ContextSignals(
        landscape=width > height * 1.15,
        sampled_frames=sampled,
        edge_density=round(float(np.mean(edges)) if edges else 0.0, 4),
        scene_change=round(float(np.mean(changes)) if changes else 0.0, 4),
        face_count=len({t.get("panel_label") for t in track_list if t.get("panel_label")}),
        face_coverage=round(float(np.median(face_areas)) if face_areas else 0.0, 4),
        same_subject_in_scene=same_subject,
        distinct_identities_count=distinct_ids,
        coexistence_fraction=coexistence,
    )


def conversation_possible(face_count: int, distinct_identities_count: int, coexistence_fraction: float) -> bool:
    """The critic and planner must agree on whether a stack can be requested."""
    return face_count >= 2 and distinct_identities_count >= 2 and coexistence_fraction >= 0.30


def choose_layout(
    requested_mode: str,
    context_position: str,
    content_hint: Optional[str],
    signals: ContextSignals,
) -> LayoutDecision:
    """Coarse content hint.

    The per-shot planner combines host geometry and screen evidence. The
    clip-wide recommendation supplies placement and diagnostic context.
    """
    requested = str(requested_mode or "auto").strip().lower()
    if requested in {"single", "single_subject", "single-subject"}:
        requested = "portrait"
    position = "bottom" if str(context_position).lower() == "bottom" else "top"
    hint = _normalise_hint(content_hint)
    signal_dict = asdict(signals)

    if requested == "conversation" and not conversation_possible(
        signals.face_count, signals.distinct_identities_count, signals.coexistence_fraction
    ):
        return LayoutDecision("portrait", position, "insufficient simultaneous distinct subjects", signal_dict)
    if requested in {"portrait", "context", "conversation", "fit"}:
        return LayoutDecision(requested, position, "explicit layout request", signal_dict)

    # 1. Explicit conversation hint with 2+ faces -> require distinct identities
    if any(token in hint for token in CONVERSATION_HINTS) and signals.face_count >= 2:
        if signals.distinct_identities_count >= 2 and signals.coexistence_fraction >= 0.30:
            return LayoutDecision("conversation", position, f"two-person conversation (distinct_identities={signals.distinct_identities_count})", signal_dict)
        else:
            return LayoutDecision("portrait", position, f"single-subject portrait crop (same identity tracks, distinct_identities={signals.distinct_identities_count})", signal_dict)

    # 2. Content explicitly flagged as context (gaming, gameplay, motion graphics, tutorial, slides)
    #    When at least 1 face is present in landscape:
    #    If same_subject_in_scene is True, stacking full scene with tracked face duplicates the person!
    #    Fallback to portrait (or fit if face_count == 0).
    if any(token in hint for token in CONTEXT_HINTS) and signals.landscape and signals.face_count >= 1:
        if signals.same_subject_in_scene:
            return LayoutDecision("portrait", position, f"single-subject portrait crop (same subject in scene, avoiding duplicate stack, hint={hint})", signal_dict)
        return LayoutDecision("context", position, f"content hint: {hint}", signal_dict)

    # 3. Multi-person conversation / podcast (2+ distinct tracked faces in landscape)
    if signals.landscape and signals.face_count >= 2:
        if signals.distinct_identities_count >= 2 and signals.coexistence_fraction >= 0.30:
            return LayoutDecision("conversation", position, f"two-person conversation (distinct_identities={signals.distinct_identities_count})", signal_dict)
        else:
            return LayoutDecision("portrait", position, f"single-subject portrait crop (same identity tracks, distinct_identities={signals.distinct_identities_count})", signal_dict)

    # 4. Zero faces detected in landscape (gameplay, screencast, b-roll, demo) -> fullframe fit/blur
    if signals.landscape and signals.face_count == 0:
        return LayoutDecision("fit", position, "no face detected — preserving fullframe with blur backdrop", signal_dict)

    # 5. UI/motion-graphics/text-heavy frames tend to exceed ~8% Canny edge coverage.
    #    Fast IRL or gameplay footage produces a larger inter-sample luminance delta.
    #    Tightened context mode: require face_coverage < 0.05 (small face in a larger scene, not < 0.14).
    #    Also ensure same_subject_in_scene is False so we never duplicate the person.
    context_rich = signals.edge_density >= 0.08 or signals.scene_change >= 0.095
    face_is_small_in_scene = 0 < signals.face_coverage < 0.05
    if signals.landscape and signals.face_count == 1 and context_rich and face_is_small_in_scene:
        if not signals.same_subject_in_scene:
            return LayoutDecision("context", position, f"visual context would be lost by portrait crop (coverage={signals.face_coverage})", signal_dict)
        else:
            return LayoutDecision("portrait", position, f"single-subject portrait crop (same subject in scene, avoiding duplicate stack, coverage={signals.face_coverage})", signal_dict)

    return LayoutDecision("portrait", position, f"single-subject portrait crop (face_count={signals.face_count}, coverage={signals.face_coverage})", signal_dict)



def shot_context(video_path, shots, tracks, mode="auto", hint=None, samples=None):
    """Sample each cut independently so a brief screen share survives a host close-up."""
    from .inset_detector import analyze_shots

    explicit = mode == "context" or (mode == "auto" and any(
        token in _normalise_hint(hint) for token in ("gaming", "gameplay", "reaction", "screen", "esports", "reacts", "tutorial")
    ))
    shots = list(shots)
    by_shot = analyze_shots(video_path, shots, tracks, samples) if samples else analyze_shots(video_path, shots, tracks)
    for shot in shots:
        sid = shot.get("shot_id", 0)
        data = by_shot.get(sid, {})
        # Preserve only the affected cut. Explicit layout choices still win.
        data["preserve_collage"] = mode == "auto" and bool(data.get("preserve_collage"))
        preserve_scene = any(token in _normalise_hint(hint) for token in
                             ("cinematic", "movie", "drama", "landscape", "product", "demonstration"))
        data.update(mode=mode, context=explicit, analyze_hosts=True, preserve_scene=preserve_scene,
                    product_demo=any(k in _normalise_hint(hint) for k in ("product", "demonstration")))
        by_shot[sid] = data
    return {"by_shot": by_shot}
