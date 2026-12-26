# ytagent integration

RelatiV uses [`ytagent-cli`](https://github.com/Bilal140202/ytagent) 0.3.0
under its MIT license as the first full-source YouTube download strategy.
ytagent still uses yt-dlp internally; RelatiV adds a strict quality and network
policy around it.

## Production policy

- Target: SDR video up to 2160p with audio. Slices use H.264 and AAC.
- Reject: silent output, invalid media, and output below 720p.
- Cache: one verified full source per YouTube video ID and source quality profile.
- Segmenting: FFmpeg slices the selected moments locally from that source.
- Approved ytagent methods: `transcript_probe`, `ytdlp_default`,
  `ytdlp_jsless`, and `ytdlp_ios`.
- Disabled methods: public Cobalt relays, Piped, Invidious, free SOCKS5
  proxies, GitHub Actions, audio-only salvage, and <=720p single-file salvage.
- The default yt-agent method uses an in-memory copy of the LOQ cookie jar and
  verifies TLS and lets yt-dlp choose authenticated clients. JS-less and iOS methods stay public.
  An explicit challenge stops bridge retries. A media 403 or a missing format
  takes precedence over a generic transcript probe failure. Check each method
  in the LOQ trace before diagnosing a sign-in problem.
- yt-agent 0.3 CLI retry-delay strings become one-second numeric delays in
  the Python adapter. Preserve native numeric and callable values.
- For Azure CPU workers set `AZURE_CPU_SEGMENTS=1` in the Azure Compose
  environment and apply the RunPod overlay. This serializes clip pipelines
  within a job and requests a maximum 1920-pixel long edge for LOQ video
  slices. Audio, free jobs, RunPod cohorts and cached originals stay unchanged.
  Deploy both LOQ listeners before enabling the flag. Set it to 0 and drain
  and recreate premium workers to undo the resource limits.

## Install

From the repository root, using the same virtual environment as FastAPI:

```bash
python -m pip install -r backend/requirements.txt
```

The Windows startup scripts automatically reinstall requirements if the
`ytagent` import is missing.

The Linux/Docker runtime also needs `ffmpeg`, `ffprobe`, Node.js 22, Git, and
`libmagic1`. The backend Dockerfile installs these system dependencies.

On the current bare Linux backend, install and bootstrap with:

```bash
cd "/home/deeprajsharma/relativ server"
venv/bin/python -m pip install -r backend/requirements.txt
export PATH="$HOME/node22/bin:$PATH"
node --version
YTAGENT_BGUTIL_HOME="$PWD/cache/bgutil-ytdlp-pot-provider" venv/bin/ytagent setup
```

After the one-time setup, RelatiV restarts the compiled BGutil service on
demand when the backend process restarts. See the [LOQ media runtime
checks](LOQ-SESSION-SAFETY.md#media-runtime-on-loq) for the matching EJS
package and listener verification.

## Configure

```dotenv
YTAGENT_ENABLED=1
YTAGENT_MIN_HEIGHT=720
YTAGENT_MAX_HEIGHT=2160
YTAGENT_TIMEOUT_SECONDS=240
# Optional; defaults to <repo>/cache/bgutil-ytdlp-pot-provider
YTAGENT_BGUTIL_HOME=
```

`YTAGENT_FORMAT` is optional. It overrides full-source selection. By default both
full and range downloads try 4K, 1440p, 1080p and 720p in order, subject to
the configured limits and available formats. Known HDR streams are skipped.
An existing 1080p limit still applies until the downloader configuration changes.
Set the same limits on the residential downloader and workers so their caches agree.
Higher source resolutions use more bandwidth, disk space and decoding time.
The output size selected in Clip Settings stays the same. Test both full and
range paths after changes. AV1 sources need a working FFmpeg decoder. A local
AV1 decode failure can retry with libaom within the original slice timeout.

## Verify

Start the backend and open:

```text
GET /debug/ytagent-status
```

Expected fields include `enabled: true`, `installed: true`, version `0.3.0`,
and only the four approved methods.

Run the adapter tests:

```bash
python -m pytest backend/tests/test_ytagent_downloader.py -q
```

Pipeline logs will show either:

```text
ytagent: verified 1920x1080 source via ytdlp_jsless
```

or a clear fallback message before the residential downloader is attempted.
