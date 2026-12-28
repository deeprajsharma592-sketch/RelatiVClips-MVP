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
import type { Draft } from "./storage";

const drawThreeMock = vi.hoisted(() => vi.fn(() => true));
const disposeThreeMock = vi.hoisted(() => vi.fn());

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

vi.mock("./three-scenes", () => ({
  drawThree: drawThreeMock,
  disposeThree: disposeThreeMock,
}));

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

  get parentElement(): FakeElement | null {
    return this.parentNode instanceof FakeElement ? this.parentNode : null;
  }

  get firstChild(): FakeNode | null {
    return this.childNodes[0] ?? null;
  }

  get lastChild(): FakeNode | null {
    return this.childNodes[this.childNodes.length - 1] ?? null;
  }

  get nextSibling(): FakeNode | null {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 ? (this.parentNode.childNodes[idx + 1] ?? null) : null;
  }

  get previousSibling(): FakeNode | null {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx > 0 ? (this.parentNode.childNodes[idx - 1] ?? null) : null;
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
    if (!ref) {
      this.childNodes.push(node);
    } else {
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

  contains(other: FakeNode | null): boolean {
    let cur: FakeNode | null = other;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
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
    if (!path.includes(this.ownerDocument)) {
      path.push(this.ownerDocument);
    }
    for (const node of path) {
      if (event.isPropagationStopped) break;
      event.currentTarget = node;
      const set = node.listeners.get(event.type);
      if (set) {
        for (const fn of [...set]) {
          fn(event);
        }
      }
      if (!event.bubbles) break;
    }
    return !event.defaultPrevented;
  }

  get textContent(): string {
    return this.childNodes.map((c) => c.textContent).join("");
  }

  set textContent(value: string) {
    for (const child of [...this.childNodes]) {
      child.parentNode = null;
    }
    this.childNodes = [];
    if (value) {
      this.appendChild(this.ownerDocument.createTextNode(value));
    }
  }
}

class FakeText extends FakeNode {
  data: string;

  constructor(data: string, ownerDocument: FakeDocument) {
    super(3, "#text", ownerDocument);
    this.data = data;
  }

  get nodeValue(): string {
    return this.data;
  }

  set nodeValue(value: string) {
    this.data = value;
  }

  get textContent(): string {
    return this.data;
  }

  set textContent(value: string) {
    this.data = value;
  }
}

class FakeComment extends FakeNode {
  data: string;

  constructor(data: string, ownerDocument: FakeDocument) {
    super(8, "#comment", ownerDocument);
    this.data = data;
  }

  get nodeValue(): string {
    return this.data;
  }

  set nodeValue(value: string) {
    this.data = value;
  }

  get textContent(): string {
    return "";
  }
}

class FakeFragment extends FakeNode {
  constructor(ownerDocument: FakeDocument) {
    super(11, "#document-fragment", ownerDocument);
  }
}

const elementValues = new WeakMap<FakeElement, string>();
const elementDefaultValues = new WeakMap<FakeElement, string>();
const elementChecked = new WeakMap<FakeElement, boolean>();

function createFakeCanvasContext(canvas: FakeElement) {
  let fill = "#000000";
  const gradient = { addColorStop: () => {} };
  const target: Record<string, unknown> = {
    canvas,
    get fillStyle() {
      return fill;
    },
    set fillStyle(val: string) {
      fill = String(val);
    },
    createLinearGradient: () => gradient,
    createRadialGradient: () => gradient,
    measureText: (s: string) => ({ width: s.length * 10 }),
    getImageData: (_x: number, _y: number, w: number, h: number) => {
      const data = new Uint8ClampedArray(w * h * 4);
      const seed = (fill.length * 37 + canvas.width) % 180;
      for (let i = 0; i < data.length; i += 4) {
        data[i] = (seed + (i % 40)) % 255;
        data[i + 1] = 90;
        data[i + 2] = 130;
        data[i + 3] = 255;
      }
      return { data };
    },
  };
  return new Proxy(target, {
    get(obj, prop) {
      if (prop in obj) return Reflect.get(obj, prop);
      return () => {};
    },
    set(obj, prop, val) {
      obj[String(prop)] = val;
      return true;
    },
  });
}

class FakeElement extends FakeNode {
  tagName: string;
  attributes = new Map<string, string>();
  disabled = false;
  selected = false;
  rows = 2;
  maxLength = -1;
  placeholder = "";
  type = "";
  width = 300;
  height = 150;
  style = new Proxy<Record<string, string>>({} as Record<string, string>, {
    get(target, prop) {
      if (prop === "setProperty") {
        return (k: string, v: string) => {
          target[k] = v;
        };
      }
      if (prop === "removeProperty") {
        return (k: string) => {
          delete target[k];
        };
      }
      return target[String(prop)] ?? "";
    },
    set(target, prop, value) {
      target[String(prop)] = String(value);
      return true;
    },
  });

  constructor(tagName: string, ownerDocument: FakeDocument) {
    super(1, tagName.toUpperCase(), ownerDocument);
    this.tagName = tagName.toUpperCase();
  }

  get className(): string {
    return this.attributes.get("class") ?? "";
  }

  set className(value: string) {
    this.attributes.set("class", value);
  }

  get defaultValue(): string {
    return elementDefaultValues.get(this) ?? "";
  }

  set defaultValue(val: string) {
    const str = String(val ?? "");
    elementDefaultValues.set(this, str);
    if (this.tagName === "TEXTAREA" && !elementValues.has(this)) {
      this.textContent = str;
    }
  }

  get value(): string {
    if (this.tagName === "OPTION") {
      return elementValues.get(this) ?? this.textContent;
    }
    if (this.tagName === "SELECT") {
      const opts = this.options;
      const chosen = opts.find((opt) => opt.selected) ?? opts[0];
      return chosen ? chosen.value : "";
    }
    if (this.tagName === "TEXTAREA") {
      return elementValues.get(this) ?? (elementDefaultValues.get(this) ?? "");
    }
    return elementValues.get(this) ?? "";
  }

  set value(val: string) {
    const str = String(val ?? "");
    if (this.tagName === "SELECT") {
      for (const opt of this.options) {
        opt.selected = opt.value === str;
      }
      return;
    }
    elementValues.set(this, str);
  }

  get checked(): boolean {
    return elementChecked.get(this) ?? false;
  }

  set checked(val: boolean) {
    elementChecked.set(this, Boolean(val));
  }

  get options(): FakeElement[] {
    const out: FakeElement[] = [];
    const walk = (n: FakeNode) => {
      for (const child of n.childNodes) {
        if (child instanceof FakeElement) {
          if (child.tagName === "OPTION") out.push(child);
          walk(child);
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
    if (name === "placeholder") this.placeholder = str;
    if (name === "type") this.type = str;
  }

  getAttribute(name: string): string | null {
    if (name === "disabled") return this.disabled ? "" : null;
    return this.attributes.get(name) ?? null;
  }

  hasAttribute(name: string): boolean {
    if (name === "disabled") return this.disabled;
    return this.attributes.has(name);
  }

  removeAttribute(name: string) {
    this.attributes.delete(name);
    if (name === "disabled") this.disabled = false;
  }

  focus() {
    this.ownerDocument.activeElement = this;
  }

  blur() {
    if (this.ownerDocument.activeElement === this) {
      this.ownerDocument.activeElement = null;
    }
  }

  getContext(contextId: string) {
    if (this.tagName === "CANVAS" && contextId === "2d") {
      return createFakeCanvasContext(this);
    }
    return null;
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

  createElement(tagName: string): FakeElement {
    return new FakeElement(tagName, this);
  }

  createElementNS(_ns: string, tagName: string): FakeElement {
    return new FakeElement(tagName, this);
  }

  createTextNode(text: string): FakeText {
    return new FakeText(text, this);
  }

  createComment(text: string): FakeComment {
    return new FakeComment(text, this);
  }

  createDocumentFragment(): FakeFragment {
    return new FakeFragment(this);
  }
}

function findAll(
  root: FakeNode,
  predicate: (el: FakeElement) => boolean,
): FakeElement[] {
  const results: FakeElement[] = [];
  for (const child of root.childNodes) {
    if (child instanceof FakeElement) {
      if (predicate(child)) results.push(child);
      results.push(...findAll(child, predicate));
    }
  }
  return results;
}

function findOne(
  root: FakeNode,
  predicate: (el: FakeElement) => boolean,
  description: string,
): FakeElement {
  const matches = findAll(root, predicate);
  if (!matches.length) {
    throw Error("Unable to find element: " + description);
  }
  return matches[0];
}

function isControlDisabled(el: FakeElement): boolean {
  let cur: FakeNode | null = el;
  while (cur instanceof FakeElement) {
    if (cur.disabled) return true;
    cur = cur.parentNode;
  }
  return false;
}

function clickElement(el: FakeElement) {
  if (isControlDisabled(el)) {
    throw Error("Cannot click disabled control: " + el.textContent);
  }
  el.dispatchEvent(new FakeEvent("click", { bubbles: true, cancelable: true }));
}

async function settleAsync(turns = 8) {
  for (let i = 0; i < turns; i++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

function setControlValue(el: FakeElement, nextValue: string) {
  if (isControlDisabled(el)) {
    throw Error("Cannot change disabled control: " + (el.getAttribute("aria-label") ?? el.tagName));
  }
  const protoDescriptor = Object.getOwnPropertyDescriptor(
    FakeElement.prototype,
    "value",
  );
  protoDescriptor?.set?.call(el, nextValue);
  if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
    el.dispatchEvent(new FakeEvent("input", { bubbles: true }));
  }
  el.dispatchEvent(new FakeEvent("change", { bubbles: true }));
}

function stubIndexedDB(tasteRecord?: unknown) {
  const open = vi.fn(() => {
    const req: {
      result: unknown;
      error: unknown;
      onupgradeneeded: (() => void) | null;
      onsuccess: (() => void) | null;
      onerror: (() => void) | null;
    } = {
      result: null,
      error: null,
      onupgradeneeded: null,
      onsuccess: null,
      onerror: null,
    };
    const db = {
      close: vi.fn(),
      createObjectStore: vi.fn(),
      transaction: () => {
        const tx: {
          error: unknown;
          oncomplete: (() => void) | null;
          onabort: (() => void) | null;
          objectStore: () => {
            get: (key: string) => { result: unknown };
          };
        } = {
          error: null,
          oncomplete: null,
          onabort: null,
          objectStore: () => ({
            get: (key: string) => {
              const storeReq = {
                result: key === "taste" ? tasteRecord : undefined,
              };
              queueMicrotask(() => tx.oncomplete?.());
              return storeReq;
            },
          }),
        };
        return tx;
      },
    };
    req.result = db;
    queueMicrotask(() => req.onsuccess?.());
    return req;
  });
  vi.stubGlobal("indexedDB", { open });
}

function wavBlob() {
  return new Blob([new Uint8Array(64)], { type: "audio/wav" });
}

const sampleDirection = {
  story: "A single missed signal halts the morning network.",
  look: "Cool dusk slate shifting into warm brass telemetry.",
  reviewCount: 2,
  script:
    "When one signal fails, trains stack across the city.",
  beats: [
    {
      text: "When one signal fails,",
      kind: "city" as const,
      camera: "wide" as const,
      reason: "Establish the stalled metro grid.",
    },
    {
      text: "trains stack across the city.",
      kind: "rail" as const,
      camera: "track" as const,
      reason: "Show backed-up commuter lines.",
    },
  ],
};

describe("FilmMaker", () => {
  let doc: FakeDocument;
  let container: FakeElement;
  let root: Root | null = null;

  beforeEach(() => {
    (
      globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
    ).IS_REACT_ACT_ENVIRONMENT = true;
    doc = new FakeDocument();
    container = doc.createElement("div");
    doc.body.appendChild(container);
    vi.stubGlobal("document", doc);
    vi.stubGlobal("window", globalThis);
    vi.stubGlobal("HTMLElement", FakeElement);
    vi.stubGlobal("HTMLIFrameElement", FakeIFrameElement);
    vi.stubGlobal("Element", FakeElement);
    vi.stubGlobal("Node", FakeNode);
    vi.stubGlobal("Path2D", class {});
    drawThreeMock.mockClear();
    disposeThreeMock.mockClear();
    stubIndexedDB({ note: "Tight pacing", votes: {}, enabled: true });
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

  async function mount(props: {
    owner?: string;
    initial: string;
    back?: () => void;
    finish?: (draft: Draft, file: File) => Promise<void>;
  }) {
    const back = vi.fn(props.back);
    const finish = vi.fn<(draft: Draft, file: File) => Promise<void>>(
      props.finish ?? (async () => {}),
    );
    await act(async () => {
      root = createRoot(container as unknown as HTMLElement);
      root.render(
        <FilmMaker
          owner={props.owner ?? "tester"}
          initial={props.initial}
          back={back}
          finish={finish}
        />,
      );
    });
    return { back, finish };
  }

  it("defaults to topic mode for < 4 words and script mode for >= 4 words", async () => {
    const topicHtml = renderToStaticMarkup(
      <FilmMaker
        owner="tester"
        initial="Delayed city train"
        back={() => {}}
        finish={async () => {}}
      />,
    );
    expect(topicHtml).toContain('aria-label="Film topic"');
    expect(topicHtml).toContain("Delayed city train");

    const scriptHtml = renderToStaticMarkup(
      <FilmMaker
        owner="tester"
        initial="Before the city stirs."
        back={() => {}}
        finish={async () => {}}
      />,
    );
    expect(scriptHtml).toContain('aria-label="Narration script"');
    expect(scriptHtml).toContain("Before the city stirs.");

    await mount({ initial: "Short topic" });
    const myScriptBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.trim() === "My script",
      "My script button",
    );
    const writeForMeBtn = findOne(
      container,
      (el) => el.tagName === "BUTTON" && el.textContent.trim() === "Write for me",
      "Write for me button",
    );
    expect(writeForMeBtn.getAttribute("aria-pressed")).toBe("true");
    expect(myScriptBtn.getAttribute("aria-pressed")).toBe("false");

    const topicArea = findOne(
      container,
      (el) => el.tagName === "TEXTAREA",
      "textarea",
    );
    expect(topicArea.getAttribute("aria-label")).toBe("Film topic");
    expect(topicArea.value).toBe("Short topic");

    act(() => {
      clickElement(myScriptBtn);
    });
    expect(myScriptBtn.getAttribute("aria-pressed")).toBe("true");
    expect(writeForMeBtn.getAttribute("aria-pressed")).toBe("false");
    const scriptArea = findOne(
      container,
      (el) => el.tagName === "TEXTAREA",
      "script textarea",
    );
    expect(scriptArea.getAttribute("aria-label")).toBe("Narration script");

    const planBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.includes("Plan shots with Riv GO"),
      "Plan shots button",
    );
    expect(isControlDisabled(planBtn)).toBe(true);

    act(() => {
      setControlValue(scriptArea, "Only three words");
    });
    expect(isControlDisabled(planBtn)).toBe(true);

    act(() => {
      setControlValue(scriptArea, "Four spoken words work");
    });
    expect(isControlDisabled(planBtn)).toBe(false);
  });

  it("plans shots, supports physical/2D beat edits, narrates, runs editNarration & critique, and finishes with 3D shots", async () => {
    const decodeAudioData = vi.fn(async () => ({ duration: 4.8 }));
    vi.stubGlobal(
      "OfflineAudioContext",
      vi.fn(function () {
        return { decodeAudioData };
      }),
    );

    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/edit/faceless") {
        return new Response(JSON.stringify(sampleDirection), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/edit/narration") {
        // 9 words in sampleDirection.script
        return new Response(wavBlob(), {
          status: 200,
          headers: {
            "Content-Type": "audio/wav",
            "X-Riv-Voice": "HeyGen Voice Turbo Free / nadine",
            "X-Riv-Timing-Ms": "0,400,800,1300,1900,2500,3100,3700,4200",
          },
        });
      }
      throw Error("Unexpected URL: " + url);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { finish } = await mount({ initial: "Why trains stall" });

    const typeSelect = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Project type",
      "Project type select",
    );
    act(() => {
      setControlValue(typeSelect, "tutorial");
    });

    const planBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.includes("Plan shots with Riv GO"),
      "Plan shots button",
    );

    await act(async () => {
      clickElement(planBtn);
      await settleAsync();
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [facelessUrl, facelessInit] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(facelessUrl).toBe("/api/edit/faceless");
    expect(JSON.parse(String(facelessInit.body))).toEqual({
      script: "",
      topic: "Why trains stall",
      learn: true,
      projectType: "tutorial",
    });

    expect(container.textContent).toContain("Review the shot list");
    expect(container.textContent).toContain(sampleDirection.story);
    expect(container.textContent).toContain(sampleDirection.look);
    expect(container.textContent).toContain("Planned with 2 of your reviews.");

    const shot1 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Shot 1",
      "Shot 1 select",
    );
    expect(shot1.options.some((opt) => opt.value === "regional")).toBe(false);

    // Switch Shot 1 from physical ("city") to non-physical ("spotlight"), then "editorial", then back to physical ("mechanism")
    act(() => {
      setControlValue(shot1, "spotlight");
    });
    expect(
      findAll(container, (el) => el.getAttribute("aria-label") === "Camera 1"),
    ).toHaveLength(0);

    act(() => {
      setControlValue(shot1, "editorial");
    });
    expect(
      findAll(container, (el) => el.getAttribute("aria-label") === "Camera 1"),
    ).toHaveLength(0);

    act(() => {
      setControlValue(shot1, "mechanism");
    });
    const camera1 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Camera 1",
      "Camera 1 select",
    );
    expect(camera1.value).toBe("wide");

    act(() => {
      setControlValue(camera1, "orbit");
    });
    const camera2 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Camera 2",
      "Camera 2 select",
    );
    act(() => {
      setControlValue(camera2, "macro");
    });

    const voiceSelect = findOne(
      container,
      (el) =>
        el.tagName === "SELECT" &&
        el.options.some((opt) => opt.value === "nadine"),
      "Voice select",
    );
    act(() => {
      setControlValue(voiceSelect, "nadine");
    });

    const recordBtn = findOne(
      container,
      (el) =>
        el.tagName === "BUTTON" &&
        el.textContent.includes("Record & open Studio"),
      "Record & open Studio button",
    );
    await act(async () => {
      clickElement(recordBtn);
      await settleAsync();
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [narrationUrl, narrationInit] = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(narrationUrl).toBe("/api/edit/narration");
    expect(JSON.parse(String(narrationInit.body))).toEqual({
      script: sampleDirection.script,
      voice: "nadine",
    });
    expect(decodeAudioData).toHaveBeenCalledTimes(1);
    expect(drawThreeMock).toHaveBeenCalled();

    expect(finish).toHaveBeenCalledTimes(1);
    const [draft, file] = finish.mock.calls[0] as [Draft, File];
    expect(file).toBeInstanceOf(File);
    expect(file.type).toBe("audio/wav");
    expect(file.name).toMatch(/\.wav$/);
    expect(draft.skill).toBe("Faceless");
    expect(draft.projectType).toBe("tutorial");
    expect(draft.brief).toBe(sampleDirection.story);
    expect(draft.narration).toEqual({
      story: sampleDirection.story,
      look: sampleDirection.look,
      aligned: true,
      provider: "HeyGen Voice Turbo Free / nadine",
      critic: expect.stringContaining("2 shots reviewed · 2 in Three.js"),
      issues: expect.any(Array),
    });
    expect(draft.history[0]).toHaveLength(2);
    expect(draft.history[0][0]).toMatchObject({
      effect: "mechanism",
      camera: "orbit",
      title: "When one signal fails,",
    });
    expect(draft.history[0][1]).toMatchObject({
      effect: "rail",
      camera: "macro",
      title: "trains stack across the city.",
    });
  });

  it("exposes regional Siliguri shot kind when Siliguri is mentioned and reuses cached audio on beat-only edits", async () => {
    const siliguriDirection = {
      story: "A corridor in Siliguri keeps the region linked.",
      look: "Cartographic slate and amber routes.",
      reviewCount: 0,
      script: "Siliguri connects the narrow rail corridor.",
      beats: [
        {
          text: "Siliguri connects the",
          kind: "rail" as const,
          camera: "wide" as const,
          reason: "Open on the junction.",
        },
        {
          text: "narrow rail corridor.",
          kind: "city" as const,
          camera: "push" as const,
          reason: "Show surrounding density.",
        },
      ],
    };

    const decodeAudioData = vi.fn(async () => ({ duration: 4.2 }));
    vi.stubGlobal(
      "OfflineAudioContext",
      vi.fn(function () {
        return { decodeAudioData };
      }),
    );

    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/edit/faceless") {
        return new Response(JSON.stringify(siliguriDirection), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/edit/narration") {
        return new Response(wavBlob(), {
          status: 200,
          headers: {
            "Content-Type": "audio/wav",
            "X-Riv-Voice": "Inworld Realtime TTS-2 Flash Free / Dennis",
            "X-Riv-Timing-Ms": "0,700,1400,2100,2800,3400",
          },
        });
      }
      throw Error("Unexpected URL: " + url);
    });
    vi.stubGlobal("fetch", fetchMock);

    stubIndexedDB({ note: "Tight pacing", votes: {}, enabled: false });
    const finish = vi
      .fn<(draft: Draft, file: File) => Promise<void>>()
      .mockRejectedValueOnce(Error("Device storage full."))
      .mockResolvedValueOnce(undefined);
    const back = vi.fn();

    await mount({ initial: siliguriDirection.script, back, finish });

    act(() => {
      clickElement(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.includes("Studio"),
          "Studio back button",
        ),
      );
    });
    expect(back).toHaveBeenCalledTimes(1);

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan shots button",
        ),
      );
      await settleAsync();
    });

    const facelessBody = JSON.parse(
      String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body),
    );
    expect(facelessBody.learn).toBe(false);

    // Edit script returns to script mode with the planned script and re-plans cleanly
    act(() => {
      clickElement(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.trim() === "Edit script",
          "Edit script button",
        ),
      );
    });
    expect(
      findOne(
        container,
        (el) => el.tagName === "TEXTAREA",
        "returned script textarea",
      ).value,
    ).toBe(siliguriDirection.script);

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan shots button again",
        ),
      );
      await settleAsync();
    });

    const shot1 = findOne(
      container,
      (el) => el.getAttribute("aria-label") === "Shot 1",
      "Shot 1 select",
    );
    expect(shot1.options.some((opt) => opt.value === "regional")).toBe(true);

    // First narration attempt fails inside finish() after audio was recorded and cached
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button",
        ),
      );
      await settleAsync();
    });

    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "alert",
        "alert",
      ).textContent,
    ).toBe("Device storage full.");
    expect(fetchMock).toHaveBeenCalledTimes(3);

    // Tweak only Shot 1 to "regional" (2D) and Camera 2 to "orbit" without changing script or voice
    act(() => {
      setControlValue(shot1, "regional");
    });
    expect(
      findAll(container, (el) => el.getAttribute("aria-label") === "Camera 1"),
    ).toHaveLength(0);
    act(() => {
      setControlValue(
        findOne(
          container,
          (el) => el.getAttribute("aria-label") === "Camera 2",
          "Camera 2 select",
        ),
        "orbit",
      );
    });

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button retry",
        ),
      );
      await settleAsync();
    });

    // Narration endpoint was NOT called again (2 faceless + 1 narration = 3 total fetches)
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(finish).toHaveBeenCalledTimes(2);
    const [secondDraft] = finish.mock.calls[1];
    expect(secondDraft.history[0][0].effect).toBe("regional");
    expect(secondDraft.history[0][1]).toMatchObject({
      effect: "city",
      camera: "orbit",
    });
    expect(secondDraft.narration?.critic).toContain("1 in Three.js");
  });

  it("shows errors when faceless, narration, or audio decoding fails", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: "Director busy right now." }), {
          status: 502,
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(sampleDirection), { status: 200 }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: "All three free narrators are unavailable.",
          }),
          { status: 502 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(wavBlob(), {
          status: 200,
          headers: { "Content-Type": "audio/wav" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(wavBlob(), {
          status: 200,
          headers: { "Content-Type": "audio/wav" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(wavBlob(), {
          status: 200,
          headers: { "Content-Type": "audio/wav" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const decodeAudioData = vi
      .fn()
      .mockRejectedValueOnce(null)
      .mockResolvedValueOnce({ duration: 4.0 });
    const offlineAudioContextMock = vi.fn(function () {
      return { decodeAudioData };
    });
    vi.stubGlobal("OfflineAudioContext", offlineAudioContextMock);

    const { finish } = await mount({ initial: "Why trains stop" });

    // 1. Failed /api/edit/faceless
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan button",
        ),
      );
      await settleAsync();
    });
    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "alert",
        "faceless error alert",
      ).textContent,
    ).toBe("Director busy right now.");

    // 2. Succeed /api/edit/faceless
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan button retry",
        ),
      );
      await settleAsync();
    });
    expect(container.textContent).toContain("Review the shot list");

    // 3. Failed /api/edit/narration
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button",
        ),
      );
      await settleAsync();
    });
    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "alert",
        "narration error alert",
      ).textContent,
    ).toBe("All three free narrators are unavailable.");

    // 4. Failed decodeAudioData (must show user-friendly message and NOT poison saved.current)
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button decode error",
        ),
      );
      await settleAsync();
    });
    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "alert",
        "decode error alert",
      ).textContent,
    ).toContain("Could not decode the narrated audio");
    expect(finish).not.toHaveBeenCalled();

    // 5. Missing OfflineAudioContext shows the same friendly message
    vi.stubGlobal("OfflineAudioContext", undefined);
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button missing audio context",
        ),
      );
      await settleAsync();
    });
    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "alert",
        "missing OfflineAudioContext alert",
      ).textContent,
    ).toContain("Could not decode the narrated audio");

    // 6. Retry after decode failures re-fetches /api/edit/narration and succeeds
    vi.stubGlobal("OfflineAudioContext", offlineAudioContextMock);
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button final retry",
        ),
      );
      await settleAsync();
    });
    expect(fetchMock).toHaveBeenCalledTimes(6);
    expect(finish).toHaveBeenCalledTimes(1);
    const [draft] = finish.mock.calls[0] as [Draft, File];
    expect(draft.narration?.aligned).toBe(false);
    expect(draft.narration?.provider).toBe("Free narration");
  });

  it("aborts an in-flight faceless or narration fetch when Cancel is clicked", async () => {
    const capturedSignals: AbortSignal[] = [];
    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      const signal = init?.signal;
      if (signal) capturedSignals.push(signal);
      if (url === "/api/edit/faceless" && capturedSignals.length === 1) {
        return new Promise<Response>((_resolve, reject) => {
          signal?.addEventListener(
            "abort",
            () => reject(new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        });
      }
      if (url === "/api/edit/faceless") {
        return Promise.resolve(
          new Response(JSON.stringify(sampleDirection), { status: 200 }),
        );
      }
      return new Promise<Response>((_resolve, reject) => {
        signal?.addEventListener(
          "abort",
          () => reject(new DOMException("Aborted", "AbortError")),
          { once: true },
        );
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    await mount({ initial: "Why trains stall" });

    // Start faceless request without awaiting settlement immediately
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan button",
        ),
      );
      await Promise.resolve();
    });

    const status = findOne(
      container,
      (el) => el.getAttribute("role") === "status",
      "planning status",
    );
    expect(status.textContent).toBe("Directing the story and planning shots…");
    expect(
      isControlDisabled(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.includes("Studio"),
          "back button",
        ),
      ),
    ).toBe(true);

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.trim() === "Cancel",
          "Cancel button",
        ),
      );
    });

    expect(capturedSignals[0]?.aborted).toBe(true);
    expect(
      findAll(container, (el) => el.getAttribute("role") === "alert"),
    ).toHaveLength(0);
    expect(
      findAll(container, (el) => el.getAttribute("role") === "status"),
    ).toHaveLength(0);

    // Proceed to storyboard and cancel an in-flight narration request
    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Plan shots with Riv GO"),
          "Plan button 2",
        ),
      );
      await settleAsync();
    });
    expect(container.textContent).toContain("Review the shot list");

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) =>
            el.tagName === "BUTTON" &&
            el.textContent.includes("Record & open Studio"),
          "Record button",
        ),
      );
      await Promise.resolve();
    });

    expect(
      findOne(
        container,
        (el) => el.getAttribute("role") === "status",
        "recording status",
      ).textContent,
    ).toBe("Recording the narration with free voices…");

    await act(async () => {
      clickElement(
        findOne(
          container,
          (el) => el.tagName === "BUTTON" && el.textContent.trim() === "Cancel",
          "Cancel narration button",
        ),
      );
    });

    expect(capturedSignals[2]?.aborted).toBe(true);
    expect(
      findAll(container, (el) => el.getAttribute("role") === "alert"),
    ).toHaveLength(0);
    expect(container.textContent).toContain("Review the shot list");
  });
});
