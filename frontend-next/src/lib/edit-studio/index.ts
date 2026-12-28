/** Edit-owned project selector reference (keeps Edit decoupled from Clips storage). */
export interface EditProjectRef {
  id: string;
  title: string;
  status: "draft" | "ready";
  sceneCount?: number;
}

export * from "./api-client";
export * from "./looks";
export * from "./preferences";
export * from "./revision-store";
export * from "./upload-state";
export {
  FIXTURE_12S_DOC,
  FIXTURE_12S_EXPECTED,
  FIXTURE_12S_VERSION,
  buildFixturePosterDataUrl,
  buildLocalUploadProps,
  loadFixture12s,
} from "./fixtures/fixture-12s";
export {
  adaptFixtureToEditProps,
  applyLookToProps,
  frameToSeconds,
  mapSourceIntervalToFrames,
  mapSourceMsToFrame,
  mapWordsThroughCuts,
  resolveSceneAtFrame,
  secondsToFrame,
} from "./renderer/fixture-adapter";
export {
  CAPTION_BOTTOM_PX,
  CAPTION_SIDE_PX,
  CAPTION_TOP_PX,
  SAFE_BOTTOM_PCT,
  SAFE_SIDE_PCT,
  SAFE_TOP_PCT,
  computeCaptionBox,
  effectiveStudioLayers,
  matteCovering,
  matteCoveringRanges,
  platformSafeAreaRect,
  platformSafeZonePx,
} from "./renderer/edit-math";
export {
  buildMeasurementSidecar,
  canonicalJsonPreservingTokens,
  extractRawFieldJson,
  hashEditDocument,
  hashRawJsonDocument,
} from "./renderer/measurements";
export type {
  EditDocumentInput,
  EditFaceTrackSample,
  EditGraphicAnchor,
  EditGraphicEvent,
  EditLookId,
  EditLookMeta,
  EditSceneSpec,
  FallbackRecord,
  MeasurementSidecar,
  RelatiVEditProps,
  StudioGuideOptions,
  StudioLayerVisibility,
} from "./renderer/types";
