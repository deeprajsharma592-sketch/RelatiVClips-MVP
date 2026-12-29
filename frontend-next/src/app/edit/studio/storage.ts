import type { ProjectType } from "./taste";
import type { Shot } from "./cut";
import type { FacelessStoryboard } from "./faceless-story";
export type Draft = {
  id: string;
  name: string;
  history: Shot[][];
  version: number;
  messages: string[];
  firstCut?: { ms: number; count: number; at: number };
  brief: string;
  skill?: string;
  mix?: import("./sound").Mix;
  narration?: {
    provider: string;
    story: string;
    look: string;
    critic: string;
    issues: string[];
    aligned: boolean;
  };
  storyboard?: FacelessStoryboard;
  reviews?: import("./review").Review[];
  projectType?: ProjectType;
};
export async function local<T>(
  owner: string,
  mode: IDBTransactionMode,
  run: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("relativ-cuts-" + owner, 1);
    open.onupgradeneeded = () => open.result.createObjectStore("media");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction("media", mode);
      const req = run(tx.objectStore("media"));
      tx.oncomplete = () => {
        db.close();
        resolve(req.result);
      };
      tx.onabort = () => {
        db.close();
        reject(tx.error);
      };
    };
  });
}
