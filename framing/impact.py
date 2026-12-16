"""One opening pulse before captions, with no change to clip or audio time."""

import os


def opening_filters(enabled=True):
    if not enabled or os.getenv("RELATIV_OPENING_IMPACT", "0").lower() in {"off", "false", "0", "no"}:
        return []
    # Mirror a narrow border so the attenuating shake never exposes black edges.
    return [
        "pad=iw+24:ih+24:12:12",
        "fillborders=left=12:right=12:top=12:bottom=12:mode=mirror:enable='lt(t,0.5)'",
        "crop=iw-24:ih-24:x='12+10*sin(54*t)*max(0,1-2*t)':y='12+6*sin(76*t)*max(0,1-2*t)'",
        "fade=t=in:st=0:d=0.5:color=white",
    ]
