import { cancelEditRun, commitEditRevision, createEditProject, startEditRun } from "@/lib/edit-studio/api-client";
import { useMemo, useLayoutEffect, useRef, useState } from "react";
import { uploadVideoFile } from "@/lib/api";
import { editRenderDownloadUrl, isEditRenderComplete, isEditRenderFailed, watchEditRender } from "@/lib/edit-api";
import { applyDensityLevel, buildLookSnapshot, type SavedLookSnapshot, buildLocalUploadProps, editUploadReducer, INITIAL_UPLOAD_STATE, loadFixture12s,
  type EditDocumentInput, type EditLookId, type EditUploadAction, type RelatiVEditProps } from "@/lib/edit-studio";
import { defaultSettings, draftPreview, draftDocument, editRequest, lookDocument, recordingDuration, openStudioProject, RecordingUnavailable, studioLibrary, revisionDocument, type StudioProject } from "@/lib/edit-studio/projects";

const message = (e: unknown) => e instanceof Error ? e.message : "Could not complete the request.";

export function useStudioProject(owner?: string) {
  const [loadedOwner, setLoadedOwner] = useState(owner);
  const relink = useRef<StudioProject | undefined>(undefined);
  const pendingDraft = useRef<{file: File; run: string; doc: EditDocumentInput} | undefined>(undefined);
  const pendingSave = useRef<{key: string; id: string} | undefined>(undefined);
  const submitting = useRef(false);
  const session = useRef<AbortController | null>(null);
  const [projects, setProjects] = useState<StudioProject[]>([]);
  const [project, setProject] = useState<StudioProject>();
  const [draft, setDraft] = useState<EditDocumentInput>();
  const [base, setBase] = useState<RelatiVEditProps>();
  const [activeLook, setActiveLook] = useState<EditLookId>("illustrated");
  const [lowMotion, setLowMotion] = useState(false);
  const [settings, setSettings] = useState(defaultSettings);
  const [savedLooks, setSavedLooks] = useState<SavedLookSnapshot[]>([]);
  const preview = useMemo(() => base && ({
    ...base, ...settings, lowMotion, doc: applyDensityLevel(base.doc, settings.density),
  }), [base, settings, lowMotion]);
  const [frame, setFrame] = useState(0);
  const [upload, setUpload] = useState(INITIAL_UPLOAD_STATE);
  const [notice, setNotice] = useState("");
  const [fallbacks, setFallbacks] = useState<ReturnType<typeof loadFixture12s>["fallbacks"]>([]);
  const [busy, setBusy] = useState(false);
  const [download, setDownload] = useState("");
  const operation = useRef<AbortController | null>(null);
  const local = useRef("");
  const job = useRef("");
  const stopWatching = useRef<(() => void) | undefined>(undefined);
  const dispatch = (action: EditUploadAction) => setUpload(prev => editUploadReducer(prev, action));

  useLayoutEffect(() => {
    const account = new AbortController();
    session.current = account;
    queueMicrotask(() => {
      if (account.signal.aborted) return;
      setLoadedOwner(owner);
      setProject(undefined);
      setDraft(undefined);
      setBase(undefined);
      setUpload(INITIAL_UPLOAD_STATE);
      setNotice("");
      setBusy(false);
      setDownload("");
      setProjects([]);
      setSavedLooks([]);
      setSettings(defaultSettings);
      setLowMotion(false);
      setActiveLook("illustrated");
      setFallbacks([]);
      setFrame(0);
      if (!owner) return;
      try {
        const library = studioLibrary(owner, localStorage);
        setProjects(library.projects());
        setSavedLooks(library.looks());
      } catch { setNotice("Recent projects or Looks are unavailable in this browser."); }
    });
    return () => {
      account.abort();
      operation.current?.abort();
      operation.current = null;
      stopWatching.current?.();
      stopWatching.current = undefined;
      if (local.current) URL.revokeObjectURL(local.current);
      local.current = "";
      // Do not issue a cancellation with the next account's credentials.
      job.current = "";
      relink.current = pendingDraft.current = pendingSave.current = undefined;
      submitting.current = false;
    };
  }, [owner]);

  function storeLooks(next: SavedLookSnapshot[]) {
    setSavedLooks(next);
    if (!owner || owner !== loadedOwner) return;
    try { studioLibrary(owner, localStorage).saveLooks(next); }
    catch { setNotice("This Look is only available in this session."); }
  }

  function remember(next: StudioProject) {
    if (!owner || owner !== loadedOwner) return;
    setProject(next);
    const list = [next, ...projects.filter(p => p.id !== next.id)];
    setProjects(list);
    try { studioLibrary(owner, localStorage).saveProjects(list); }
    catch { setNotice("Project saved, but this browser could not store the project link."); }
  }

  function finishSubmission() {
    submitting.current = false;
    setBusy(false);
  }

  function reset() {
    operation.current?.abort();
    operation.current = new AbortController();
    finishSubmission();
    pendingSave.current = pendingDraft.current = relink.current = undefined;
    setActiveLook("illustrated");
    stopWatching.current?.();
    if (job.current) void cancelEditRun(job.current).catch(() => {});
    job.current = "";
    if (local.current) URL.revokeObjectURL(local.current);
    local.current = "";
    setProject(undefined);
    setBase(undefined);
    setFallbacks([]);
    setDraft(undefined);
    setFrame(0);
    setNotice("");
    setDownload("");
    setLowMotion(false);
    setSettings(defaultSettings);
    return operation.current.signal;
  }

  async function select(file: File) {
    if (owner !== loadedOwner) return;
    const accountSession = session.current;
    const previous = relink.current?.title === file.name ? relink.current : undefined;
    const retry = pendingDraft.current?.file === file ? pendingDraft.current : undefined;
    const signal = reset();
    relink.current = previous;
    const url = URL.createObjectURL(file);
    local.current = url;
    let localPreview = false;
    dispatch({type: "SELECT_FILE", file, objectUrl: url});
    try {
      const prepare = async () => {
        const end = await recordingDuration(url, signal);
        signal.throwIfAborted();
        setBase(buildLocalUploadProps({fileName: file.name, objectUrl: url, durationSec: end, degraded: true}).props);
        localPreview = true;
        setActiveLook("original");
        if (!owner) throw new Error("Sign in to prepare and save a draft.");
        const uploaded = await uploadVideoFile(file, progress => {
          if (!signal.aborted) dispatch({type: "UPLOAD_PROGRESS", progress});
        }, signal);
        signal.throwIfAborted();
        dispatch({type: "START_PROCESSING", label: "Preparing draft…"});
        // Finish receiving the run ID even if cancelled during submission.
        const {run_id: run} = await startEditRun({
          clip_id: uploaded.taskId || crypto.randomUUID(), source_path: uploaded.filePath, end,
        });
        if (signal.aborted) {
          // The owner cleanup detaches this operation before an account change.
          if (accountSession && !accountSession.signal.aborted) await cancelEditRun(run).catch(e => {
            if (operation.current?.signal === signal) setNotice("Could not confirm cancellation. " + message(e));
          });
          return;
        }
        job.current = run;
        const doc = await draftDocument(run, signal);
        signal.throwIfAborted();
        job.current = "";
        return {run, doc, file};
      };
      const prepared = retry || await prepare();
      signal.throwIfAborted();
      if (!prepared) return;
      pendingDraft.current = prepared;
      const {run, doc} = prepared;
      if (retry) dispatch({type: "START_PROCESSING", label: "Saving draft…"});
      localPreview = false;
      setDraft(doc);
      setBase(draftPreview(doc, url));
      setFrame(0);
      const {look, lowMotion, settings} = previous || {look: "illustrated" as const, lowMotion: false, settings: defaultSettings};
      setActiveLook(look);
      setLowMotion(lowMotion);
      setSettings(settings);
      const {project: saved, revision} = await createEditProject({
        clip_id: doc.clip_id, title: file.name.slice(0, 200),
        document: previous ? lookDocument(doc, look, lowMotion, settings) : doc, operation_id: run,
      });
      signal.throwIfAborted();
      if (!revision) throw new Error("Project has no draft revision.");
      pendingDraft.current = relink.current = undefined;
      remember({id: saved.id, title: file.name, revision: revision.id, run, look, lowMotion, settings});
      dispatch({type: "MARK_READY"});
    } catch (e) {
      if (signal.aborted) return;
      dispatch(localPreview ? {type: "MARK_DEGRADED", reason: message(e)} : {type: "FAIL", message: message(e)});
    }
  }

  async function restore(p: StudioProject) {
    if (!owner || owner !== loadedOwner || !projects.includes(p)) return;
    const signal = reset();
    setUpload({...INITIAL_UPLOAD_STATE, fileName: p.title, stage: "processing", stageLabel: "Opening project…"});
    try {
      const {doc, src, project: saved} = await openStudioProject(p, signal);
      signal.throwIfAborted();
      setDraft(doc);
      setBase(draftPreview(doc, src));
      setActiveLook(saved.look);
      setLowMotion(saved.lowMotion);
      setSettings(saved.settings);
      remember(saved);
      dispatch({type: "MARK_READY"});
    } catch (e) {
      if (signal.aborted) return;
      if (e instanceof RecordingUnavailable) relink.current = p;
      dispatch({type: "FAIL", message: message(e)});
    }
  }

  async function applyOrExport(render: boolean) {
    const signal = operation.current?.signal;
    if (!owner || owner !== loadedOwner || !project || !draft || !signal || signal.aborted || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setDownload("");
    setNotice(render ? "Submitting export…" : "Saving Look…");
    try {
      const document = lookDocument(draft, activeLook, lowMotion, settings);
      if (!render) {
        const key = JSON.stringify([project.revision, activeLook, lowMotion, settings]);
        if (pendingSave.current?.key !== key) pendingSave.current = {key, id: crypto.randomUUID()};
        const {revision} = await commitEditRevision(project.id, {
          document: revisionDocument(document), base_revision_id: project.revision,
          run_id: project.run, operation_id: pendingSave.current.id,
        });
        signal.throwIfAborted();
        pendingSave.current = undefined;
        setNotice("Look applied");
        remember({...project, look: activeLook, lowMotion, settings, revision: revision.id});
        finishSubmission();
        return;
      }
      const {job_id} = await editRequest<{job_id: string}>(encodeURIComponent(draft.clip_id) + "/render", {
        edit: document, require_remotion: true, idempotency_key: project.revision,
        schema_version: document.meta?.schema_version || "1.0.0",
      }, signal);
      signal.throwIfAborted();
      if (!job_id) throw new Error("The renderer did not return a job ID.");
      stopWatching.current = watchEditRender(job_id, status => {
        if (signal.aborted) return;
        if (isEditRenderComplete(status.status)) {
          setDownload(editRenderDownloadUrl(job_id, status.download_url));
          setNotice("Export ready");
          finishSubmission();
        } else if (isEditRenderFailed(status.status)) {
          setNotice(status.error || "Export failed");
          finishSubmission();
        } else setNotice("Export " + status.status);
      });
    } catch (e) {
      if (!signal.aborted) { finishSubmission(); setNotice(message(e)); }
    }
  }

  function cancel() {
    operation.current?.abort();
    stopWatching.current?.();
    finishSubmission();
    if (upload.file) dispatch({type: "CANCEL"});
    else setUpload({...INITIAL_UPLOAD_STATE, stage: "cancelled", stageLabel: "Opening cancelled. Select the project to try again."});
    if (job.current) {
      const previous = operation.current;
      void cancelEditRun(job.current).catch(e => {
        if (operation.current === previous) setNotice("Could not confirm cancellation. " + message(e));
      });
      job.current = "";
    }
  }

  function sample() {
    reset();
    const fixture = loadFixture12s();
    setFallbacks(fixture.fallbacks);
    setBase(fixture.props);
    setActiveLook("illustrated");
    dispatch({type: "LOAD_FIXTURE"});
  }

  const visible = owner === loadedOwner;
  const rail = {
    ...(visible ? settings : defaultSettings), savedLooks: visible ? savedLooks : [],
    onChangeDensity: (density: typeof settings.density) => setSettings({...settings, density}),
    onChangeBrandAccent: (brandAccent: string) => setSettings({...settings, brandAccent}),
    onChangeSfxVolume: (sfxVolume: number) => setSettings({...settings, sfxVolume}),
    onToggleSfxMuted: () => setSettings({...settings, sfxMuted: !settings.sfxMuted}),
    onSaveLook: (name: string) => {
      if (base && owner === loadedOwner) storeLooks([buildLookSnapshot(base, {
        name, lookId: activeLook, ...settings, lowMotionExport: lowMotion,
      }), ...savedLooks].slice(0, 12));
    },
    onApplySavedLook: ({lookId, lowMotionExport, density, brandAccent, sfxVolume, sfxMuted}: SavedLookSnapshot) => {
      setActiveLook(lookId);
      setLowMotion(lowMotionExport);
      setSettings({density, brandAccent, sfxVolume, sfxMuted});
    },
    onDeleteSavedLook: (id: string) => storeLooks(savedLooks.filter(item => item.id !== id)),
  };
  const settingsChanged = JSON.stringify(project?.settings) !== JSON.stringify(settings);
  return {projects: visible ? projects : [], project: visible ? project : undefined,
    fallbacks: visible ? fallbacks : [], base: visible ? preview : undefined, rail, settingsChanged,
    activeLook: visible ? activeLook : "illustrated" as const, setActiveLook, lowMotion: visible && lowMotion, setLowMotion, frame: visible ? frame : 0, setFrame,
    upload: visible ? upload : INITIAL_UPLOAD_STATE, notice: visible ? notice : "", busy: visible && busy,
    download: visible ? download : "", select, restore, applyOrExport, cancel, sample};
}
