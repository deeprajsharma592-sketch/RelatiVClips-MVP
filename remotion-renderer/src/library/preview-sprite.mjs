// From remotion-renderer: REMOTION_BROWSER_PATH=... node src/library/preview-sprite.mjs
// Render all motion accents in a single browser paint, with the exact export fonts.
import { build } from "esbuild";
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import puppeteer from "puppeteer-core";
const catalog = JSON.parse(readFileSync("../shared/edit-library.json", "utf8"));
if (catalog.length !== 100)
  throw Error("Update the 10 × 10 preview grid for this catalog size.");
const { outputFiles } = await build({
  entryPoints: ["src/library/index.tsx"],
  bundle: true,
  write: false,
  external: ["react"],
  platform: "node",
  format: "cjs",
});
const target = {};
new Function("module", "require", outputFiles[0].text)(
  target,
  createRequire(import.meta.url),
);
const { MotionAccent } = target.exports;
const font = (family, file, weight) =>
  `@font-face{font-family:"${family}";src:url(data:font/ttf;base64,${readFileSync("./public/fonts/" + file).toString("base64")});font-weight:${weight}}`;
const browser = await puppeteer.launch({
  executablePath: process.env.REMOTION_BROWSER_PATH,
  headless: true,
});
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 3200, height: 1800 });
  const html =
    `<style>
${font("Inter", "Inter-ExtraBold.ttf", 800)}
${font("Playfair Display", "PlayfairDisplay-Variable.ttf", 700)}
body{margin:0;display:grid;grid-template-columns:repeat(10,320px)}
section{position:relative;overflow:hidden;width:320px;height:180px}
main{position:absolute;transform:translate(-50%,-50%) scale(.45);left:50%;top:50%;width:1080px;height:2456px}
</style>` +
    catalog
      .map(({ id, name, color }) => {
        const sample = renderToStaticMarkup(
          React.createElement(MotionAccent, {
            id,
            frame: 23,
            fps: 30,
            duration: 60,
            color,
            text: name.split(" · ")[0],
          }),
        );
        if (!sample) throw Error("Empty preview for " + id);
        return `<section style="background:radial-gradient(ellipse at 50% 42%,${color}55,transparent),#10111b"><main>${sample}</main></section>`;
      })
      .join("");
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({
    path: "../frontend-next/public/edit-motion.webp",
    type: "webp",
    quality: 85,
  });
  writeFileSync(
    "../frontend-next/src/lib/edit-motion-index.json",
    JSON.stringify(
      Object.fromEntries(catalog.map(({ id }, i) => [id, i])),
      null,
      2,
    ) + "\n",
  );
} finally {
  await browser.close();
}
