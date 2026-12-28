import { afterEach, describe, expect, it, vi } from "vitest";
import * as T from "three";

type RenderSnapshot = {
  kind: string;
  aspect: number;
  camPos: [number, number, number];
  camQuat: [number, number, number, number];
  nodes: { pos: [number, number, number]; rot: [number, number, number] }[];
};

const mockState = vi.hoisted(() => ({
  contextLost: false,
  renders: [] as RenderSnapshot[],
  disposedRenderers: 0,
  forceLostCount: 0,
}));

vi.mock("three", async (importOriginal) => {
  const actual = await importOriginal<typeof import("three")>();
  class MockWebGLRenderer {
    domElement: HTMLCanvasElement;
    private ctx: { isContextLost: () => boolean };
    constructor(params: {
      canvas: HTMLCanvasElement;
      context?: { isContextLost?: () => boolean };
    }) {
      this.domElement = params.canvas;
      this.ctx = {
        isContextLost: () =>
          Boolean(params.context?.isContextLost?.() || mockState.contextLost),
      };
    }
    getContext() {
      return this.ctx;
    }
    setSize(w: number, h: number) {
      this.domElement.width = w;
      this.domElement.height = h;
    }
    render(scene: T.Scene, camera: T.PerspectiveCamera) {
      const nodes: RenderSnapshot["nodes"] = [];
      scene.traverse((node) => {
        if (node !== scene) {
          nodes.push({
            pos: [node.position.x, node.position.y, node.position.z],
            rot: [node.rotation.x, node.rotation.y, node.rotation.z],
          });
        }
      });
      mockState.renders.push({
        kind: "",
        aspect: camera.aspect,
        camPos: [camera.position.x, camera.position.y, camera.position.z],
        camQuat: [
          camera.quaternion.x,
          camera.quaternion.y,
          camera.quaternion.z,
          camera.quaternion.w,
        ],
        nodes,
      });
    }
    dispose() {
      mockState.disposedRenderers++;
    }
    forceContextLoss() {
      mockState.forceLostCount++;
    }
  }
  return {
    ...actual,
    WebGLRenderer: MockWebGLRenderer,
  };
});

import { disposeThree, drawThree } from "./three-scenes";

const allKinds = [
  "rail",
  "city",
  "waterway",
  "mechanism",
  "network",
  "corridor",
  "assembly",
  "clock",
  "satellite",
  "helix",
  "chip",
  "turbine",
] as const;
const allMoves = ["orbit", "track", "macro", "push", "wide"] as const;

function makeCanvas(width = 1080, height = 1920) {
  return {
    canvas: { width, height },
    drawImage: vi.fn(),
  } as unknown as CanvasRenderingContext2D;
}

function stubWebGLCanvas(initialContextLost = false) {
  const getContext = vi.fn(() => ({
    isContextLost: () => initialContextLost,
  }));
  const createElement = vi.fn(() => ({
    width: 0,
    height: 0,
    getContext,
  }));
  vi.stubGlobal("document", { createElement });
  return { getContext, createElement };
}

