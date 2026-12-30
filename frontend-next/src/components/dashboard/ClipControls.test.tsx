import { expect, it } from "vitest";
import { affordableClips } from "./ClipControls";
import { clipRequest } from "@/lib/clip-request";

it.each([[null,0],[0,0],[249,0],[250,1],[749,2],[750,3],[10000,4]] as const)(
  "limits clips at a balance of %s using the supplied rate", (balance,expected) => {
    expect(affordableClips({balance,rate:250,polish:50})).toBe(expected);
  });

it("keeps feedback text out of links, clip options and nested caption controls", () => {
  const sentinel = "PRODUCT_FEEDBACK_ONLY_723918";
  const url = "https://youtu.be/abcdefghijk";
  const payload = {url,clip_count:3,enable_editing:false,niche:"podcast",aspect_ratio:"9:16",
    caption_font:"impact",caption_style:{preset:"impact",overrides:{language:"en",position_mode:"auto",colorway:"yellow"}}};
  expect(clipRequest({...payload, url:url+"?extra="+sentinel})).toEqual({...payload,url:"https://www.youtube.com/watch?v=abcdefghijk"});
  for (const extra of [{url:url+" "+sentinel},{prompt:sentinel},{feedback:sentinel},{brief:{prompt:sentinel}},
    {caption_style:{overrides:{language:sentinel}}},{caption_style:{prompt:sentinel}},{clip_count:5}]) {
    expect(clipRequest({...payload,...extra})).toBeNull();
  }
});
