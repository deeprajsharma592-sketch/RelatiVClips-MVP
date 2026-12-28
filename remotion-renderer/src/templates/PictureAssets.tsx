import { createContext, useContext } from "react";

/**
 * Resolved picture-card URLs handed to motion templates. The backend resolves
 * `meta.style_overrides.motion_pictures` through a scoped local media server;
 * templates never see raw filesystem paths.
 */
export const PictureUrlsContext = createContext<Record<string, string>>({});

export function usePictureUrls(): Record<string, string> {
  return useContext(PictureUrlsContext) || {};
}

export function pictureIds(urls: Record<string, string>): string[] {
  return Object.keys(urls)
    .filter((key) => key.startsWith("pic_") && Boolean(urls[key]))
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}
