// Run after build_logos.py with frontend-next dependencies installed.
const fs = require("node:fs");
const path = require("node:path");
const sharp = require("../frontend-next/node_modules/sharp");

process.chdir(__dirname);
const web = "../frontend-next/public";
const app = "../frontend-next/src/app";
const editors = ["../editor-studio/apps/web/public", web + "/studio-editor"];
const ink = "#141519";
const cream = "#FAF8F3";

async function png(source, width, background) {
  const image = sharp(source, { density: 300 }).resize(width);
  if (background) image.flatten({ background });
  return image.png().toBuffer();
}

function save(files, data) {
  for (const file of files) fs.writeFileSync(file, data);
}

async function favicon() {
  const sizes = [16, 32, 48, 256];
  const header = Buffer.alloc(6 + 16 * sizes.length);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(sizes.length, 4);
  const frames = [];
  let offset = header.length;
  for (const [index, size] of sizes.entries()) {
    const frame = await png(web + "/icon.svg", size);
    const entry = 6 + 16 * index;
    header[entry] = header[entry + 1] = size % 256;
    header.writeUInt16LE(1, entry + 4);
    header.writeUInt16LE(32, entry + 6);
    header.writeUInt32LE(frame.length, entry + 8);
    header.writeUInt32LE(offset, entry + 12);
    frames.push(frame);
    offset += frame.length;
  }
  fs.writeFileSync(app + "/favicon.ico", Buffer.concat([header, ...frames]));
}

async function build() {
  await favicon();
  const mark = "relativ-mark.svg";
  const editorIcons = name => editors.map(dir => path.join(dir, "icons", name));
  const small = await png(web + "/icon.svg", 32);
  save(["relativ-favicon-32.png", app + "/icon.png", web + "/favicon-32.png",
    ...editorIcons("favicon-32.png")], small);
  save(editorIcons("favicon-16.png"), await png(web + "/icon.svg", 16));
  save([web + "/apple-icon.png", app + "/apple-icon.png", ...editorIcons("apple-touch-icon.png")],
    await png(mark, 180, ink));
  save([web + "/relativ-mark-192.png", ...editorIcons("icon-192.png")], await png(mark, 192));
  save(editorIcons("icon-512.png"), await png(mark, 512));
  save(editorIcons("icon-maskable-512.png"), await png(mark, 512, ink));
  save(["relativ-app-icon-1024.png"], await png(mark, 1024));
  await sharp(mark, {density: 2500}).resize(4096).webp({lossless:true}).toFile(web + "/relativ-logo.webp");
  for (const [theme, suffix] of [["light", "black"], ["dark", "ivory"]]) {
    for (const [name, type, width] of [["mark", "icon", 512], ["logo", "lockup", 1752], ["wordmark", "wordmark", 1112]]) {
      save([`video-assets/relativ-${type}-${suffix}.png`], await png(`relativ-${name}-${theme}.svg`, width));
    }
  }
  for (const [file, height, theme, background] of [["og-image", 630, "light", cream], ["twitter-card", 675, "dark", ink]]) {
    const logo = await png(`relativ-logo-${theme}.svg`, 730);
    await sharp({create:{width:1200,height,channels:3,background}})
      .composite([{input:logo}]).png().toFile(web + "/" + file + ".png");
  }
}

build().catch(error => { console.error(error); process.exitCode = 1; });
