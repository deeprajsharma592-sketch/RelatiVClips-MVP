FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 NVIDIA_DRIVER_CAPABILITIES=compute,utility,video FFMPEG_ENCODER=nvenc
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-liberation fonts-dejavu-core libgomp1 && rm -rf /var/lib/apt/lists/* \
 && ffmpeg -hide_banner -encoders | grep h264_nvenc \
 && useradd --create-home --uid 1001 relativ && mkdir cache outputs temp && chown relativ cache outputs temp
RUN pip install --no-cache-dir runpod==1.7.13 'numpy<2' opencv-python-headless==4.10.0.84 pillow scipy httpx pydantic python-dotenv requests regex anthropic
ENV NVIDIA_VISIBLE_DEVICES=all
COPY backend/ backend/
COPY framing/ framing/
COPY shared/ shared/
COPY engine_config.py .
USER relativ
RUN python -c 'from backend.pipeline.renderer import render_clip; import runpod'
CMD ["python","-m","backend.services.runpod_handler"]
