
# Use Python 3.12-slim — best longevity for a 2-3 year production deploy:
# - EOL Oct 2028 (vs Oct 2027 for 3.11) → 1 extra year of security patches
# - +5% CPython speed (PEP 657 better error messages too)
# - All media-stack wheels exist (faster-whisper, ultralytics, librosa,
#   opencv-python-headless, asyncpg, sqlalchemy)
# - numpy<2.0.0 in requirements.txt works on both 3.11 and 3.12, so local
#   venv (3.11) and Docker (3.12) stay in sync on the same numpy version.
# 3.14 is too new — many wheels missing. 3.13 has free-threaded mode but
# some libs lag; not worth the risk for a 2-3 day ship.
FROM python:3.12-slim

# Production hardening
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # /app is the WORKDIR; backend/ is the package root inside it.
    # Setting PYTHONPATH lets `uvicorn backend.main:app` resolve the
    # `backend` package correctly when files live at /app/backend/*.
    PYTHONPATH=/app

# Establish our working directory inside the container
WORKDIR /app

# System deps for audio/video processing, C extensions,
# and Chromium headless shared libraries.
# Deno is installed separately below as yt-dlp 2026+ EJS primary JS runtime;
# Node.js 22+ is installed after Python deps so JS/HyperFrames updates reuse
# the cached Python/PyTorch layer.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    ffmpeg \
    libmagic1 \
    openssh-client \
    git \
    curl \
    ca-certificates \
    gnupg \
    unzip \
    chromium \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcairo2 \
    libcups2 \
    libdrm2 \
    libgbm1 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    libxss1 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# Deno — yt-dlp 2025+ EJS primary runtime. Installed to /usr/local/bin
# so it's in PATH for the non-root `relativ` user.
RUN curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh \
    && chmod 755 /usr/local/bin/deno \
    && deno --version

# Create a non-root user for runtime. The image is built as root (needed
# for apt-get + pip install), then we drop to `relativ` for the app.
RUN groupadd --system --gid 1001 relativ \
    && useradd --system --uid 1001 --gid relativ --create-home --shell /bin/bash relativ

# Copy deps first for better layer caching (rebuilds only when requirements.txt changes)
COPY backend/requirements.txt ./requirements.txt

# Install Python dependencies as root, then drop privileges for runtime.
# Use PyTorch's CPU index URL so the Hetzner VPS deploy doesn't pull in
# the full CUDA toolkit (~2GB extra). The local dev machine installs the
# GPU torch separately when CUDA is available — Docker just needs CPU.
RUN pip install --no-cache-dir \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        -r requirements.txt \
        chromadb>=0.5.0 \
        sentence-transformers>=3.0.0 \
    && chown -R relativ:relativ /app

# Pre-create runtime directories the pipeline writes to (uploads, temp clips,
# rendered outputs). Without this, they get created as root on first run
# and the relativ user gets "Permission denied" when yt-dlp/ffmpeg try to
# write to them. See ticket: pipeline E2E failed with Errno 13 in /app/temp.
RUN mkdir -p /app/temp/uploads /app/temp/creator_history /app/outputs \
    && chown -R relativ:relativ /app/temp /app/outputs

