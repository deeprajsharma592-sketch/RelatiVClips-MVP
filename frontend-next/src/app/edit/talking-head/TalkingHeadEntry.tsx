"use client";

import { useState } from "react";
import Studio from "../studio/Studio";
import UnifiedTalkingHeadWorkspace from "./UnifiedTalkingHeadWorkspace";

export default function TalkingHeadEntry({ owner }: { owner: string }) {
  const [useClassicStudio, setUseClassicStudio] = useState(false);

  if (useClassicStudio) {
    return (
      <Studio
        owner={owner}
        mode="talking-head"
        exit={() => setUseClassicStudio(false)}
      />
    );
  }

  return (
    <UnifiedTalkingHeadWorkspace
      owner={owner}
      onSwitchClassic={() => setUseClassicStudio(true)}
    />
  );
}
