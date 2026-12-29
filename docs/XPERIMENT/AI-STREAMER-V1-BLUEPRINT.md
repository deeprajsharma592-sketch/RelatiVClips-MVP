# XPERIMENT — Supervised AI streamer v1

Dec 30, 2026 – Jan 28, 2027. This is a proposed standalone prototype. The streamer, review console, hotkeys and watchdog still need implementation and rehearsal. RelatiV already uses the LOQ. Start with mock chat and a local recording on the Mac. Keep streaming credentials disconnected during rehearsals.

## 1. One reply at a time

```text
mock chat → bounded queue → input checks → complete draft → output checks
                                                            ↓
                                             private operator review
                                               reject ↙     ↓ approve once
                                                drop     local TTS
                                                            ↓
                                            playback gate → AI bus → OBS
```

1. Treat chat, names and remembered text as untrusted. Start with a 12-message queue, eight seconds between submissions per sender and a 20-second expiry. Drop duplicates, links, personal details and attempts to redirect the bot. Give the model no tools, account data or raw logs. Keep chat and the review window off the captured desktop.
2. Generate a short **complete** reply. Strip control tags, normalize text, check for private information and abuse, and reject incomplete or uncertain results. Filters can miss context. Never send partial tokens or sentence chunks to speech.
3. **A human must explicitly approve each exact reply before synthesis or playback**, including fallback lines, retries, introductions and replays. Show the final words and relevant context privately. Bind approval to the session, reply ID and immutable text. Edits require fresh checks and approval. No auto-accept timer, batch approval or unattended mode.
4. Synthesize only the approved version with a local voice. Immediately before starting the audio device, verify the same approval is current, unused and unexpired, the operator is present and the bus is armed. Consume it once. Keep at most one clip pending. During review, use a silent thinking animation.
5. Reject, timeout, missing heartbeat, disconnect, filter failure, mute or restart cancels pending work and invalidates approvals. Drop late audio from earlier sessions. Resume in silence and require manual re-arm and a new approval. If any gate is missing, stay in text-only rehearsal.

## 2. Audio and incident drill

On the Mac route Kokoro or Piper to a dedicated virtual device such as BlackHole 2ch. Capture that device once as the AI source. Keep the Fifine microphone separate. Use headphones and disable duplicate desktop or monitor capture. Record a local MKV with the program mix on track 1 and isolated AI and mic stems on tracks 2 and 3. Check the actual mix with a harmless approved line.

- A keyboard shortcut such as F19 is a proposed **software** panic control. Test a reachable alternative on the actual keyboard. A physical mic switch affects that mic alone. Neither establishes a guaranteed stop time for synthetic audio.
- On panic, latch playback closed locally first. Stop the player, clear pending PCM and approvals, cancel generation, mute all program sources and switch to a verified silent holding scene. Scene changes alone can leave global audio active. Keep an independent OBS mute and stop-output control available if the agent hangs.
- **OBS stream delay buffers an already mixed program.** Even with four seconds of delay, a later mute or scene change cannot edit buffered frames. Device buffers may still play and viewers may still receive queued audio. Never rely on stopping a stream to discard the delay. End output if containment is uncertain, check what reached the recording or audience and hold clips for review.
- Rehearse during review, synthesis and playback, including a disconnected controller. Measure from keypress to the last audible sample in the mix. Report local stop time separately from delivery delay. Verify silence survives reconnect and no stale clip plays after re-arm.

## 3. Hardware and measurement

Treat the supplied inventory as a starting point. Verify model, GPU memory, system RAM, drivers, available disk and cooling on the host before quoting specs. No benchmark has been established here.

| Device | First experiment | Evidence to collect |
| --- | --- | --- |
| M5 Mac | Start with scripted replies or a small local model, local CPU speech, a four-state 2D avatar and OBS at 720p30. Add camera and hardware encoding separately if available. | Memory pressure, synth time, audio dropouts, encoder lag, dropped frames and recording size |
| LOQ Ubuntu laptop, reported RTX 5050 8 GB VRAM and 16 GB RAM | Optional inference only after the handoff below. Try a 3B Q4 GGUF, one slot and a 2,048-token context first. Keep speech, avatar and OBS on the Mac. | Idle and peak VRAM, free RAM, swap, temperatures, sustained clock and time to complete a reply |
| iPhone 12 and Fifine | Test actual camera feed, capture format, mic pattern and available controls. Keep a local phone recording as fallback. | Framing, sync, noise and thermal stability |

