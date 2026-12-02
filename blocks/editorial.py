"""Original editorial callout helper: one transcript-derived focal point per beat.

Design references only: huashu-art-motion y2/t3 (MIT), motionmaxxing craft
laws (Apache-2.0). No upstream code, fonts, imagery or runtime is copied.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Mapping, Sequence


def editorial_callouts(captions: Sequence[Mapping[str, Any]], style: Mapping[str, Any], duration: float) -> tuple[str, list[str]]:
    cfg = style.get("callout") or {}
    if not cfg.get("enabled"):
        return "", []
    parts, tweens = [], []
    next_at = 0.0
    colors = cfg.get("colors") or ["#FFE45E", "#38BDF8"]
    # At least 3:1 against the ordinary caption size, never scale it down to fit.
    size = max(float(cfg.get("font_size", 192)), 3 * float(style["font"]["size"]))
    stop = {"I", "A", "The", "This", "That", "You", "We", "It", "My", "And", "But"}
    acronyms = {
        "ai", "api", "gpu", "cpu", "llm", "roi", "arr", "mrr", "kpi", "saas",
        "b2b", "b2c", "usa", "uk", "eu", "gdp", "cpi", "etf", "ceo", "cfo",
        "cto", "ipo", "vc", "vr", "ar", "ml", "sdk",
    }
    domain_terms = {
        "revenue", "profit", "margin", "growth", "market", "capital", "climate",
        "science", "energy", "design", "system", "model", "founder", "startup",
        "creator", "brand", "future", "signal", "metric", "scale",
    }

    def _clean_token(word_obj: Mapping[str, Any]) -> str:
        raw = str(word_obj.get("w", "")).strip()
        return re.sub(r"^[^A-Za-z0-9%$€£+\-]+|[^A-Za-z0-9%+\-]+$", "", raw)

    def _fits_single_line(tok: str) -> bool:
        limit = 8 if re.search(r"\d", tok) else 7
        return 0 < len(tok) <= limit

    for cap in captions:
        words = [w for w in cap.get("words") or [] if isinstance(w, Mapping)]
        cleaned = [(w, _clean_token(w)) for w in words]
        picked: tuple[Mapping[str, Any], str] | None = None
        for w, tok in cleaned:
            if tok and re.search(r"\d", tok) and _fits_single_line(tok):
                picked = (w, tok)
                break
        if picked is None:
            for w, tok in cleaned:
                if tok.lower() in acronyms and _fits_single_line(tok):
                    picked = (w, tok.upper())
                    break
                if re.match(r"^[A-Z][A-Za-z]{1,6}$", tok) and tok not in stop:
                    picked = (w, tok)
                    break
        if picked is None:
            for w, tok in cleaned:
                if tok.lower() in domain_terms and _fits_single_line(tok):
                    picked = (w, tok.upper())
                    break
        if picked is None:
            continue
        word, label = picked
        start = max(0., float(word.get("t0", cap.get("t0", 0))))
        end = min(duration, float(cap.get("t1", start)), start + float(cfg.get("max_duration", 1.8)))
        if start < next_at or end - start < .25 or not _fits_single_line(label):
            continue
        ident = f"editorial-{len(parts)}"
        color = html.escape(str(colors[len(parts) % len(colors)]), quote=True)
        parts.append(
            f'<div id="{ident}" class="clip editorial-callout" data-start="{start:.3f}" data-duration="{end-start:.3f}" '
            f'style="position:absolute;left:4%;right:4%;top:{float(cfg.get("y_pct",44)):.1f}%;text-align:center;">'
            f'<span id="{ident}-in" style="display:inline-block;white-space:nowrap;letter-spacing:-0.02em;'
            f'font-size:{size:.0f}px;line-height:1.05;font-weight:800;color:#111318;background:{color};'
            f'padding:10px 24px;border-radius:18px;font-variant-numeric:tabular-nums;">{html.escape(label)}</span></div>'
        )
        target = json.dumps(f"#{ident}-in")
        incoming = min(.24, (end-start)*.45)
        outgoing = min(.12, (end-start)*.25)
        tweens.extend([
            f'tl.fromTo({target}, {{opacity:0,y:30,scale:1.08}}, {{opacity:1,y:0,scale:1,duration:{incoming:.3f},ease:"power3.out",immediateRender:false}}, {start:.3f});',
            f'tl.to({target}, {{opacity:0,y:-12,duration:{outgoing:.3f},ease:"power2.in"}}, {end-outgoing:.3f});',
        ])
        next_at = max(end, start + max(.25, float(cfg.get("min_gap_sec", 2.5))))
    return "\n".join(parts), tweens
