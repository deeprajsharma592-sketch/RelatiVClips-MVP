import { readFileSync } from "node:fs";
import { join } from "node:path";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import {
  afterAll,
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { buildFallbackStoryPlan } from "./faceless-story";
import type { Draft } from "./storage";

const hadDocument = vi.hoisted(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  const exists = typeof globalThis.document !== "undefined";
  if (!exists) {
    const noop = () => {};
    const makeEl = () => ({
      nodeType: 1,
      setAttribute: noop,
      getAttribute: () => null,
      addEventListener: noop,
      removeEventListener: noop,
      style: {},
    });
    Object.assign(globalThis, {
      window: globalThis,
      document: {
        nodeType: 9,
        oninput: null,
        onchange: null,
        createElement: makeEl,
        createElementNS: makeEl,
        addEventListener: noop,
        removeEventListener: noop,
      },
    });
  }
  return exists;
});

import FilmMaker from "./FilmMaker";

type Listener = (event: FakeEvent) => void;

class FakeEvent {
  type: string;
  bubbles: boolean;
  cancelable: boolean;
  defaultPrevented = false;
  target: FakeNode | null = null;
  currentTarget: FakeNode | null = null;
  private propagationStopped = false;

  constructor(type: string, init?: { bubbles?: boolean; cancelable?: boolean }) {
    this.type = type;
    this.bubbles = init?.bubbles ?? false;
    this.cancelable = init?.cancelable ?? false;
  }

  preventDefault() {
    if (this.cancelable) this.defaultPrevented = true;
  }

  stopPropagation() {
    this.propagationStopped = true;
  }

  stopImmediatePropagation() {
    this.propagationStopped = true;
  }

  get isPropagationStopped() {
    return this.propagationStopped;
  }
}

class FakeNode {
  nodeType: number;
  nodeName: string;
  ownerDocument: FakeDocument;
  parentNode: FakeNode | null = null;
  childNodes: FakeNode[] = [];
  protected listeners = new Map<string, Set<Listener>>();

  constructor(nodeType: number, nodeName: string, ownerDocument: FakeDocument) {
    this.nodeType = nodeType;
    this.nodeName = nodeName;
    this.ownerDocument = ownerDocument;
  }

  get firstChild(): FakeNode | null {
    return this.childNodes[0] ?? null;
  }

  appendChild<T extends FakeNode>(node: T): T {
    return this.insertBefore(node, null);
  }

  insertBefore<T extends FakeNode>(node: T, ref: FakeNode | null): T {
    if (node.nodeType === 11) {
      for (const child of [...node.childNodes]) {
        this.insertBefore(child, ref);
      }
      return node;
    }
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    if (!ref) this.childNodes.push(node);
    else {
      const idx = this.childNodes.indexOf(ref);
      if (idx === -1) this.childNodes.push(node);
      else this.childNodes.splice(idx, 0, node);
    }
    return node;
  }

  removeChild<T extends FakeNode>(node: T): T {
    const idx = this.childNodes.indexOf(node);
    if (idx !== -1) {
      this.childNodes.splice(idx, 1);
      node.parentNode = null;
    }
    return node;
  }

  addEventListener(type: string, listener: Listener) {
    let set = this.listeners.get(type);
    if (!set) {
      set = new Set();
      this.listeners.set(type, set);
    }
    set.add(listener);
  }

  removeEventListener(type: string, listener: Listener) {
    this.listeners.get(type)?.delete(listener);
  }

  dispatchEvent(event: FakeEvent): boolean {
    event.target = this;
    const path: FakeNode[] = [this];
    let cur = this.parentNode;
    while (cur) {
      path.push(cur);
      cur = cur.parentNode;
    }
    if (!path.includes(this.ownerDocument)) path.push(this.ownerDocument);
    for (const node of path) {
      if (event.isPropagationStopped) break;
      event.currentTarget = node;
      const set = node.listeners.get(event.type);
      if (set) {
        for (const fn of [...set]) fn(event);
      }
      if (!event.bubbles) break;
    }
    return !event.defaultPrevented;
  }

  get textContent(): string {
    return this.childNodes.map((c) => c.textContent).join("");
  }

