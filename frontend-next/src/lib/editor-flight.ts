// A tab-local handoff. The server still checks access before mounting either editor.
export type EditDraft = {id:string; file?:File; brief:string; reference?:File; assets?:File[]; url?:string};
let pending: EditDraft | null = null;
export function stageRecording(file:File | undefined, brief:string, media: Pick<EditDraft,"reference"|"assets"|"url"> = {}) {
  const id = crypto.randomUUID();
  pending = {id,file,brief,...media};
  setTimeout(() => clearRecording(id), 30000);
  return id;
}
export function readRecording(id:string) { return pending?.id === id ? pending : null; }
export function clearRecording(id:string) { if (pending?.id === id) pending = null; }
