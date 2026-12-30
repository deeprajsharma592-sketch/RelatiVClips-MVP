FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 NVIDIA_DRIVER_CAPABILITIES=compute,utility,video FFMPEG_ENCODER=nvenc
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-liberation fonts-dejavu-core libgomp1 && rm -rf /var/lib/apt/lists/* \
 && ffmpeg -hide_banner -encoders | grep h264_nvenc \
 && useradd --create-home --uid 1001 relativ && mkdir cache outputs temp && chown relativ cache outputs temp
RUN pip install --no-cache-dir runpod==1.7.13 'numpy<2' opencv-python-headless==4.10.0.84 pillow scipy httpx pydantic python-dotenv requests regex anthropic pyyaml==6.0.3 scenedetect==0.6.7.1
ENV NVIDIA_VISIBLE_DEVICES=all
COPY backend/ backend/
COPY framing/ framing/
COPY shared/ shared/
COPY engine_config.py .
USER relativ
RUN python -c 'from pathlib import Path; import yaml, scenedetect, runpod; from backend.pipeline.renderer import render_clip; from framing.run import run_pipeline; from framing.solo_recovery import repair_tracks; from framing.config import load_config; from framing import s2_shots; from framing.vision import DEFAULT_MODEL, YuNetFaceDetector; load_config(); assert s2_shots.SCENEDETECT_AVAILABLE; model = Path("framing/models") / DEFAULT_MODEL; assert model.exists() and YuNetFaceDetector(model).available()'
CMD ["python","-m","backend.services.runpod_handler"]