  set textContent(value: string) {
    for (const child of [...this.childNodes]) child.parentNode = null;
    this.childNodes = [];
    if (value) this.appendChild(this.ownerDocument.createTextNode(value));
  }
}

class FakeText extends FakeNode {
  data: string;
  constructor(data: string, ownerDocument: FakeDocument) {
    super(3, "#text", ownerDocument);
    this.data = data;
  }
  get nodeValue() { return this.data; }
  set nodeValue(v: string) { this.data = v; }
  get textContent() { return this.data; }
  set textContent(v: string) { this.data = v; }
}

class FakeComment extends FakeNode {
  data: string;
  constructor(data: string, ownerDocument: FakeDocument) {
    super(8, "#comment", ownerDocument);
    this.data = data;
  }
  get nodeValue() { return this.data; }
  set nodeValue(v: string) { this.data = v; }
  get textContent() { return ""; }
}

class FakeFragment extends FakeNode {
  constructor(ownerDocument: FakeDocument) {
    super(11, "#document-fragment", ownerDocument);
  }
}

const elementValues = new WeakMap<FakeElement, string>();
const elementDefaultValues = new WeakMap<FakeElement, string>();

class FakeElement extends FakeNode {
  tagName: string;
  attributes = new Map<string, string>();
  disabled = false;
  selected = false;
  type = "";
  style: Record<string, string> = {};

  constructor(tagName: string, ownerDocument: FakeDocument) {
    super(1, tagName.toUpperCase(), ownerDocument);
    this.tagName = tagName.toUpperCase();
  }

  get className() { return this.attributes.get("class") ?? ""; }
  set className(v: string) { this.attributes.set("class", v); }

  get defaultValue() { return elementDefaultValues.get(this) ?? ""; }
  set defaultValue(val: string) {
    const str = String(val ?? "");
    elementDefaultValues.set(this, str);
    if (this.tagName === "TEXTAREA" && !elementValues.has(this)) {
      this.textContent = str;
    }
  }

  get value(): string {
    if (this.tagName === "OPTION") return elementValues.get(this) ?? this.textContent;
    if (this.tagName === "SELECT") {
      const opts = this.options;
      const chosen = opts.find((o) => o.selected) ?? opts[0];
      return chosen ? chosen.value : "";
    }
    if (this.tagName === "TEXTAREA" || this.tagName === "INPUT") {
      return elementValues.get(this) ?? elementDefaultValues.get(this) ?? "";
    }
    return elementValues.get(this) ?? "";
  }

  set value(val: string) {
    const str = String(val ?? "");
    if (this.tagName === "SELECT") {
      for (const opt of this.options) opt.selected = opt.value === str;
      return;
    }
    elementValues.set(this, str);
  }

  get options(): FakeElement[] {
    const out: FakeElement[] = [];
    const walk = (n: FakeNode) => {
      for (const c of n.childNodes) {
        if (c instanceof FakeElement) {
          if (c.tagName === "OPTION") out.push(c);
          walk(c);
        }
      }
    };
    walk(this);
    return out;
  }

  setAttribute(name: string, val: string) {
    const str = String(val);
    this.attributes.set(name, str);
    if (name === "value") this.value = str;
    if (name === "disabled") this.disabled = true;
    if (name === "type") this.type = str;
  }

  getAttribute(name: string) {
    if (name === "disabled") return this.disabled ? "" : null;
    return this.attributes.get(name) ?? null;
  }

  removeAttribute(name: string) {
    this.attributes.delete(name);
    if (name === "disabled") this.disabled = false;
  }
}

class FakeIFrameElement extends FakeElement {}

class FakeDocument extends FakeNode {
  activeElement: FakeElement | null = null;
  documentElement: FakeElement;
  head: FakeElement;
  body: FakeElement;
  defaultView = globalThis;
  oninput = null;
  onchange = null;

  constructor() {
    super(9, "#document", null as unknown as FakeDocument);
    this.ownerDocument = this;
    this.documentElement = new FakeElement("html", this);
    this.head = new FakeElement("head", this);
    this.body = new FakeElement("body", this);
    this.documentElement.appendChild(this.head);
    this.documentElement.appendChild(this.body);
  }

