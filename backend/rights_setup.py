"""Prepare the YAMNet model or build a small, operator-managed reference file."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

from .pipeline.rights_media import MODEL, MODEL_SHA256, decode, duration, fingerprints

# Apache-2.0 ONNX conversion of Google YAMNet. Fixed revision and checksum.
URL = ("https://huggingface.co/zeropointnine/yamnet-onnx/resolve/"
       "ac2ca3bd45d12ec1f19f1144205ea529b4e9dedf/yamnet.onnx")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", type=Path, nargs="+", help="Authorised local excerpts, up to 180s each")
    parser.add_argument("--allow-offline", action="store_true",
                        help="Permit an offline build with all checked jobs held for review")
    args = parser.parse_args()
    if args.references:
        if len(args.references) > 100:
            parser.error("Maximum 100 references")
        items = []
        for path in args.references:
            path = path.resolve(strict=True)
            length = duration(path)
            if not 2 <= length <= 180:
                parser.error("Reference excerpts must be between 2 and 180 seconds")
            items.append(fingerprints(decode(path, 0, length, audio=True),
                                      decode(path, 0, length, audio=False)))
        print(json.dumps(items))
        return
    if MODEL.is_file() and hashlib.sha256(MODEL.read_bytes()).hexdigest() == MODEL_SHA256:
        return
    try:
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read(20_000_000)
    except OSError:
        if not args.allow_offline:
            raise
        print("WARNING: YAMNet unavailable. Checked clips will require review.", file=sys.stderr)
        return
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("YAMNet download failed integrity verification")
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(MODEL)


if __name__ == "__main__":
    main()
