"""Generate replaceable, deterministic 48kHz mock cues (no external assets)."""
from pathlib import Path
import math
import random
import struct
import subprocess
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
CUES = {'open/impact.wav': .19, 'open/riser.wav': .6,
        'open/whoosh_in.wav': .4, 'open/whoosh_out.wav': .5,
        'positive/chime.wav': .77, 'negative/thud.wav': .77}


def main():
    for name, duration in CUES.items():
        rng = random.Random(name)
        rate = 48000
        values = []
        phase = 0.
        for i in range(round(duration * rate)):
            t = i / rate
            u = t / duration
            envelope = min(1, t/.008) * (1-u)**2
            if 'riser' in name or 'whoosh' in name:
                signal = rng.uniform(-1, 1) * math.sin(math.pi * u)
            elif 'chime' in name:
                signal = .55*math.sin(2*math.pi*660*t) + .3*math.sin(2*math.pi*990*t)
            else:
                phase += 2*math.pi*(65+100*(1-u)**3)/rate
                signal = .7*math.sin(phase) + .15*rng.uniform(-1,1)
            values.append(int(24000*envelope*signal))
        dest = ROOT/'assets/sfx'/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)/'raw.wav'
            with wave.open(str(raw), 'wb') as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate)
                out.writeframes(struct.pack('<'+'h'*len(values), *values))
            subprocess.run(['ffmpeg','-y','-v','error','-i',str(raw),'-af',
                            'apad=pad_dur=2,loudnorm=I=-16:TP=-2:LRA=7',
                            '-t',str(duration),'-ar','48000','-c:a','pcm_s16le',str(dest)],check=True)
        print(dest.relative_to(ROOT))

if __name__ == '__main__':
    main()
