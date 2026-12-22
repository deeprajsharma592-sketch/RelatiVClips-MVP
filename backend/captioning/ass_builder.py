from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .hinglish import convert_words_to_hinglish
from .placement import choose_layout
from .registry import FONT_DIR, merge_style

STOPWORDS = {"a", "an", "the", "and", "or", "but", "is", "are", "to", "of", "in", "on", "for", "with", "hai", "ye", "yeh", "ka", "ki", "ko", "se", "ne", "mein", "toh", "aur", "bhi", "woh"}
SIGNALS = re.compile(r"\[(?:PAUSE|SILENCE|MUSIC|LAUGH|APPLAUSE|CHAT_SPIKE|LOUD)\]", re.I)
TITLE_STYLE = "Title"
TITLE_START_S = 0.15
TITLE_END_S = 4.5
TITLE_MAX_WIDTH = 900
TITLE_SIZE = 82
TITLE_MIN_SIZE = 44
TITLE_Y = 190
TITLE_COLOR = "#FFD60A"


def _clean(value: object) -> str:
    return re.sub(r"\s+", " ", SIGNALS.sub("", str(value or ""))).strip()


def _escape(value: str) -> str:
    return value.replace("\\", "／").replace("{", "（").replace("}", "）").replace("\n", r"\N")


def _ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    total = int(round(seconds * 100))
    return f"{total // 360000}:{(total // 6000) % 60:02d}:{(total // 100) % 60:02d}.{total % 100:02d}"


def _ass_color(hex_color: str, alpha: str = "00") -> str:
    value = hex_color.lstrip("#").upper().ljust(6, "0")[:6]
    return f"&H{alpha}{value[4:6]}{value[2:4]}{value[0:2]}"


