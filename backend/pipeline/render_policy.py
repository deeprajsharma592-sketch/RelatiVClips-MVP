"""Launch policy shared by automatic clips and approved Studio exports.

One engine switch (``EDIT_RENDER_ENGINE``) drives both the product renderer and
the final edit render:

* ``remotion``    - render the shared edit document with the Remotion CLI.
* ``hyperframes`` - render it with the pinned HyperFrames CLI (previous default).
* ``ffmpeg``      - skip the motion document and encode the framed window.

When the switch is unset the launch policy keeps the historical behaviour: in
production the motion layer is off (``ffmpeg``), everywhere else HyperFrames is
used unless ``HYPERFRAMES_ENABLED`` disables it. Remotion is never picked
implicitly in production; an operator has to name the engine explicitly because
the image needs Node 22, the built bundle and Chromium.
"""

from __future__ import annotations

import os
from typing import Any, Mapping

EDIT_RENDER_ENGINES: tuple[str, ...] = ("remotion", "hyperframes", "ffmpeg")

_FALSE = {"0", "false", "no", "off", ""}
_PRODUCTION = {"prod", "production"}


def is_production() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() in _PRODUCTION


def clip_edited(clip: Mapping[str, Any] | None) -> bool:
    """True when the clip carries a rendered motion layer (any engine)."""
    if not isinstance(clip, Mapping):
        return False
    return clip.get("hyperframes_rendered") is True or clip.get("remotion_rendered") is True


def hyperframes_enabled() -> bool:
    if is_production():
        return False
    return os.getenv("HYPERFRAMES_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def _requested_engine() -> str:
    return os.getenv("EDIT_RENDER_ENGINE", "").strip().lower()


def edit_render_engine() -> str:
    """Resolve the effective edit-render engine.

    An explicit, recognised ``EDIT_RENDER_ENGINE`` always wins, including in
    production. Unset/unknown values fall back to the launch default:
    HyperFrames where it is enabled, otherwise ffmpeg.
    """
    requested = _requested_engine()
    if requested in EDIT_RENDER_ENGINES:
        return requested
    return "hyperframes" if hyperframes_enabled() else "ffmpeg"


def remotion_enabled(has_brief: bool = False) -> bool:
    """Whether a Remotion render may run.

    ``has_brief`` is true when the clip carries the Edit workspace direction
    (including b-roll cutaways). With an explicit ``remotion`` engine every clip
    is eligible. In auto mode only briefed clips opt in, and never in production,
    so existing automatic clips keep their current renderer.
    """
    requested = _requested_engine()
    if requested == "remotion":
        return True
    if requested in {"hyperframes", "ffmpeg"}:
        return False
    if not has_brief:
        return False
    if is_production():
        return False
    return os.getenv("REMOTION_ENABLED", "true").strip().lower() not in _FALSE


__all__ = [
    "EDIT_RENDER_ENGINES",
    "clip_edited",
    "edit_render_engine",
    "hyperframes_enabled",
    "is_production",
    "remotion_enabled",
]
