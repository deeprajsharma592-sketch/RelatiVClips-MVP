"""Compile the validated premium plan; no editorial choices are made here."""
from pathlib import Path
import json
import math
import shutil
from schemas.premium_effects import normalize_plan, document_words, layer_frames
ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "blocks/premium_registry.json").read_text())
CSS = """
#premium-camera {position:absolute;inset:0;transform-origin:50% 50%;}
#premium-effects {position:absolute;inset:0;z-index:22;pointer-events:none;mix-blend-mode:screen;}
.premium-flash,.premium-flash-fill,.premium-color,.premium-color-fill {position:absolute;inset:0;pointer-events:none;}
.premium-flash-fill {background:#fff;opacity:0;}
.premium-color-fill {opacity:0;}
.premium-green {background:radial-gradient(ellipse at center,rgba(25,220,90,.72) 25%,rgba(4,70,24,.95) 100%);}
.premium-red {background:radial-gradient(ellipse at center,rgba(240,40,45,.72) 25%,rgba(85,4,12,.95) 100%);}
"""

def compile_effects(edit, project, duration, fps, enabled):
    plan, warnings = normalize_plan({"opening": edit.get("opening", {"type":"none","reason":""}),
                                     "color_layers": edit.get("color_layers", [])},
                                    duration=duration, fps=fps, words=document_words(edit), enabled=enabled)
    html, js, cues, moments = [], [], [], []
    opening = plan["opening"]["type"]
    if opening != "none":
        entry = REGISTRY["opening"][opening]
        d = min(duration, entry["duration"])
        html.append(f'<div id="opening-flash" class="clip premium-flash" data-start="0" data-duration="{d!r}"><div id="opening-fill" class="premium-flash-fill"></div></div>')
        js.append(f'RelativOpening.animate(tl,document.getElementById("premium-camera"),document.getElementById("opening-fill"),{{start:0,type:{json.dumps(opening)}}});')
        cues.append({"t":0,"duration":d,"file":entry["sfx"],"duck":False})
    for i, layer in enumerate(plan["color_layers"]):
        start = math.floor(layer["t"]*fps+.5)/fps
        d = layer_frames(fps)/fps
        color = layer["color"]
        html.append(f'<div id="color-{i}" class="clip premium-color" data-start="{start!r}" data-duration="{d!r}" data-frame-count="{layer_frames(fps)}"><div id="color-fill-{i}" class="premium-color-fill premium-{color}"></div></div>')
        js.append(f'RelativColorLayer.animate(tl,document.getElementById("color-fill-{i}"),{{start:{start!r},fps:{fps}}});')
        cues.append({"t":start,"duration":d,"file":REGISTRY["color_layers"][color]["sfx"],"duck":True})
        moments.append({**layer,"render_start":start,"frames":layer_frames(fps),"duration":d})
    installed=[]
    for cue in cues:
        src=ROOT / "assets/sfx" / cue["file"]
        if not src.is_file():
            warnings.append(f"Missing premium SFX: {cue['file']}; visual retained")
            continue
        dest=Path(project)/"assets/sfx"/cue["file"]
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dest)
        installed.append({**cue,"file":dest.relative_to(project).as_posix()})
    (Path(project)/"premium-audio.json").write_text(json.dumps({"cues":installed,"duration":duration},indent=2))
    scripts='\n'.join((ROOT / f"blocks/{name}/anim.js").read_text() for name in ("opening","color_layer"))
    return {"html":"\n".join(html),"js":js,"scripts":scripts,"warnings":warnings,"plan":plan,"moments":moments}
