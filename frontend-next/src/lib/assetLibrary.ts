export type Asset = { id: string; owner: string; file: File; addedAt: number };
export const maxFileSize = 100 * 1024 * 1024;

export async function accessAssets<T>(
  mode: IDBTransactionMode,
  operation: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("relativ-asset-library", 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore("assets", { keyPath: "id" }).createIndex("owner", "owner");
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = db.transaction("assets", mode);
      transaction.onabort = () => reject(transaction.error);
      const request = operation(transaction.objectStore("assets"));
      transaction.oncomplete = () => resolve(request.result);
    });
  } finally {
    db.close();
  }
}

export async function listAssets(owner: string): Promise<Asset[]> {
  const items = await accessAssets<Asset[]>("readonly", store => store.index("owner").getAll(owner));
  return items.sort((a, b) => b.addedAt - a.addedAt);
}
