export const clipSizes = {
  "9:16": [1080, 1920],
  "16:9": [1920, 1080],
  "1:1": [1080, 1080],
  "4:5": [1080, 1350],
} as const;

export type ClipRatio = keyof typeof clipSizes;

export function parseClipRatio(value: string | null): ClipRatio | undefined {
  return value && Object.prototype.hasOwnProperty.call(clipSizes, value)
    ? value as ClipRatio
    : undefined;
}
