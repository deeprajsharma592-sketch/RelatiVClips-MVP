import { createReadStream, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { build as esbuild } from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i += 1) {
    const key = argv[i];
    if (!key.startsWith("--")) continue;
    const name = key.slice(2);
    const val = argv[i + 1];
    if (val && !val.startsWith("--")) {
      out[name] = val;
      i += 1;
    } else {
      out[name] = "true";
    }
  }
  return out;
}

function contentTypeFor(filePath) {
  switch (path.extname(filePath).toLowerCase()) {
    case ".mp4":
    case ".m4v":
      return "video/mp4";
    case ".webm":
      return "video/webm";
    case ".mov":
      return "video/quicktime";
    case ".wav":
      return "audio/wav";
    case ".mp3":
      return "audio/mpeg";
    case ".png":
      return "image/png";
    case ".jpg":
    case ".jpeg":
      return "image/jpeg";
    default:
      return "application/octet-stream";
  }
}

function startScopedMediaServer(allowedFiles) {
  const server = http.createServer((req, res) => {
    const urlPath = (req.url || "/").split("?")[0];
    const token = urlPath.replace(/^\/+/, "");
    const target = allowedFiles.get(token);
    if (!target || !existsSync(target)) {
      res.writeHead(404);
      res.end("Not found");
      return;
    }

    const stats = statSync(target);
    const total = stats.size;
    const mime = contentTypeFor(target);
    const rangeHeader = req.headers.range;

    if (rangeHeader) {
      const match = /bytes=(\d+)-(\d*)/.exec(rangeHeader);
      if (match) {
        const start = Number(match[1]);
        const end = match[2] ? Math.min(total - 1, Number(match[2])) : total - 1;
        if (start >= total || end < start) {
          res.writeHead(416, { "Content-Range": `bytes */${total}` });
          res.end();
          return;
        }
        res.writeHead(206, {
          "Content-Range": `bytes ${start}-${end}/${total}`,
          "Accept-Ranges": "bytes",
          "Content-Length": end - start + 1,
          "Content-Type": mime,
        });
        createReadStream(target, { start, end }).pipe(res);
        return;
      }
    }

    res.writeHead(200, {
      "Content-Length": total,
      "Accept-Ranges": "bytes",
      "Content-Type": mime,
    });
    createReadStream(target).pipe(res);
  });

  return new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (!address || typeof address === "string") {
        reject(new Error("Could not bind scoped media server"));
        return;
      }
      resolve({
        baseUrl: `http://127.0.0.1:${address.port}`,
        close: () => new Promise((done) => server.close(() => done())),
      });
    });
  });
}

function findBrowserExecutable(explicit) {
  const candidates = [
    explicit,
    process.env.REMOTION_BROWSER_PATH,
    process.env.HYPERFRAMES_BROWSER_PATH,
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ].filter(Boolean);
  for (const item of candidates) {
    if (existsSync(item)) return item;
  }
  return undefined;
}

async function loadMeasurementBuilder() {
  const bundled = await esbuild({
    entryPoints: [path.join(rootDir, "src", "measurements.ts")],
    bundle: true,
    write: false,
    format: "esm",
    platform: "node",
  });
  const modUrl = `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString("base64")}`;
  return await import(modUrl);
}

function defaultSidecarPath(outPath) {
  return `${path.resolve(outPath)}.sidecar.json`;
}

function parseStillsList(raw) {
  if (!raw || typeof raw !== "string") return [];
  return raw
    .split(",")
    .map((part) => Number(part.trim()))
    .filter((n) => Number.isInteger(n) && n >= 0);
}

const args = parseArgs(process.argv.slice(2));
if (!args.props || !args.out) {
  console.error(
    "Usage: node scripts/render.mjs --props <props.json> --out <output.mp4> [--sidecar <path>] [--stills 0,60,100] [--stills-dir <dir>]",
  );
  process.exit(2);
}

const rawPropsText = readFileSync(path.resolve(args.props), "utf8");
const rawProps = JSON.parse(rawPropsText);
const allowedFiles = new Map();
let nextIndex = 0;

function registerLocalFile(filePath, hint = "media") {
  if (!filePath || typeof filePath !== "string") return "";
  const resolved = path.resolve(filePath);
  if (!existsSync(resolved) || !statSync(resolved).isFile()) return "";
  const ext = path.extname(resolved) || ".bin";
  const token = `${hint}_${nextIndex}${ext}`;
  nextIndex += 1;
  allowedFiles.set(token, resolved);
  return token;
}

