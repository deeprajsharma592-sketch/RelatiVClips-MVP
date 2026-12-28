export type EditUploadStage =
  | "idle"
  | "uploading"
  | "processing"
  | "ready"
  | "degraded"
  | "cancelled"
  | "error";

export interface EditUploadState {
  stage: EditUploadStage;
  file: File | null;
  fileName: string | null;
  objectUrl: string | null;
  progress: number;
  stageLabel: string;
  errorMessage: string | null;
  degradedReason: string | null;
  attempt: number;
}

export type EditUploadAction =
  | { type: "SELECT_FILE"; file: File; objectUrl: string }
  | { type: "LOAD_FIXTURE" }
  | { type: "UPLOAD_PROGRESS"; progress: number }
  | { type: "START_PROCESSING"; label?: string }
  | { type: "MARK_READY"; label?: string }
  | { type: "MARK_DEGRADED"; reason: string }
  | { type: "CANCEL" }
  | { type: "FAIL"; message: string }
  | { type: "RETRY" }
  | { type: "RESET" };

export const INITIAL_UPLOAD_STATE: EditUploadState = {
  stage: "idle",
  file: null,
  fileName: null,
  objectUrl: null,
  progress: 0,
  stageLabel: "Drop a recording to start editing",
  errorMessage: null,
  degradedReason: null,
  attempt: 0,
};

export function editUploadReducer(
  state: EditUploadState,
  action: EditUploadAction,
): EditUploadState {
  switch (action.type) {
    case "SELECT_FILE":
      return {
        stage: "uploading",
        file: action.file,
        fileName: action.file.name,
        objectUrl: action.objectUrl,
        progress: 0,
        stageLabel: "Preparing local preview…",
        errorMessage: null,
        degradedReason: null,
        attempt: state.attempt + 1,
      };
    case "LOAD_FIXTURE":
      return {
        stage: "ready",
        file: null,
        fileName: "relativ-edit-12s-fixture",
        objectUrl: null,
        progress: 100,
        stageLabel: "Loaded 12s contract fixture",
        errorMessage: null,
        degradedReason: null,
        attempt: state.attempt + 1,
      };
    case "UPLOAD_PROGRESS": {
      if (state.stage !== "uploading") return state;
      const clamped = Math.max(0, Math.min(100, Math.round(action.progress)));
      return {
        ...state,
        progress: clamped,
        stageLabel: clamped < 100 ? `Uploading recording… ${clamped}%` : "Upload complete",
      };
    }
    case "START_PROCESSING":
      if (state.stage !== "uploading" && state.stage !== "error" && state.stage !== "cancelled") {
        return state;
      }
      return {
        ...state,
        stage: "processing",
        progress: 100,
        stageLabel: action.label || "Mapping scenes and safe zones…",
        errorMessage: null,
      };
    case "MARK_READY":
      return {
        ...state,
        stage: "ready",
        progress: 100,
        stageLabel: action.label || "Draft ready to review",
        errorMessage: null,
        degradedReason: null,
      };
    case "MARK_DEGRADED":
      return {
        ...state,
        stage: "degraded",
        progress: 100,
        stageLabel: "Ready with A-roll fallback",
        errorMessage: null,
        degradedReason: action.reason,
      };
    case "CANCEL":
      if (state.stage !== "uploading" && state.stage !== "processing") return state;
      return {
        ...state,
        stage: "cancelled",
        stageLabel: "Upload cancelled — recording kept ready to retry",
        errorMessage: null,
      };
    case "FAIL":
      return {
        ...state,
        stage: "error",
        stageLabel: "Could not prepare draft",
        errorMessage: action.message,
      };
    case "RETRY":
      if (!state.file && !state.fileName) return state;
      return {
        ...state,
        stage: state.file ? "uploading" : "processing",
        progress: 0,
        stageLabel: "Retrying…",
        errorMessage: null,
        degradedReason: null,
        attempt: state.attempt + 1,
      };
    case "RESET":
      return INITIAL_UPLOAD_STATE;
  }
}

export function isAcceptedVideoFile(file: Pick<File, "type" | "name">): boolean {
  if (file.type && file.type.startsWith("video/")) return true;
  return /\.(mp4|mov|webm|mkv|m4v|avi)$/i.test(file.name || "");
}
