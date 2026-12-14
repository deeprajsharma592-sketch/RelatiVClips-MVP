/// <reference lib="webworker" />

import { serveSceneDetection, type MessagePortLike } from "@relativ-editor/core/media/scene-detection-worker";

serveSceneDetection(self as unknown as MessagePortLike);

export {};
