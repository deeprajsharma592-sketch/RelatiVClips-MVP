"""Final audio mixing for premium cues. Video stream is copied unchanged."""
from pathlib import Path
import json
import logging
import subprocess
from composer import media
log = logging.getLogger(__name__)

def mix_premium_audio(project, video):
    manifest = Path(project)/"premium-audio.json"
    if not manifest.is_file():
        return []
    data = json.loads(manifest.read_text())
    cues, warnings = [], []
    for cue in data.get("cues", []):
        path = Path(project)/cue["file"]
        if not path.is_file():
            warnings.append(f"Missing premium SFX {cue['file']}; visual retained")
        else:
            cues.append((cue, path))
    if not cues:
        return warnings
    has_dialogue = media.has_audio(video)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video)]
    for _, path in cues:
        cmd += ["-i", str(path)]
    filters=[]
    duration=float(data["duration"])
    ducks=[f"between(t,{c['t']:.9f},{c['t']+c['duration']:.9f})" for c,_ in cues if c.get("duck")]
    duck_expr="+".join(ducks) or "0"
    if has_dialogue:
        filters += ["[0:a]aresample=48000,asplit=2[speech][key]",
                    f"[speech]volume='if(gt({duck_expr},0),0.707945784,1)':eval=frame[dialogue]"]
    else:
        filters += [f"anullsrc=r=48000:cl=stereo,atrim=duration={duration}[dialogue]"]
    for i,(cue,_) in enumerate(cues,1):
        samples=round(cue['t']*48000)
        d=float(cue['duration'])
        # Normalize the asset; the sidechain below reduces cues during speech.
        filters.append(f"[{i}:a]loudnorm=I=-16:TP=-2:LRA=7,aresample=48000,atrim=duration={d:.9f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0,d-.04):.9f}:d=0.04,adelay={samples}S:all=1[s{i}]")
    sources="".join(f"[s{i}]" for i in range(1,len(cues)+1))
    filters.append(f"{sources}amix=inputs={len(cues)}:normalize=0:dropout_transition=0[sfx]")
    if has_dialogue:
        filters.append("[sfx][key]sidechaincompress=threshold=0.025:ratio=8:attack=5:release=100[quiet_sfx]")
        sfx="quiet_sfx"
    else:
        sfx="sfx"
    filters.append(f"[dialogue][{sfx}]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1[aout]")
    output=Path(video).with_name(Path(video).stem+".premium-mix.mp4")
    cmd += ["-filter_complex",";".join(filters),"-map","0:v:0","-map","[aout]","-c:v","copy","-c:a","aac","-b:a","192k","-t",str(duration),"-movflags","+faststart",str(output)]
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
    if result.returncode:
        raise RuntimeError("Premium audio mix failed: " + result.stderr[-1800:])
    output.replace(video)
    for warning in warnings:
        log.warning(warning)
    return warnings