const sourceToken = rawProps.sourceSrc ? registerLocalFile(rawProps.sourceSrc, "source") : "";
if (!sourceToken) throw new Error("Remotion requires a readable local source video");
const sfxTokens = {};
for (const [key, val] of Object.entries(rawProps.sfxUrls || {})) {
  sfxTokens[key] = registerLocalFile(val, "sfx");
}
const matteTokens = {};
for (const [key, val] of Object.entries(rawProps.matteUrls || {})) {
  matteTokens[key] = registerLocalFile(val, "matte");
}
const brollTokens = {};
for (const [key, val] of Object.entries(rawProps.brollUrls || {})) {
  brollTokens[key] = registerLocalFile(val, "broll");
}
const imageTokens = {};
for (const [key, val] of Object.entries(rawProps.imageUrls || {})) {
  imageTokens[key] = registerLocalFile(val, "image");
}

const outPath = path.resolve(args.out);
mkdirSync(path.dirname(outPath), { recursive: true });

const sidecarPath = args.sidecar ? path.resolve(args.sidecar) : defaultSidecarPath(outPath);
const stills = parseStillsList(args.stills);
const stillsDir = args["stills-dir"]
  ? path.resolve(args["stills-dir"])
  : path.join(path.dirname(outPath), "stills");

const server = await startScopedMediaServer(allowedFiles);
try {
  const resolveTokenUrl = (token) => `${server.baseUrl}/${token}`;

  const inputProps = {
    ...rawProps,
    sourceSrc: resolveTokenUrl(sourceToken),
    sfxUrls: Object.fromEntries(
      Object.entries(sfxTokens)
        .filter(([, tok]) => Boolean(tok))
        .map(([k, tok]) => [k, resolveTokenUrl(tok)]),
    ),
    matteUrls: Object.fromEntries(
      Object.entries(matteTokens)
        .filter(([, tok]) => Boolean(tok))
        .map(([k, tok]) => [k, resolveTokenUrl(tok)]),
    ),
    brollUrls: Object.fromEntries(
      Object.entries(brollTokens)
        .filter(([, tok]) => Boolean(tok))
        .map(([k, tok]) => [k, resolveTokenUrl(tok)]),
    ),
    imageUrls: Object.fromEntries(
      Object.entries(imageTokens)
        .filter(([, tok]) => Boolean(tok))
        .map(([k, tok]) => [k, resolveTokenUrl(tok)]),
    ),
  };

  // Emit Charter §4.0 measurement sidecar alongside every render.
  const { buildMeasurementSidecar, extractRawFieldJson, hashRawJsonDocument } =
    await loadMeasurementBuilder();
  const rawDocJson = extractRawFieldJson(rawPropsText, "doc");
  const documentHash =
    typeof rawProps.document_hash === "string" && rawProps.document_hash.trim()
      ? rawProps.document_hash.trim()
      : rawDocJson
        ? hashRawJsonDocument(rawDocJson)
        : undefined;
  const sidecar = buildMeasurementSidecar(
    {
      ...rawProps,
      matteUrls: inputProps.matteUrls,
      brollUrls: inputProps.brollUrls,
      sfxUrls: inputProps.sfxUrls,
    },
    documentHash ? { documentHash } : undefined,
  );

  const prebundledDir = path.resolve(process.env.REMOTION_BUNDLE_DIR || path.join(rootDir, ".bundle"));
  const serveUrl = existsSync(path.join(prebundledDir, "index.html"))
    ? prebundledDir
    : await bundle({
        entryPoint: path.join(rootDir, "src", "index.ts"),
        webpackOverride: (config) => config,
      });

  const browserExecutable = findBrowserExecutable(args.browser);
  const concurrency = Math.max(1, Number(args.concurrency || process.env.REMOTION_CONCURRENCY || 2));
  const crf = Number(args.crf || process.env.REMOTION_CRF || 18);

  const composition = await selectComposition({
    serveUrl,
    id: "RelatiVEdit",
    inputProps,
    ...(browserExecutable ? { browserExecutable } : {}),
  });

  sidecar.canvas = [composition.width, composition.height];
  sidecar.fps = composition.fps;
  sidecar.frame_count = composition.durationInFrames;

  await renderMedia({
    composition,
    serveUrl,
    codec: "h264",
    audioCodec: "aac",
    audioBitrate: "192k",
    crf,
    pixelFormat: "yuv420p",
    outputLocation: outPath,
    inputProps,
    concurrency,
    ...(browserExecutable ? { browserExecutable } : {}),
  });

  if (stills.length > 0) {
    mkdirSync(stillsDir, { recursive: true });
    for (const rawFrame of stills) {
      const clampedFrame = Math.max(0, Math.min(composition.durationInFrames - 1, rawFrame));
      const frameFile = path.join(stillsDir, `frame-${String(clampedFrame).padStart(4, "0")}.png`);
      await renderStill({
        composition,
        serveUrl,
        output: frameFile,
        frame: clampedFrame,
        inputProps,
        ...(browserExecutable ? { browserExecutable } : {}),
      });
    }
  }

  mkdirSync(path.dirname(sidecarPath), { recursive: true });
  writeFileSync(sidecarPath, `${JSON.stringify(sidecar, null, 2)}\n`, "utf8");
} finally {
  await server.close();
}
