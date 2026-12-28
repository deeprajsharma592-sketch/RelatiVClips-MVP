const partSize = 3 * 1024 * 1024;

export async function uploadParts(
  file: File,
  id: string,
  send: (path: string, body: Blob | object) => Promise<unknown>,
  progress: (msg: string) => void,
) {
  const total = Math.ceil(file.size / partSize);
  let completed = 0;
  async function transfer(i: number) {
    const path = "?id=" + encodeURIComponent(id) + "&part=" + i;
    // Read the file explicitly so a stale browser file handle fails visibly.
    const bytes = await file.slice(i * partSize, (i + 1) * partSize).arrayBuffer()
      .catch(() => { throw Error("Cannot read the recording. Reattach the original file and retry."); });
    for (let attempt = 0; ; attempt++) {
      try {
        if (!attempt) {
          await send(path, new Blob([bytes], { type: "application/octet-stream" }));
        } else {
          // 3 MiB becomes 4 MiB, below the function request limit.
          const data = new Uint8Array(bytes);
          let binary = "";
          for (let j = 0; j < data.length; j += 32768)
            binary += String.fromCharCode(...data.subarray(j, j + 32768));
          const base64 = btoa(binary);
          await send(path, { base64 });
        }
        completed++;
        return;
      } catch (err) {
        if (attempt >= 2)
          throw Error(`Part ${i + 1} of ${total} failed. ${err instanceof Error ? err.message : "Retry upload."}`);
        await new Promise((resolve) => setTimeout(resolve, 1000 * (attempt + 1)));
      }
    }
  }
  for (let i = 0; i < total; i += 2) {
    progress(`Uploading ${completed} of ${total} parts · Keep this tab open`);
    const results = await Promise.allSettled(
      [i, i + 1].filter(k => k < total).map(transfer),
    );
    for (const result of results)
      if (result.status === "rejected") throw result.reason;
  }
  progress("Upload complete. Starting render…");
}
