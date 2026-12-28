// Bake actual 3D rotations once. Exports need only a deterministic sprite lookup.
import {build} from "esbuild";
import puppeteer from "puppeteer-core";
import {writeFileSync,mkdirSync} from "node:fs";
const code=await build({entryPoints:["scripts/th1-studio.mjs"],bundle:true,format:"iife",write:false});
const browser=await puppeteer.launch({executablePath:process.env.REMOTION_BROWSER_PATH,
  args:["--enable-unsafe-swiftshader","--use-angle=swiftshader"]});
try {
  const page=await browser.newPage();
  page.on("pageerror",e=>console.error(e));
  await page.addScriptTag({content:code.outputFiles[0].text});
  mkdirSync("public/th1",{recursive:true});
  for (const name of ["paper","phone","brain","ledger","shield","voice","person","box","clock","check","chat","warning","money","layers","calendar"]) {
    const src=await page.evaluate(n=>window.bake(n),name);
    writeFileSync("public/th1/"+name+".webp",Buffer.from(src.split(",")[1],"base64"));
    console.log(name);
  }
} finally {await browser.close()}