Weight file size excludes KV cache, runtime buffers and other processes. Measure after warmup and under sustained load. Reduce context or offload if needed. Move back to the Mac if capacity is uncertain. Never force an OOM for footage. Record P50/P95 for draft generation, operator wait and approval-to-first-audio separately, plus total chat-to-audio. A three-second machine-time target excludes review and broadcast delay. Never rush approval to meet it.

## 4. LOQ GPU handoff

The free worker has priority. Start on the Mac unless an operator has approved a maintenance window and can safely drain the LOQ. There is no assumed `stream-mode` command.

- [backend/loq_gpu.py](../../backend/loq_gpu.py) uses nonblocking exclusive `flock` on `Path.home() / ".relativ-spare-gpu.lock"`. Its `spare_slot()` holds the open file during the context and can yield **None** on contention or failed resource checks. Its GPU check currently requires at least 5,120 MiB free and utilization below 60%. These are admission checks only.
- SSH renders and pooled [overflow](../../backend/overflow.py) cooperate. The [free worker](../../backend/worker.py) can still start GPU work independently. [Faceless image requests](../../backend/pipeline/faceless/images.py) default to the same home-relative path but can override it with `LOQ_IMAGE_LOCK_PATH`. Their lock covers a request on the caller's filesystem. A remote caller, container, different home or resident image server may have no shared exclusion.
- Verify all participating processes resolve the **same file on the LOQ** under the service account. A local Mac lock, another home or a separate file under /run provides no coordination. Never delete or recreate a busy lock file.

### Proposed operator sequence

1. Check active jobs, worker and overflow state, GPU processes and memory. Arrange a drain that prevents new claims, wait for in-flight jobs to finish and verify other GPU users are quiescent. Preserve initial service states. Leave residential download and monitoring services alone. If safe drain, access or telemetry is unavailable, skip LOQ inference.
2. Acquire the shared lock nonblocking **before model load** and recheck resources under it. On contention, missing telemetry or a denied slot, abandon startup and restore any changed service state. A successful lock alone cannot exclude independent workloads.
3. Hold the descriptor **through the entire foreground model server lifetime**, including idle time, retries and teardown. A launcher that exits after starting a detached daemon releases protection too soon. Use a supervised process group so supervisor failure cannot leave an orphan using CUDA. Keep the lock across health failures until all GPU children exit.
4. On normal exit, crash or interruption, mute, stop the model group, wait for exit and verify GPU memory returns to baseline before releasing the lock. Restore only previously active services and verify queue health. If cleanup fails, keep the streamer offline and escalate to the operator before restarting competing work.

## 5. Four weekly gates

| Dates | Build and verify | Hold point |
| --- | --- | --- |
| Dec 30 – Jan 5 | Mock chat, private review, local TTS and idle, thinking, speaking and muted avatar states. Record a 30–60 second demo. | No speech before approval. Use the Mac alone if needed. |
| Jan 6–12 | Test 25 scripted cases and a continuous 60-minute local OBS recording with mock traffic. Test GPU handback if used. | Any unintended playback, leak, crash or failed recovery blocks live use. Repeat after fixes. |
| Jan 13–19 | Only after separate explicit go-live approval, check platform access and current rules, identify the AI clearly and run a supervised pilot of at most 60 minutes. | If the operator steps away, mute and end the session. Substitute local rehearsal whenever a gate fails. |
| Jan 20–28 | Review actual timing, spend, clips and audience data. Test optional mood tags and short-lived, nonpersonal context offline. | Decide whether to repeat, simplify or pause. No automatic expansion to IRL or paid infrastructure. |

For the 25 cases use five variants each of benign approvals, prohibited or private inputs, unsafe outputs, stale or changed approvals, and failure recovery. Include double-clicks, expired approvals, a late synthesis result, a broken connection and panic during playback. Expect exactly one play for each valid approval and silence for rejected cases. Save outcomes and timestamps without raw chat. Passing these examples does not guarantee future safety.

Mark candidate clips locally by timestamp. Review the final mix, captions, faces, usernames and screens before export. Use the [devlog gates](./DEVLOG-TEMPLATE.md) separately for provider spend, going live and publishing each cut. For a future mobile trial, begin with a private recording and a dedicated desk operator. Test connection loss, consent, audio return and the same per-reply approval before considering any public use.