  createElement(tag: string) { return new FakeElement(tag, this); }
  createElementNS(_ns: string, tag: string) { return new FakeElement(tag, this); }
  createTextNode(text: string) { return new FakeText(text, this); }
  createComment(text: string) { return new FakeComment(text, this); }
  createDocumentFragment() { return new FakeFragment(this); }
}

function findAll(root: FakeNode, pred: (el: FakeElement) => boolean): FakeElement[] {
  const out: FakeElement[] = [];
  for (const child of root.childNodes) {
    if (child instanceof FakeElement) {
      if (pred(child)) out.push(child);
      out.push(...findAll(child, pred));
    }
  }
  return out;
}

function findOne(root: FakeNode, pred: (el: FakeElement) => boolean, label: string): FakeElement {
  const hits = findAll(root, pred);
  if (!hits.length) throw Error(`Missing element: ${label}`);
  return hits[0];
}

function isDisabled(el: FakeElement): boolean {
  let cur: FakeNode | null = el;
  while (cur instanceof FakeElement) {
    if (cur.disabled) return true;
    cur = cur.parentNode;
  }
  return false;
}

function click(el: FakeElement) {
  if (isDisabled(el)) throw Error(`Cannot click disabled: ${el.textContent}`);
  el.dispatchEvent(new FakeEvent("click", { bubbles: true, cancelable: true }));
}

function setValue(el: FakeElement, next: string) {
  const desc = Object.getOwnPropertyDescriptor(FakeElement.prototype, "value");
  desc?.set?.call(el, next);
  if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
    el.dispatchEvent(new FakeEvent("input", { bubbles: true }));
  }
  el.dispatchEvent(new FakeEvent("change", { bubbles: true }));
}

async function flush(turns = 10) {
  for (let i = 0; i < turns; i++) {
    await new Promise((r) => setTimeout(r, 0));
  }
}

function stubIndexedDB() {
  vi.stubGlobal("indexedDB", {
    open: vi.fn(() => {
      const req: {
        result: unknown;
        onsuccess: (() => void) | null;
      } = { result: null, onsuccess: null };
      req.result = {
        close: vi.fn(),
        createObjectStore: vi.fn(),
        transaction: () => {
          const tx: {
            oncomplete: (() => void) | null;
            objectStore: () => { get: () => { result: unknown } };
          } = {
            oncomplete: null,
            objectStore: () => ({
              get: () => {
                queueMicrotask(() => tx.oncomplete?.());
                return { result: { enabled: true, note: "", votes: {} } };
              },
            }),
          };
          return tx;
        },
      };
      queueMicrotask(() => req.onsuccess?.());
      return req;
    }),
  });
}

