import { clipSourceUrl } from "./youtube";
import { clipSizes } from "./clipSize";
import registry from "./caption_styles.json";

const toggles = new Set(["enable_editing", "enable_motion_graphics", "enable_auto_sfx", "copyright_check", "is_remake"]);
const numbers = new Set(["start_percent", "end_percent", "start_sec", "end_sec", "tail_buffer_seconds", "thumbnail_outro_seconds"]);
const niches = new Set(["podcast","streamer","gaming","educational","advertisers","entertainment","general"]);
const captions: Record<string,string[]> = {
  language:["en","hi","hinglish"], colorway:["yellow","white","green","red","cyan","purple"],
  position_mode:["auto","lower","middle","upper"],
};
function record(value: unknown): value is Record<string,unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}
function preset(value: unknown) {
  return typeof value === "string" && Object.hasOwn(registry.presets,value);
}
function validOption([key,value]: [string,unknown]): boolean {
  if (toggles.has(key)) return typeof value === "boolean";
  if (numbers.has(key)) return typeof value === "number" && Number.isFinite(value) && value >= 0;
  switch (key) {
    case "idempotency_key": return typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
    case "url": return true;
    case "clip_count": return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= 4;
    case "aspect_ratio": return typeof value === "string" && Object.hasOwn(clipSizes,value);
    case "folder_task_id": return typeof value === "string" && /^[a-zA-Z0-9_-]{1,36}$/.test(value);
    case "niche": return typeof value === "string" && niches.has(value);
    case "caption_font": return preset(value);
    case "caption_style":
      return record(value) && Object.entries(value).every(([name,setting]) =>
        name === "preset" ? preset(setting) :
        name === "overrides" && record(setting) && Object.entries(setting).every(([field,item]) =>
          Object.hasOwn(captions,field) && typeof item === "string" && captions[field].includes(item)));
    default: return false;
  }
}

// Edit briefs have their own access check and must never be treated as clip options.
export function clipRequest(value: unknown) {
  if (!record(value)) return null;
  const url = clipSourceUrl(value.url);
  if (!url || !Object.entries(value).every(validOption)) return null;
  return {...value, url};
}