def normalize_words(clip: dict, target_language: str | None = None) -> list[dict[str, Any]]:
    start, end = float(clip.get("start", 0)), float(clip.get("end", 30))
    duration = max(0.5, end - start)
    supplied = clip.get("words") or (clip.get("edit") or {}).get("words")
    result = []
    if supplied:
        # Word payloads come from two pipelines: Whisper/source transcripts use
        # absolute video timestamps, while editor/remake payloads are already
        # clip-relative. Detect the former instead of blindly treating every
        # value as relative (which delayed captions by the source clip start).
        supplied_starts = [float(w.get("start", 0)) for w in supplied]
        supplied_ends = [float(w.get("end", w.get("start", 0))) for w in supplied]
        absolute_timeline = False if clip.get("caption_words_relative") else bool(
            start > 0.5
            and supplied_starts
            and (
                max(supplied_ends) > duration + 0.75
                or sum(start - 0.75 <= value <= end + 0.75 for value in supplied_starts)
                >= max(1, len(supplied_starts) // 2)
            )
        )
        offset = start if absolute_timeline else 0.0
        for word in supplied:
            text = _clean(word.get("w") or word.get("word"))
            if text:
                word_start = float(word.get("start", 0)) - offset
                word_end = float(word.get("end", word_start + offset + 0.3)) - offset
                if word_end <= 0 or word_start >= duration:
                    continue
                result.append({"w": text, "start": max(0.0, word_start), "end": min(duration, max(word_start + 0.04, word_end)), "emph": int(word.get("emph", 0))})
        sorted_res = sorted(result, key=lambda item: item["start"])
        lang = (target_language or (clip.get("style") or {}).get("overrides", {}).get("language") or "").strip().lower()
        return convert_words_to_hinglish(sorted_res) if lang in ("", "hinglish") else sorted_res
    for segment in (clip.get("transcript") or {}).get("segments", []):
        words = segment.get("words") or []
        if words:
            for word in words:
                w_start, w_end = float(word.get("start", 0)), float(word.get("end", 0.3))
                if w_end <= start or w_start >= end:
                    continue
                text = _clean(word.get("word"))
                if text:
                    emph = 2 if re.search(r"(?:[$₹]\d|\d+%?)", text) else (1 if text.isupper() and len(text) > 2 else 0)
                    result.append({"w": text, "start": max(0.0, w_start - start), "end": min(duration, w_end - start), "emph": emph})
        else:
            text_words = _clean(segment.get("text")).split()
            s, e = max(start, float(segment.get("start", start))), min(end, float(segment.get("end", end)))
            weights = [max(2, len(t)) for t in text_words]
            total_w = max(1, sum(weights))
            seg_dur = max(0.12 * len(text_words), e - s)
            cursor_t = s - start
            for text, w in zip(text_words, weights):
                wdur = seg_dur * (w / total_w)
                result.append({"w": text, "start": cursor_t, "end": cursor_t + wdur, "emph": 0})
                cursor_t += wdur
    if not result:
        fallback = _clean(clip.get("caption") or clip.get("viral_title")).split()
        step = min(0.45, max(0.22, (duration - 0.4) / max(1, len(fallback))))
        for index, text in enumerate(fallback):
            word_start = 0.2 + index * step
            if word_start >= duration:
                break
            result.append({"w": text, "start": word_start, "end": min(duration, word_start + step), "emph": 0})
    sorted_res = sorted(result, key=lambda item: item["start"])
    lang = (target_language or (clip.get("style") or {}).get("overrides", {}).get("language") or "").strip().lower()
    return convert_words_to_hinglish(sorted_res) if lang in ("", "hinglish") else sorted_res


def _groups(words: list[dict], style: dict) -> list[dict]:
    groups, current = [], []
    max_words, max_chars = int(style["max_words_per_group"]), int(style["max_chars_per_line"])
    for word in words:
        pause = word["start"] - current[-1]["end"] if current else 0
        projected = len(" ".join(w["w"] for w in current + [word]))
        if current and (len(current) >= max_words or pause > 0.35 or projected > max_chars * int(style["lines_max"]) or re.search(r"[.!?]$", current[-1]["w"])):
            groups.append({"start": current[0]["start"], "end": current[-1]["end"] + 0.15, "words": current})
            current = []
        current.append(word)
    if current:
        groups.append({"start": current[0]["start"], "end": current[-1]["end"] + 0.15, "words": current})
    return groups


def _font_width(text: str, font_path: Path, size: int) -> float:
    try:
        from PIL import ImageFont
        font = ImageFont.truetype(str(font_path), size=size)
        return float(font.getlength(text))
    except Exception:
        return len(text) * size * 0.57


def _fit_lines(group: dict, style: dict) -> tuple[list[list[dict]], int, tuple[int, int]]:
    size = int(style["sizes"]["normal"])
    font_path = FONT_DIR / style["font"]["file"]
    lines: list[list[dict]] = [[]]
    for word in group["words"]:
        candidate = " ".join(w["w"] for w in lines[-1] + [word])
        if lines[-1] and _font_width(candidate, font_path, size) > 920 and len(lines) < int(style["lines_max"]):
            lines.append([])
        lines[-1].append(word)
    longest = max((_font_width(" ".join(w["w"] for w in line), font_path, size) for line in lines), default=1)
    while longest > 920 and size > int(style["sizes"]["normal"] * 0.70):
        size = int(size * 0.96)
        longest = max(_font_width(" ".join(w["w"] for w in line), font_path, size) for line in lines)
    return lines, size, (int(min(920, longest)), int(len(lines) * size * 1.18))


def _title_text(clip: dict) -> str:
    """Return the clip's headline text, cleaned for a bold on-screen title card."""
    if clip.get("title_overlay") is False:
        return ""
    raw = clip.get("title_overlay_text") or clip.get("viral_title") or clip.get("title") or ""
    text = SIGNALS.sub(" ", str(raw))
    # LLM titles occasionally leave empty bracket artifacts like "[ ]".
    text = re.sub(r"\[\s*\]|\(\s*\)", " ", text)
    text = re.sub(r"[*_`]+", "", text).strip().strip("\"'“”‘’")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([:;,.!?])", r"\1", text)
    return text.upper()


def _title_font(style: dict, text: str) -> tuple[str, Path]:
    if re.search(r"[\u0900-\u097F]", text):
        return "Noto Sans Devanagari Bold", FONT_DIR / "NotoSansDevanagari-Bold.ttf"
    return str(style["font"]["family"]), FONT_DIR / style["font"]["file"]


def _ellipsize(line: str, font_path: Path, size: int, max_width: int) -> str:
    if _font_width(line, font_path, size) <= max_width:
        return line
    trimmed = line
    while len(trimmed) > 1 and _font_width(trimmed + "…", font_path, size) > max_width:
        trimmed = trimmed[:-1]
    return trimmed.rstrip() + "…"


def _fit_title(text: str, style: dict) -> tuple[list[str], int, str]:
    """Fit the title to at most two bold lines inside the vertical safe width."""
    family, font_path = _title_font(style, text)
    words = text.split()
    if not words:
        return [], 0, family
    for size in range(TITLE_SIZE, TITLE_MIN_SIZE - 1, -4):
        full = " ".join(words)
        if _font_width(full, font_path, size) <= TITLE_MAX_WIDTH:
            return [full], size, family
        if len(words) > 1:
            best: tuple[float, list[str]] | None = None
            for split in range(1, len(words)):
                left = " ".join(words[:split])
                right = " ".join(words[split:])
                left_width = _font_width(left, font_path, size)
                right_width = _font_width(right, font_path, size)
                if left_width <= TITLE_MAX_WIDTH and right_width <= TITLE_MAX_WIDTH:
                    score = max(left_width, right_width)
                    if best is None or score < best[0]:
                        best = (score, [left, right])
            if best is not None:
                return best[1], size, family
    # Extreme edge case: still too wide at the minimum size. Keep two lines.
    mid = max(1, len(words) // 2)
    raw_lines = [" ".join(words[:mid]), " ".join(words[mid:])] if len(words) > 1 else [words[0]]
    lines = [_ellipsize(line, font_path, TITLE_MIN_SIZE, TITLE_MAX_WIDTH) for line in raw_lines if line]
    return lines, TITLE_MIN_SIZE, family


def build_ass(clip: dict, output_path: Path, style_payload: object = None) -> dict:
    style_payload = style_payload or clip.get("style") or {"preset": clip.get("caption_font")}
    style = merge_style(style_payload)
    words = normalize_words(clip, target_language=style.get("language"))
    if not words:
        return {"path": None, "groups": [], "layout": []}
    if style["case"] == "upper":
        for word in words: word["w"] = word["w"].upper()
    groups = _groups(words, style)
    fitted = []
    for group in groups:
        lines, size, block = _fit_lines(group, style)
        group.update({"lines": lines, "font_size": size, "block_size": block})
        fitted.append(group)
    position_mode = ((style_payload or {}).get("overrides") or {}).get("position_mode", "auto") if isinstance(style_payload, dict) else "auto"
    if position_mode == "auto":
        layout = choose_layout(fitted, clip.get("subject_track"), style["id"])
    else:
        y = int(style["position"]["y_percent"] * 1920)
        layout = [{"group_id": i, "slot": position_mode, "x": int(style["position"].get("x", 540)), "y": y, "scale": 1.0, "face_overlap": 0} for i in range(len(fitted))]
    primary, accent, accent2 = (_ass_color(style["colors"][key]) for key in ("primary", "accent", "accent2"))
    outline, shadow = _ass_color(style["colors"]["outline"]), _ass_color(style["colors"]["shadow"], "80")
    title_text = _title_text(clip)
    title_lines, title_size, title_family = _fit_title(title_text, style) if title_text else ([], 0, "")
    title_style = ""
    if title_lines:
        title_primary = _ass_color(TITLE_COLOR)
        title_style = (
            f"Style: {TITLE_STYLE},{title_family},{title_size},{title_primary},{title_primary},"
            f"{outline},{shadow},0,0,0,0,100,100,0,0,1,9,4,8,40,40,150,1\n"
        )
    header = f"""[Script Info]\nTitle: RelatiV Captions\nScriptType: v4.00+\nWrapStyle: 2\nPlayResX: 1080\nPlayResY: 1920\nScaledBorderAndShadow: yes\nYCbCr Matrix: TV.709\n\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: Default,{style['font']['family']},{style['sizes']['normal']},{primary},{primary},{outline},{shadow},0,0,0,0,100,100,{style['letter_spacing']},0,1,{style['outline_px']},{style['shadow_px']},5,0,0,0,1\n{title_style}\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    events = []
    if title_lines:
        start = float(clip.get("start", 0))
        end = float(clip.get("end", 30))
        title_end = min(TITLE_END_S, max(0.5, end - start))
        if title_end > TITLE_START_S + 0.05:
            title_body = r"\N".join(_escape(line) for line in title_lines)
            if title_family != style["font"]["family"]:
                title_body = r"{\fn" + _escape(title_family) + "}" + title_body
            title_prefix = (
                rf"{{\an8\pos(540,{TITLE_Y})\fad(180,320)\fs{title_size}"
                r"\fscx92\fscy92\t(0,160,\fscx104\fscy104)\t(160,240,\fscx100\fscy100)}"
            )
            events.append(
                f"Dialogue: 1,{_ts(TITLE_START_S)},{_ts(title_end)},{TITLE_STYLE},,0,0,0,,{title_prefix}{title_body}"
            )
    for index, group in enumerate(fitted):
        pos = layout[index]
        flat = group["words"]
        next_group_start = (
            fitted[index + 1]["words"][0]["start"]
            if index + 1 < len(fitted) and fitted[index + 1].get("words")
            else None
        )
        boundaries = [max(flat[i]["start"], flat[i - 1]["start"] if i else 0.0) for i in range(len(flat))]
        tail_end = max(group["end"], boundaries[-1] + 0.08)
        if next_group_start is not None:
            tail_end = min(tail_end, next_group_start)
        boundaries.append(max(boundaries[-1], tail_end))
        for active, word in enumerate(flat):
            ev_start = boundaries[active]
            ev_end = boundaries[active + 1]
            if next_group_start is not None:
                ev_end = min(ev_end, next_group_start)
            if ev_end <= ev_start + 0.01:
                continue
            rendered_lines = []
            cursor = 0
            for line in group["lines"]:
                rendered = []
                for item in line:
                    text = _escape(item["w"])
                    color = accent if cursor == active else (accent2 if item.get("emph", 0) else primary)
                    deva = r"{\fnNoto Sans Devanagari Bold}" if re.search(r"[\u0900-\u097F]", text) else ""
                    reset = r"{\fn}" if deva else ""
                    if style["id"] == "stack":
                        factor = 1.7 if item.get("emph") == 2 else (0.55 if item["w"].lower().strip(".,!?") in STOPWORDS else 1.0)
                        rendered.append(r"{\fs" + str(int(group["font_size"] * factor)) + r"\c" + color + "}" + deva + text + reset)
                    else:
                        rendered.append(r"{\fs" + str(group["font_size"]) + r"\c" + color + "}" + deva + text + reset)
                    cursor += 1
                rendered_lines.append(" ".join(rendered))
            prefix = rf"{{\an5\pos({int(pos['x'])},{int(pos['y'])})}}"
            if active == 0:
                anim = style.get("animation", {})
                if anim.get("type") == "motion_pop":
                    blur_val = style.get("blur", 1)
                    prefix = rf"{{\an5\pos({int(pos['x'])},{int(pos['y'])})\fscx88\fscy88\blur3.5\t(0,70,\fscx106\fscy106\blur1.8)\t(70,130,\fscx100\fscy100\blur{blur_val})}}"
                else:
                    prefix = rf"{{\an5\pos({int(pos['x'])},{int(pos['y'])})\fscx82\fscy82\t(0,90,\fscx108\fscy108)\t(90,160,\fscx100\fscy100)}}"
            events.append(f"Dialogue: 0,{_ts(ev_start)},{_ts(ev_end)},Default,,0,0,0,,{prefix}" + r"\N".join(rendered_lines))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return {"path": str(output_path), "groups": fitted, "layout": layout, "words": words, "style": style}
