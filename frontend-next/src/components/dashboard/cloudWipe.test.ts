import { afterEach, expect, it, vi } from "vitest";
import { agentPose, cloudProgress, cloudPainter, cloudWipe, flightTransform, titleTransform } from "./cloudWipe";

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

it("opens immediately without an overlay for reduced motion", async () => {
  vi.stubGlobal("matchMedia", () => ({matches:true}));
  const open = vi.fn();
  await cloudWipe(open);
  expect(open).toHaveBeenCalledOnce();
});

it("covers the screen before switching, ignores double clicks and removes the curtain", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("matchMedia", () => ({matches:false}));
  vi.stubGlobal("Image", class { naturalWidth=0; });
  vi.stubGlobal("window", {devicePixelRatio:2});
  vi.stubGlobal("innerWidth", 1280);
  vi.stubGlobal("innerHeight", 720);
  const remove = vi.fn();
  const canvas = {style:{},setAttribute:vi.fn(),remove,getContext:()=>ctx};
  const ctx:object = {canvas,createImageData:frame,putImageData:vi.fn()};
  let now=0;
  vi.stubGlobal("requestAnimationFrame", (fn:FrameRequestCallback) => setTimeout(() => fn(now+=16),16));
  const cancel = vi.fn();
  const animate = vi.fn(()=>({cancel}));
  const logo = {animate,width:0,style:{},setAttribute:vi.fn(),remove:vi.fn(),getContext:()=>({canvas:{width:807,height:807},clearRect:vi.fn()})};
  const title = {style:{},setAttribute:vi.fn(),remove:vi.fn(),animate:vi.fn(()=>({cancel:vi.fn()}))};
  vi.stubGlobal("document", {body:{appendChild:vi.fn()},createElement:vi.fn().mockReturnValueOnce(canvas).mockReturnValueOnce(logo).mockReturnValueOnce(title)});
  const open = vi.fn();
  const flight = cloudWipe(open);
  await cloudWipe(open);
  await vi.advanceTimersByTimeAsync(500);
  expect(open).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(600);
  expect(open).toHaveBeenCalledOnce();
  expect(remove).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(3159);
  expect(remove).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(40);
  await flight;
  expect(remove).toHaveBeenCalledOnce();
  expect(title.remove).toHaveBeenCalledOnce();
  expect(logo.remove).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenCalledOnce();
  expect(cancel).toHaveBeenCalledOnce();
  expect(logo.width).toBe(807);
});

function frame(width:number,height:number) {
  return {data:new Uint8ClampedArray(width*height*4)};
}

it.each([[120,70],[70,120]])("closes from opposite corners at %i x %i", (width,height) => {
  const image = frame(width,height);
  const paint = cloudPainter({canvas:{width,height},createImageData:()=>image,putImageData:vi.fn()} as unknown as CanvasRenderingContext2D);
  const alpha = (i:number) => image.data[4*i+3];
  for (const progress of [0,.5,1,.5,0]) {
    paint(progress);
    expect(alpha(width-1)).toBe(progress ? 255 : 0);
    expect(alpha(width*(height-1))).toBe(progress ? 255 : 0);
    expect(alpha(width*height/2+width/2)).toBe(progress===1 ? 255 : 0);
    if (progress!==.5) expect(image.data.every((v,i)=>i%4!==3 || v===255*progress)).toBe(true);
  }
});

it("spirals into a fixed point while growing", () => {
  const radius = (ms:number) => Math.hypot(agentPose(ms).x,agentPose(ms).y-9);
  expect(agentPose(0).scale).toBeGreaterThan(0);
  expect(agentPose(0).x).toBeLessThan(0);
  expect(agentPose(372).y).toBeLessThan(9);
  expect(agentPose(744).x).toBeGreaterThan(0);
  expect(agentPose(1116).y).toBeGreaterThan(9);
  for (let t=0;t<1860;t+=10) {
    expect(radius(t+10)).toBeLessThan(radius(t));
    expect(agentPose(t+10).scale).toBeGreaterThan(agentPose(t).scale);
  }
  expect(radius(1860)).toBe(0);
});

it("lands the title on the wink and holds one second and lifts both layers before opening", () => {
  expect(titleTransform(1500)).toContain("-70vh");
  expect(agentPose(1870).wink).toBe(0);
  expect(agentPose(1960).wink).toBe(1);
  expect(titleTransform(1960)).toContain("translateY(0vh)");
  expect(agentPose(2200).wink).toBe(0);
  for (const transform of [flightTransform,titleTransform]) {
    expect(transform(1960)).toBe(transform(2960));
    expect(transform(3440)).toContain("translateY(-90vh)");
  }
});

it("brings in Riv first, then keeps the clouds shut through the lift", () => {
  expect(cloudProgress(160)).toBe(0);
  expect(cloudProgress(500)).toBeGreaterThan(0);
  expect(cloudProgress(980)).toBe(1);
  expect(cloudProgress(3440)).toBe(1);
  expect(cloudProgress(3850)).toBeCloseTo(.5);
  expect(cloudProgress(4260)).toBe(0);
});