afterEach(() => {
  disposeThree();
  mockState.contextLost = false;
  mockState.renders = [];
  mockState.disposedRenderers = 0;
  mockState.forceLostCount = 0;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("three-scenes", () => {
  it("leaves the canvas untouched for 2D treatments, invalid times, and invalid sizes", () => {
    const createElement = vi.fn();
    vi.stubGlobal("document", { createElement });
    const c = makeCanvas();
    for (const kind of ["regional", "spotlight", "none", "unknown"])
      expect(drawThree(c, kind, 0.5, "push")).toBe(false);
    expect(drawThree(c, "rail", NaN, "orbit")).toBe(false);
    expect(drawThree(c, "rail", Infinity, "orbit")).toBe(false);
    expect(drawThree(makeCanvas(0, 1920), "rail", 0.5, "orbit")).toBe(false);
    expect(drawThree(makeCanvas(1080, -1), "rail", 0.5, "orbit")).toBe(false);
    expect(createElement).not.toHaveBeenCalled();
    expect(c.drawImage).not.toHaveBeenCalled();
  });

  it("falls back without trying to allocate a new WebGL context on every frame", () => {
    const c = makeCanvas();
    const getContext = vi.fn(() => null);
    vi.stubGlobal("document", { createElement: () => ({ getContext }) });
    for (const kind of allKinds)
      expect(drawThree(c, kind, 0.3, "wide")).toBe(false);
    expect(getContext).toHaveBeenCalledTimes(1);
    expect(getContext).toHaveBeenCalledWith("webgl2", expect.any(Object));
    disposeThree();
    expect(drawThree(c, "rail", 0.5, "macro")).toBe(false);
    expect(getContext).toHaveBeenCalledTimes(2);
  });

  it("handles WebGL context loss gracefully before and after renderer init without throwing", () => {
    const c = makeCanvas();
    stubWebGLCanvas(true);
    expect(drawThree(c, "rail", 0.5, "orbit")).toBe(false);
    expect(c.drawImage).not.toHaveBeenCalled();
    expect(mockState.renders).toHaveLength(0);

    disposeThree();
    stubWebGLCanvas(false);
    expect(drawThree(c, "network", 0.4, "push")).toBe(true);
    expect(c.drawImage).toHaveBeenCalledTimes(1);
    expect(mockState.renders).toHaveLength(1);

    mockState.contextLost = true;
    expect(() => drawThree(c, "network", 0.6, "push")).not.toThrow();
    expect(drawThree(c, "network", 0.6, "push")).toBe(false);
    expect(c.drawImage).toHaveBeenCalledTimes(1);
    expect(mockState.renders).toHaveLength(1);

    // Recovers cleanly when the WebGL context is restored.
    mockState.contextLost = false;
    expect(drawThree(c, "network", 0.8, "push")).toBe(true);
    expect(c.drawImage).toHaveBeenCalledTimes(2);
    expect(mockState.renders).toHaveLength(2);

    // disposeThree remains safe when context is already lost.
    mockState.contextLost = true;
    expect(() => disposeThree()).not.toThrow();
    expect(mockState.forceLostCount).toBe(0);
  });

  it("clamps progress to [0, 1] and renders deterministically across all scenes and moves", () => {
    stubWebGLCanvas(false);
    const c = makeCanvas(1080, 1920);

    for (const kind of allKinds) {
      mockState.renders = [];
      expect(drawThree(c, kind, -0.75, "push")).toBe(true);
      expect(drawThree(c, kind, 0, "push")).toBe(true);
      expect(drawThree(c, kind, 1.75, "push")).toBe(true);
      expect(drawThree(c, kind, 1, "push")).toBe(true);
      expect(drawThree(c, kind, 0.5, "orbit")).toBe(true);
      expect(drawThree(c, kind, 0.15, "macro")).toBe(true);
      expect(drawThree(c, kind, 0.5, "orbit")).toBe(true);

      const [neg, zero, over, one, midA, , midB] = mockState.renders;
      expect(neg).toEqual(zero);
      expect(over).toEqual(one);
      expect(midA).toEqual(midB);
    }
  });

  it("adapts camera aspect for 9/16, 1/1, and 16/9 across all camera moves", () => {
    stubWebGLCanvas(false);
    const aspects: [number, number][] = [
      [1080, 1920],
      [1080, 1080],
      [1920, 1080],
    ];
    for (const [w, h] of aspects) {
      const c = makeCanvas(w, h);
      for (const kind of allKinds) {
        for (const move of allMoves) {
          mockState.renders = [];
          expect(drawThree(c, kind, 0.5, move)).toBe(true);
          expect(mockState.renders).toHaveLength(1);
          expect(mockState.renders[0].aspect).toBeCloseTo(w / h, 5);
        }
      }
    }
  });

  it("disposes geometries, materials, and InstancedMeshes when switching scenes or closing", () => {
    stubWebGLCanvas(false);
    const c = makeCanvas();
    const geomDispose = vi.spyOn(T.BufferGeometry.prototype, "dispose");
    const matDispose = vi.spyOn(T.Material.prototype, "dispose");
    const instDispose = vi.spyOn(T.InstancedMesh.prototype, "dispose");

    expect(drawThree(c, "rail", 0.2, "orbit")).toBe(true);
    expect(drawThree(c, "waterway", 0.5, "wide")).toBe(true);
    expect(geomDispose).toHaveBeenCalled();
    expect(matDispose).toHaveBeenCalled();
    expect(instDispose).toHaveBeenCalled();

    const gBefore = geomDispose.mock.calls.length;
    const mBefore = matDispose.mock.calls.length;
    const iBefore = instDispose.mock.calls.length;
    disposeThree();
    expect(geomDispose.mock.calls.length).toBeGreaterThan(gBefore);
    expect(matDispose.mock.calls.length).toBeGreaterThan(mBefore);
    expect(instDispose.mock.calls.length).toBeGreaterThan(iBefore);
    expect(mockState.disposedRenderers).toBe(1);
    expect(mockState.forceLostCount).toBe(1);
  });
});
