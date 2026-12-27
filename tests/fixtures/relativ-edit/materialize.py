"""Generate private local files for the Remotion CLI. No remote assets."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def materialize(output: Path) -> None:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    doc = json.loads(Path(__file__).with_name("edit.json").read_text())
    source = output / "source.mp4"
    proof = output / "proof.mp4"
    for path, duration, pattern in [
        (source, 12, "color=c=0x24405a,drawbox=x=90:y=128:w=180:h=204:c=0xe4b992:t=fill,"
                     "drawbox=x=144:y=282:w=72:h=25:c=0x803d38:t=fill"),
        (proof, 3, "testsrc2"),
    ]:
        base, _, filters = pattern.partition(",")
        base += (":" if "=" in base else "=") + f"s=360x640:r=30:d={duration}"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", base,
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration}",
            "-vf", filters or "null", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(path),
        ], check=True)
    doc["source"]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    props = {"doc": doc, "sourceSrc": str(source), "brollUrls": {"proof": str(proof)}}
    (output / "props.json").write_text(json.dumps(props))
    props["brollUrls"] = {}
    doc["meta"]["style_overrides"]["broll_cutaways"] = []
    (output / "speaker.json").write_text(json.dumps(props))


if __name__ == "__main__":
    materialize(Path(sys.argv[1]))