# Node.js 22+ is required by hyperframes@0.9.104 (Node 20 fails preflight).
# Placed after pip install so Node/HyperFrames updates keep the PyTorch layer cached.
RUN apt-get update && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && node --version && npm --version \
    && rm -rf /var/lib/apt/lists/*

# Node toolchains (HyperFrames CLI + Remotion renderer) are built before the
# Python source copy so app-only changes reuse these expensive layers.
COPY --chown=relativ:relativ hyperframes/package.json hyperframes/package-lock.json ./hyperframes/
RUN npm ci --prefix /app/hyperframes \
    && npm install -g hyperframes@0.9.104 \
    && chown -R relativ:relativ /app/hyperframes

# Remotion renderer: the Remotion equivalent of the HyperFrames edit document.
# Dependencies and the prebundled Remotion project are built into the image so
# an approved render never reaches the network or a missing module.
COPY --chown=relativ:relativ remotion-renderer/package.json remotion-renderer/package-lock.json ./remotion-renderer/
RUN npm ci --prefix /app/remotion-renderer \
    && chown -R relativ:relativ /app/remotion-renderer
COPY --chown=relativ:relativ assets/motion/ ./assets/motion/
COPY --chown=relativ:relativ remotion-renderer/ ./remotion-renderer/
RUN npm run build --prefix /app/remotion-renderer \
    && chown -R relativ:relativ /app/remotion-renderer

# Copy application code into /app/backend/ so `from .X import Y` in
# main.py resolves as `backend.X` (loaded as the `backend.main` module).
# Also copy repo-root composer/, blocks/, and engine_config.py required by
# HyperFrames composition & rendering, and install pinned HyperFrames CLI.
# PYTHONPATH=/app (set above) makes backend, composer, blocks, and engine_config importable.
COPY --chown=relativ:relativ backend/ ./backend/
COPY --chown=relativ:relativ composer/ ./composer/
COPY --chown=relativ:relativ blocks/ ./blocks/
# Runtime Python packages imported from the repo root. Omitting any of these
# crashes uvicorn at import time (schemas/framing) or at lifespan
# (shared/caption_styles.json), or breaks renders later (templates,
# director_skills, director_tools, director_playground, judge, editor).
COPY --chown=relativ:relativ shared/ ./shared/
COPY --chown=relativ:relativ schemas/ ./schemas/
COPY --chown=relativ:relativ framing/ ./framing/
COPY --chown=relativ:relativ director_skills/ ./director_skills/
COPY --chown=relativ:relativ director_tools/ ./director_tools/
COPY --chown=relativ:relativ director_playground/ ./director_playground/
COPY --chown=relativ:relativ judge/ ./judge/
COPY --chown=relativ:relativ editor/ ./editor/
COPY --chown=relativ:relativ templates/ ./templates/
COPY --chown=relativ:relativ assets/ ./assets/
COPY --chown=relativ:relativ engine_config.py ./engine_config.py
# Use the pinned local HyperFrames CLI and system Chromium directly (avoids npx network fetches).
ENV EDIT_HYPERFRAMES_CLI=/app/hyperframes/node_modules/.bin/hyperframes \
    HYPERFRAMES_BROWSER_PATH=/usr/bin/chromium \
    REMOTION_RENDERER_DIR=/app/remotion-renderer \
    REMOTION_BUNDLE_DIR=/app/remotion-renderer/.bundle \
    REMOTION_BROWSER_PATH=/usr/bin/chromium \
    REMOTION_CONCURRENCY=1 \
    REMOTION_CRF=18 \
    REMOTION_RENDER_TIMEOUT=1800

# YouTube anti-bot infrastructure: bgutil-ytdlp-pot-provider
# The pip plugin (auto-discovered by yt-dlp) calls a local HTTP server
# on :4416 for per-video PO tokens, bypassing YouTube's 2025+ bot
# checks. We start the server as a sidecar via docker-compose.
# See https://github.com/Brainicism/bgutil-ytdlp-pot-provider
RUN pip install --no-cache-dir bgutil-ytdlp-pot-provider

# Expose FastAPI's internal port
EXPOSE 9000

# Health check for orchestrators (Fly, Render, K8s all use this)
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl --fail --silent http://127.0.0.1:9000/health || exit 1

# Switch to non-root user before launching
USER relativ
ENV YAMNET_PATH=/home/relativ/.cache/relativ/yamnet.onnx
RUN python -m backend.rights_setup --allow-offline

# Single-worker uvicorn is fine for MVP (1 task at a time, MAX_CONCURRENT_TASKS=1).
# For multi-worker, swap to: gunicorn -k uvicorn.workers.UvicornWorker -w 2 backend.main:app
#
# IMPORTANT: must be `backend.main:app`, not `main:app`. main.py uses
# `from .X import Y` relative imports which only resolve when loaded as
# the `backend.main` package member. The PYTHONPATH=/app above makes
# `backend` importable.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "9000"]