describe("FilmMaker (pure-2D Faceless Story Studio)", () => {
  let doc: FakeDocument;
  let container: FakeElement;
  let root: Root | null = null;

  beforeEach(() => {
    doc = new FakeDocument();
    container = doc.createElement("div");
    doc.body.appendChild(container);
    vi.stubGlobal("document", doc);
    vi.stubGlobal("window", globalThis);
    vi.stubGlobal("HTMLElement", FakeElement);
    vi.stubGlobal("HTMLIFrameElement", FakeIFrameElement);
    vi.stubGlobal("Element", FakeElement);
    vi.stubGlobal("Node", FakeNode);
    stubIndexedDB();
  });

  afterEach(async () => {
    if (root) {
      await act(async () => {
        root?.unmount();
      });
      root = null;
    }
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  afterAll(() => {
    if (!hadDocument) {
      delete (globalThis as { document?: unknown }).document;
      delete (globalThis as { window?: unknown }).window;
    }
  });

  async function mount(initial = "The locker opens at 2am") {
    const back = vi.fn();
    const finish = vi.fn<(draft: Draft, file: File) => Promise<void>>(async () => {});
    await act(async () => {
      root = createRoot(container as unknown as HTMLElement);
      root.render(
        <FilmMaker owner="tester" initial={initial} back={back} finish={finish} />,
      );
    });
    return { back, finish };
  }

  it("opens a local script and voiceover without sending any media to a server", async () => {
    const network = vi.fn();
    vi.stubGlobal("fetch", network);
    vi.stubGlobal("OfflineAudioContext", class {
      async decodeAudioData() {
        return {
          sampleRate: 44100, duration: 2, length: 88200, numberOfChannels: 1,
          getChannelData: () => new Float32Array(88200),
        };
      }
    });
    const {finish} = await mount("The train stopped just outside the station.");
    const button = (text: string) => findOne(container, (el) =>
      el.tagName === "BUTTON" && el.textContent.includes(text), text);
    act(() => click(button("Use local storyboard")));
    const wav = findOne(container, el => el.getAttribute("aria-label") === "Your voiceover", "wav");
    Object.assign(wav, {files:[new File(["RIFF0000WAVE"], "local.wav", {type:"audio/wav"})]});
    act(() => { wav.dispatchEvent(new FakeEvent("change", { bubbles: true })); });
    expect(isDisabled(button("Queue Cloud Render"))).toBe(true);
    await act(async () => {
      click(button("Open local preview"));
      await flush();
    });
    expect(finish).toHaveBeenCalledOnce();
    expect(finish.mock.calls[0][0].storyboard?.voiceProvider).toBe("Your recording");
    expect(finish.mock.calls[0][0].narration?.aligned).toBe(false);
    expect(finish.mock.calls[0][1].size).toBe(176444);
    expect(network).not.toHaveBeenCalled();
  });

  it("contains zero imports or references to Three.js / three-scenes / loadStage", () => {
    const src = readFileSync(join(__dirname, "FilmMaker.tsx"), "utf8");
    expect(src).not.toMatch(/three-scenes/);
    expect(src).not.toMatch(/loadStage/);
    expect(src).not.toMatch(/from\s+["']\.\/stage["']/);
    expect(src).not.toMatch(/from\s+["']three["']/);
  });

  it("renders style cards, niche/goal chips, ending defaults, and image tier cost pill", async () => {
    const html = renderToStaticMarkup(
      <FilmMaker owner="tester" initial="Belt 4" back={() => {}} finish={async () => {}} />,
    );
    expect(html).toContain("Noir Thriller");
    expect(html).toContain("Cutaway Explainer");
    expect(html).toContain("Editorial Collage");
    expect(html).toContain("XPERIMENT · Hostel Diary");
    expect(html).toContain("Standard · FLUX.2 Klein");
    expect(html).toContain("Budget · FLUX.1 Schnell");
    expect(html).toContain("Graphic cards only");
    expect(html).toContain('aria-label="Story idea"');

    await mount("Belt 4");

    const diaryStyleBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.includes("XPERIMENT · Hostel Diary") &&
        el.textContent.includes("1st-person flash diary"),
      "XPERIMENT · Hostel Diary style button",
    );
    act(() => click(diaryStyleBtn));
    expect(diaryStyleBtn.getAttribute("aria-pressed")).toBe("true");
    const diaryNicheBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.trim() === "XPERIMENT · Hostel Diary",
      "XPERIMENT · Hostel Diary niche chip",
    );
    expect(diaryNicheBtn.getAttribute("aria-pressed")).toBe("true");

    const cutawayBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Cutaway Explainer"),
      "Cutaway Explainer button",
    );
    act(() => click(cutawayBtn));
    expect(cutawayBtn.getAttribute("aria-pressed")).toBe("true");

    const standaloneBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Standalone Twist"),
      "Standalone Twist button",
    );
    expect(standaloneBtn.getAttribute("aria-pressed")).toBe("true");

    const budgetBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Budget · FLUX.1 Schnell"),
      "Budget tier button",
    );
    act(() => click(budgetBtn));
    const pill = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Estimated cost and credits",
      "cost pill",
    );
    expect(pill.textContent).toContain("200 cr");

    const byoBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Graphic cards only"),
      "Graphic cards button",
    );
    act(() => click(byoBtn));
    expect(pill.textContent).toContain("100 cr");
  });

  it("shows API error + offline draft fallback button when /api/edit/faceless fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ error: "API key not configured" }), {
          status: 503,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await mount("hidden locker key");
    const writeBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Write viral story"),
      "Write viral story button",
    );
    await act(async () => {
      click(writeBtn);
      await flush(12);
    });

    const alert = findOne(
      container,
      (el) => el.getAttribute("role") === "alert",
      "error alert",
    );
    expect(alert.textContent).toContain("API key not configured");

    const offlineBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Use offline story draft"),
      "Use offline story draft button",
    );
    act(() => click(offlineBtn));

    expect(container.textContent).toContain("Storyboard, 2D stills & voice");
    expect(container.textContent).toContain("2D Keyframes (0/6 ready)");
  });

  it("writes story, generates images in parallel batches of 2, redraws single frame, narrates, and saves storyboard draft", async () => {
    const plan = buildFallbackStoryPlan({
      topic: "the wrong suitcase at Belt 4",
      style: "noir_thriller",
      endingType: "cliffhanger_ab",
      imageTier: "budget",
      keyframeCount: 6,
    });
    plan.fallback = false;

    let activeImageCalls = 0;
    let maxConcurrentImageCalls = 0;
    const imageRequests: Array<{ frameId: string; forceRefresh: boolean }> = [];
    let storyRequestBody: Record<string, unknown> | null = null;
    let narrationRequestBody: Record<string, unknown> | null = null;

    const fakeDataUrl = (id: string) =>
      `data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+${id}==`;

    vi.stubGlobal(
      "OfflineAudioContext",
      vi.fn(function () {
        return {
          decodeAudioData: vi.fn(async () => ({ duration: 22.5 })),
        };
      }),
    );

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/edit/faceless") {
          storyRequestBody = JSON.parse(String(init?.body ?? "{}"));
          return new Response(JSON.stringify(plan), {
            status: 200,
            headers: { "Content-Type": "application/json", "X-Riv-Image-Previews": "enabled" },
          });
        }
        if (url === "/api/edit/faceless/images") {
          const body = JSON.parse(String(init?.body ?? "{}"));
          imageRequests.push({
            frameId: body.frameId,
            forceRefresh: Boolean(body.forceRefresh),
          });
          if (body.frameId === "k6" && imageRequests.length === 6) {
            return new Response("{}", { status: 503 });
          }
          activeImageCalls += 1;
          maxConcurrentImageCalls = Math.max(
            maxConcurrentImageCalls,
            activeImageCalls,
          );
          await new Promise((r) => setTimeout(r, 10));
          activeImageCalls -= 1;
          return new Response(
            JSON.stringify({
              frameId: body.frameId,
              dataUrl: fakeDataUrl(body.frameId + (body.forceRefresh ? "R" : "")),
              mimeType: "image/png",
              model: body.model,
              promptHash: "hash-" + body.frameId,
              costUsd: 0.003,
              cached: false,
              fallback: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url === "/api/edit/narration") {
          narrationRequestBody = JSON.parse(String(init?.body ?? "{}"));
          return new Response(new Blob([new Uint8Array(64)], { type: "audio/wav" }), {
            status: 200,
            headers: {
              "Content-Type": "audio/wav",
              "X-Riv-Voice": "HeyGen Turbo Free (bram)",
              "X-Riv-Timing-Ms": "",
            },
          });
        }
        throw Error("Unexpected URL: " + url);
      }),
    );

    const { finish } = await mount("Belt 4");

    // Configure Part # and Budget tier
    const partInput = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Part number",
      "Part number input",
    );
    act(() => setValue(partInput, "2"));

    const budgetBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Budget · FLUX.1 Schnell"),
      "Budget tier button",
    );
    act(() => click(budgetBtn));

    const writeBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Write viral story"),
      "Write viral story button",
    );
    await act(async () => {
      click(writeBtn);
      await flush(12);
    });

    expect(storyRequestBody).toMatchObject({
      mode: "story",
      style: "noir_thriller",
      endingType: "cliffhanger_ab",
      partNumber: 2,
      imageTier: "budget",
      keyframeCount: 6,
    });

    // Generate all 6 visuals in parallel batches of 2
    const genAllBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Generate all visuals"),
      "Generate all visuals button",
    );
    await act(async () => {
      click(genAllBtn);
      await new Promise((r) => setTimeout(r, 120));
      await flush(10);
    });

    expect(imageRequests).toHaveLength(6);
    expect(maxConcurrentImageCalls).toBe(2);
    expect(container.textContent).toContain("2D Keyframes (5/6 ready)");
    expect(genAllBtn.textContent).toContain("Generate missing visuals");
    await act(async () => {
      click(genAllBtn);
      await new Promise((r) => setTimeout(r, 40));
    });
    expect(imageRequests.slice(6)).toEqual([{ frameId: "k6", forceRefresh: false }]);
    expect(container.textContent).toContain("2D Keyframes (6/6 ready)");
    expect(isDisabled(genAllBtn)).toBe(true);

    // One controller owns the redraw until cancellation finishes.
    const redrawK1 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Redraw Scene 1",
      "Redraw Scene 1 button",
    );
    act(() => click(redrawK1));
    expect(isDisabled(findOne(container, (el) => el.getAttribute("aria-label") === "Redraw Scene 2", "second redraw"))).toBe(true);
    await act(async () => {
      click(findOne(container, (el) => el.tagName === "BUTTON" && el.textContent === "Cancel", "cancel redraw"));
      await new Promise((r) => setTimeout(r, 35));
    });
    expect(isDisabled(redrawK1)).toBe(false);

    // Redraw ONLY k2 with forceRefresh: true
    const redrawK2 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Redraw Scene 2",
      "Redraw Scene 2 button",
    );
    await act(async () => {
      click(redrawK2);
      await new Promise((r) => setTimeout(r, 40));
      await flush(10);
    });

    expect(imageRequests).toHaveLength(9);
    expect(imageRequests[8]).toEqual({ frameId: "k2", forceRefresh: true });

    // Pick voice and finish
    const voiceSelect = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Narration voice",
      "Narration voice select",
    );
    act(() => setValue(voiceSelect, "nadine"));

    const previewBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" && el.textContent.includes("Generate voice & preview"),
      "Generate voice & preview button",
    );
    await act(async () => {
      click(previewBtn);
      await flush(16);
    });

    expect(narrationRequestBody).toMatchObject({ voice: "nadine" });
    expect(finish).toHaveBeenCalledTimes(1);
    const [savedDraft, savedFile] = finish.mock.calls[0];
    expect(savedDraft.skill).toBe("Faceless");
    expect(savedDraft.storyboard).toBeDefined();
    expect(Object.keys(savedDraft.storyboard!.frames)).toHaveLength(6);
    expect(savedDraft.storyboard!.frames.k2).toContain("k2R==");
    expect(savedDraft.storyboard!.duration).toBe(22.5);
    expect(savedDraft.storyboard!.voiceProvider).toBe("HeyGen Turbo Free (bram)");
    expect(savedDraft.history[0].length).toBe(plan.beats.length);
    expect(savedDraft.history[0][0].beatId).toBe(plan.beats[0].id);
    expect(savedFile.type).toBe("audio/wav");
  });

  it("allows skipping AI images straight to voice & preview in Graphic cards only mode", async () => {
    const plan = buildFallbackStoryPlan({
      topic: "why subscriptions sneak up",
      style: "editorial_collage",
      imageTier: "byo",
      keyframeCount: 6,
    });
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/edit/faceless") {
        return new Response(JSON.stringify(plan), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/edit/narration") {
        return new Response(new Blob([new Uint8Array(64)], { type: "audio/wav" }), {
          status: 200,
          headers: {
            "Content-Type": "audio/wav",
            "X-Riv-Voice": "HeyGen Turbo Free (bram)",
          },
        });
      }
      throw Error("Should not call image API in byo mode: " + url);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal(
      "OfflineAudioContext",
      vi.fn(function () {
        return { decodeAudioData: vi.fn(async () => ({ duration: 18 })) };
      }),
    );

    const { finish } = await mount("subscription math");
    act(() =>
      click(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.includes("Graphic cards only"),
          "Graphic cards only button",
        ),
      ),
    );
    await act(async () => {
      click(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.includes("Write viral story"),
          "Write viral story button",
        ),
      );
      await flush(12);
    });

    expect(container.textContent).toContain("Graphic cards mode ($0 images)");
    await act(async () => {
      click(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" && el.textContent.includes("Generate voice & preview"),
          "Generate voice & preview button",
        ),
      );
      await flush(14);
    });

    expect(finish).toHaveBeenCalledTimes(1);
    expect(Object.keys(finish.mock.calls[0][0].storyboard!.frames)).toHaveLength(0);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("aligns FacelessMaker and Studio stylesheets to the Dark Creative Studio palette", () => {
    const makerCss = readFileSync(join(__dirname, "FacelessMaker.module.css"), "utf8");
    const studioCss = readFileSync(join(__dirname, "studio.module.css"), "utf8");
    for (const cssText of [makerCss, studioCss]) {
      expect(cssText).toContain("#0E0F12");
      expect(cssText).toContain("#15171C");
      expect(cssText).toContain("#1D2028");
      expect(cssText).toContain("#F2EFE9");
      expect(cssText).toContain("#4D74FF");
      expect(cssText).toContain("#E8A849");
      expect(cssText).toContain("color-scheme: dark");
    }
  });

  it("queues optional Cloud Render via POST /api/proxy/api/v1/faceless/jobs, checks status, and stays non-blocking on error", async () => {
    const plan = buildFallbackStoryPlan({
      topic: "shipping v1 from hostel bunk 4B",
      style: "xperiment_diary",
      niche: "xperiment_diary",
      imageTier: "budget",
      keyframeCount: 6,
    });
    plan.keyframes = plan.keyframes.slice(0, 3);
    let cloudPostBody: Record<string, unknown> | null = null;
    let statusGetCalls = 0;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/edit/faceless") {
          return new Response(JSON.stringify(plan), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url === "/api/proxy/api/v1/faceless/jobs" && init?.method === "POST") {
          cloudPostBody = JSON.parse(String(init.body ?? "{}"));
          return new Response(
            JSON.stringify({
              job_id: "job-42",
              status: "queued",
              credits_reserved: 200,
            }),
            { status: 202, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url === "/api/proxy/api/v1/faceless/jobs/job-42" && init?.method === "GET") {
          statusGetCalls += 1;
          return new Response(
            JSON.stringify({
              job_id: "job-42",
              status: "rendering",
              credits_reserved: 200,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        throw Error("Unexpected URL: " + url);
      }),
    );

    await mount("shipping v1 from hostel bunk 4B");

    const diaryBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.includes("XPERIMENT · Hostel Diary") &&
        el.textContent.includes("1st-person flash diary"),
      "XPERIMENT style button",
    );
    act(() => click(diaryBtn));

    const budgetBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Budget · FLUX.1 Schnell"),
      "Budget tier button",
    );
    act(() => click(budgetBtn));

    await act(async () => {
      click(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.includes("Write viral story"),
          "Write viral story button",
        ),
      );
      await flush(12);
    });

    const queueBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Queue Cloud Render"),
      "Queue Cloud Render button",
    );
    await act(async () => {
      click(queueBtn);
      await flush(12);
    });

    expect(container.textContent).not.toContain("Generate all visuals");
    expect(cloudPostBody).toMatchObject({
      voice: "bram",
      idempotency_key: expect.any(String),
      topic: "shipping v1 from hostel bunk 4B",
      script: plan.script,
      style: "xperiment_diary",
      niche: "xperiment_diary",
      goal: "max_views",
      ending_type: "standalone_twist",
      language: "en",
      part_number: 1,
      previous_choice: "",
      image_model: "black-forest-labs/flux.1-schnell",
      keyframe_count: 4,
      include_images: true,
    });

    const statusBar = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Cloud render job status",
      "Cloud render status bar",
    );
    expect(statusBar.textContent).toContain("Queued (job-42)");
    expect(statusBar.textContent).toContain("200 credits reserved");

    const checkBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Check status"),
      "Check status button",
    );
    await act(async () => {
      click(checkBtn);
      await flush(12);
    });

    expect(statusGetCalls).toBe(1);
    expect(statusBar.textContent).toContain("Rendering (job-42)");

    // Simulate cloud queue 503 failure: non-blocking notice reassures $0 browser export is ready
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ detail: "Worker queue paused" }), {
          status: 503,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    await act(async () => {
      click(queueBtn);
      await flush(12);
    });
    expect(container.textContent).toContain("$0 browser export is ready right here");
    const primaryExportBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.includes("Generate voice & preview"),
      "Primary browser export button",
    );
    expect(isDisabled(primaryExportBtn)).toBe(false);
  });
});
