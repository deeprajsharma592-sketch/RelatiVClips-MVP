"""Local prepass for a locked, single presenter. Requires MODNet and a measured crop."""
import subprocess
import numpy as np
import cv2


def compose(source, output, timeline, *, center_x, crown_y, fps=30):
    """Precompose the presenter into a 1080x1920 source, retaining the voice track."""
    from ..text_behind import _modnet_segmenter
    model = _modnet_segmenter()
    if not model:
        raise RuntimeError("No MODNet model installed")
    if not (0 < center_x < 1 and 0 <= crown_y < .65):
        raise ValueError("Use normalized subject coordinates")
    if any(r["layout"] not in ("light", "dark", "face") for r in timeline["runs"]):
        raise ValueError("Prepass supports board and portrait runs only")
    predict, _ = model
    cap = cv2.VideoCapture(str(source))
    w, h = int(cap.get(3)), int(cap.get(4))
    cap.release()
    if not w or not h:
        raise ValueError("Unreadable video")
    base = ["ffmpeg", "-nostdin", "-v", "error"]
    reader = subprocess.Popen(base + ["-i", str(source), "-an", "-vf", f"fps={fps}",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    count = masked = 0
    previous = None
    try:
        with subprocess.Popen(base + ["-f", "rawvideo", "-s", "1080x1920", "-r", str(fps),
                "-pix_fmt", "bgr24", "-i", "-", "-i", str(source), "-map", "0:v", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-n", str(output)], stdin=subprocess.PIPE) as enc:
            while data := reader.stdout.read(w*h*3):
                frame = np.frombuffer(data, np.uint8).reshape(h,w,3)
                layout = next((r["layout"] for r in timeline["runs"] if
                               int(r["t0"]*fps+.5) <= count < int(r["t1"]*fps+.5)), "face")
                if layout == "face":
                    previous = None
                    cw = min(w, round(h*9/16))
                    x = int(np.clip(center_x*w-cw/2,0,w-cw))
                    out = cv2.resize(frame[:,x:x+cw],(1080,1920))
                else:
                    # Restrict inference to the host. Keep source pixels below the seam.
                    cw = min(w, round(h*1.47))
                    x = int(np.clip(center_x*w-cw/2,0,w-cw))
                    crop = frame[:,x:x+cw]
                    alpha = predict(crop[:,:,::-1].copy())
                    if not .03 < float(alpha.mean()) < .9:
                        raise ValueError(f"Invalid matte at frame {count}")
                    if previous is not None:
                        alpha = .82*alpha + .18*previous
                    previous = alpha
                    height = round(h*1000/cw)
                    y = min(1345-round(crown_y*height),1920-height)
                    if y < 0 or y > 1440:
                        raise ValueError("Subject needs manual framing")
                    out = np.full((1920,1080,3), (9,8,8) if layout=="dark" else (232,235,236),np.uint8)
                    tile = cv2.resize(crop,(1000,height))
                    mask = cv2.resize(alpha,(1000,height))
                    # A fixed centered presenter cannot occupy the far corners
                    # above the seam. Feather out unrelated bright background islands.
                    gate = np.clip((330 - np.abs(np.arange(1000)-500)) / 60, 0, 1)
                    mask *= gate[None, :]
                    start = 1440-y
                    # Rounded top corners of background window, union with subject.
                    yy,xx=np.ogrid[:height,:1000]
                    dx=np.maximum(0,32-np.minimum(xx,999-xx))
                    dy=np.maximum(0,start+32-yy)
                    mask[dx*dx+dy*dy<=32*32]=1
                    size = min(1920-y,height)
                    m = mask[:size,:,None]
                    view = out[y:y+size,40:1040]
                    view[:] = m*tile[:size]+(1-m)*view
                    masked += 1
                enc.stdin.write(out.tobytes())
                count += 1
            enc.stdin.close()
        if enc.returncode or reader.wait() or not masked:
            raise RuntimeError("TH1 precomposition failed")
    finally:
        reader.stdout.close()
        if reader.poll() is None:
            reader.terminate()
        reader.wait()
    return {"frames": count, "masked": masked}
