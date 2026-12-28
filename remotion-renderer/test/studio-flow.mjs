// Opt-in offline Chromium check. Requires installed frontend and renderer dependencies.
import {chromium} from "playwright-core";
import {build} from "esbuild";
import {execFileSync} from "node:child_process";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
import {test} from "node:test";
import assert from "node:assert/strict";

const root = fileURLToPath(new URL("../../", import.meta.url));
const frontend = join(root, "frontend-next");

test("Studio session uploads once, saves a Look, reopens, renders and isolates accounts", async t => {
  const dir = mkdtempSync(join(tmpdir(), "studio-flow-"));
  t.after(() => rmSync(dir, {recursive: true, force: true}));
  const video = join(dir, "source.mp4");
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=blue:s=108x192:r=30:d=12",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", video]);
  const html = join(dir, "index.html");
  writeFileSync(html, '<!doctype html><body><div id="app"></div><pre id="output">Waiting</pre><script>window.onerror = (msg,src,line) => document.getElementById("output").textContent = msg + " at " + line;</script><script src="app.js"></script>');
  await build({
    absWorkingDir: frontend, outfile: join(dir, "app.js"), bundle: true, platform: "browser",
    define: {"process.env.NODE_ENV": '"production"', "process.env": "{}"},
    tsconfig: join(frontend, "tsconfig.json"),
    plugins: [{name: "offline-session", setup(b) {
      b.onResolve({filter: /supabase\/client$/}, () => ({path: "session", namespace: "mock"}));
      b.onLoad({filter: /.*/, namespace: "mock"}, () => ({
        contents: 'export const getSupabaseBrowserClient = () => ({auth:{getSession:async()=>({data:{session:{access_token:"fixture"}}})}});',
      }));
    }}],
    stdin: {resolveDir: frontend, contents: `
      import {createElement} from "react";
      import {createRoot} from "react-dom/client";
      import {useStudioProject} from "@/components/edit-workspace/useStudioProject";
      import {FIXTURE_12S_DOC as doc} from "@/lib/edit-studio";
      const root = createRoot(document.querySelector("#app"));
      const output = document.querySelector("#output");
      let state, uploads = 0, revision = "r1";
      function Probe({owner}) { state = useStudioProject(owner); return null; }
      const mount = owner => root.render(createElement(Probe, {owner}));
      const check = (ok, label) => { if (!ok) throw Error(label); };
      const wait = async predicate => {
        for (let i=0; i<250; i++) {
          if (predicate()) return;
          await new Promise(resolve => setTimeout(resolve, 20));
        }
        throw Error("Timeout " + state?.upload?.stage + " " + state?.notice + " " + state?.upload?.errorMessage);
      };
      window.XMLHttpRequest = class {
        upload = {};
        open(method, url) { check(method==="POST" && url==="/api/proxy/upload", "upload URL"); }
        setRequestHeader() {}
        send(data) {
          check(data.get("file") instanceof File, "missing upload");
          uploads++;
          this.upload.onprogress({lengthComputable:true, loaded:1, total:1});
          this.status = 200;
          this.responseText = JSON.stringify({task_id:doc.clip_id, file_path:"source.mp4"});
          this.onload(); this.onloadend();
        }
      };
      window.fetch = async (url, init={}) => {
        if (url==="/api/upload-target") return Response.json({});
        const body = init.body && JSON.parse(init.body);
        const path = url.replace("/api/proxy/api/v1/edit/", "");
        const project = {id:"p1", clip_id:doc.clip_id, latest_revision_id:revision};
        if (path==="runs") {
          check(body.end===12, "unexpected source duration");
          return Response.json({run_id:"run1"});
        }
        if (path==="runs/run1") return Response.json({status:"done"});
        if (path==="runs/run1/document") return Response.json(doc);
        if (path==="projects") return Response.json({project,revision:{id:revision}});
        if (path==="projects/p1") return Response.json({project});
        if (path==="projects/p1/revisions") {
          check(body.base_revision_id==="r1" && body.document.style==="p3", "revision");
          revision="r2"; return Response.json({revision:{id:revision}});
        }
        if (path===doc.clip_id+"/source" && init.method==="HEAD") return new Response(null);
        if (path===doc.clip_id+"/render") {
          check(body.require_remotion && body.edit.style==="p3" && body.idempotency_key==="r2", "export");
          return Response.json({job_id:"job1"});
        }
        if (path==="renders/job1") return Response.json({job_id:"job1",status:"done"});
        throw Error("Unexpected request: "+url);
      };
      async function run() {
        mount("owner1"); await wait(()=>state);
        const bytes = Uint8Array.from(atob("${readFileSync(video).toString("base64")}"), c=>c.charCodeAt(0));
        await state.select(new File([bytes],"talk.mp4",{type:"video/mp4"}));
        await wait(()=>state.project?.revision==="r1");
        state.setActiveLook("quiet"); await wait(()=>state.activeLook==="quiet");
        await state.applyOrExport(false); await wait(()=>state.project?.revision==="r2");
        mount("owner2"); await wait(()=>!state.project && !state.projects.length && !state.base);
        mount("owner1"); await wait(()=>state.projects.length===1);
        await state.restore(state.projects[0]); await wait(()=>state.project && state.activeLook==="quiet");
        await state.applyOrExport(true); await wait(()=>state.download);
        check(state.download.endsWith("/renders/job1/download") && uploads===1,"download or duplicate upload");
        output.textContent="STUDIO_FLOW_OK";
      }
      run().catch(e=>output.textContent=String(e));
    `},
  });
  // Virtual time can expire before Chromium reads the MP4 metadata.
  const browser = await chromium.launch(process.env.STUDIO_CHROME
    ? {executablePath: process.env.STUDIO_CHROME} : {channel: "chrome"});
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.goto(pathToFileURL(html).href);
  await page.waitForFunction(() => document.querySelector("#output").textContent !== "Waiting");
  assert.equal(await page.textContent("#output"), "STUDIO_FLOW_OK");
});
