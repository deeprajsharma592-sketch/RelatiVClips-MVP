// Visual QC helper: renders selected stills of a synthetic Nightfall fixture.
// Usage: node test/nightfall-stills.mjs --props <props.json> --frames 10,90,200 --out <dir>
import { createReadStream, existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i += 1) {
    if (!argv[i].startsWith("--")) continue;
    const name = argv[i].slice(2);
    const val = argv[i + 1];
    if (val && !val.startsWith("--")) {
      out[name] = val;
      i += 1;
    } else out[name] = "true";
  }
  return out;
}

function findBrowserExecutable() {
  const candidates = [
    process.env.REMOTION_BROWSER_PATH,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
  ].filter(Boolean);
  for (const item of candidates) if (existsSync(item)) return item;
  return undefined;
}

function serveFile(filePath) {
  const data = () => statSync(filePath);
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const size = data().size;
      const range = req.headers.range;
      if (range) {
        const m = /bytes=(\d+)-(\d*)/.exec(range);
        const start = Number(m[1]);
        const end = m[2] ? Math.min(size - 1, Number(m[2])) : size - 1;
        res.writeHead(206, {
          "Content-Range": `bytes ${start}-${end}/${size}`,
          "Accept-Ranges": "bytes",
          "Content-Length": end - start + 1,
          "Content-Type": "video/mp4",
        });
        createReadStream(filePath, { start, end }).pipe(res);
        return;
      }
      res.writeHead(200, { "Content-Length": size, "Content-Type": "video/mp4" });
      createReadStream(filePath).pipe(res);
    });
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({
        url: `http://127.0.0.1:${addr.port}/source.mp4`,
        close: () => new Promise((done) => server.close(() => done())),
      });
    });
  });
}

const args = parseArgs(process.argv.slice(2));
if (!args.props || !args.frames || !args.out) {
  console.error("Usage: node test/nightfall-stills.mjs --props <props.json> --frames 10,90 --out <dir>");
  process.exit(2);
}
const rawProps = JSON.parse(readFileSync(path.resolve(args.props), "utf8"));
const outDir = path.resolve(args.out);
mkdirSync(outDir, { recursive: true });

const browserExecutable = findBrowserExecutable();
const bundleDir = path.join(rootDir, ".bundle");
const serveUrl = existsSync(path.join(bundleDir, "index.html"))
  ? bundleDir
  : await bundle({ entryPoint: path.join(rootDir, "src", "index.ts"), outDir: bundleDir });

const server = await serveFile(path.resolve(rawProps.sourceSrc));
try {
  const inputProps = { ...rawProps, sourceSrc: server.url };
  const composition = await selectComposition({
    serveUrl,
    id: "RelatiVEdit",
    inputProps,
    ...(browserExecutable ? { browserExecutable } : {}),
  });
  const frames = String(args.frames).split(",").map((v) => Number(v.trim())).filter(Number.isFinite);
  for (const frame of frames) {
    const out = path.join(outDir, `frame-${String(frame).padStart(4, "0")}.png`);
    await renderStill({
      composition,
      serveUrl,
      frame,
      output: out,
      inputProps,
      imageFormat: "png",
      ...(browserExecutable ? { browserExecutable } : {}),
    });
    console.log(`rendered ${out}`);
  }
} finally {
  await server.close();
}
