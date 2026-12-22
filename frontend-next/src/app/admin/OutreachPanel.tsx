"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  Download,
  KeyRound,
  Mail,
  MessageSquareQuote,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  clearOutreachKeys,
  createCampaign,
  deleteLead,
  exportDraftsUrl,
  fetchCampaigns,
  fetchDrafts,
  fetchFeedbackRequests,
  fetchLeads,
  fetchOutreachKeys,
  fetchOutreachOverview,
  generateDrafts,
  importLeads,
  saveOutreachKeys,
  sendFeedbackRequests,
  testOutreachKeys,
  updateCampaign,
  updateDraft,
  type FeedbackRequestRow,
  type OutreachCampaign,
  type OutreachDraft,
  type OutreachKeysStatus,
  type OutreachLead,
  type OutreachOverview,
} from "@/lib/outreach";
import styles from "./admin.module.css";

type Notice = { kind: "ok" | "error"; text: string } | null;

function fmt(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function parseLeadRows(text: string): Array<Record<string, unknown>> {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (!lines.length) return [];
  const header = lines[0].toLowerCase();
  const hasHeader = header.includes("email") && (header.includes("name") || header.includes(","));
  const body = hasHeader ? lines.slice(1) : lines;
  return body.map((line) => {
    const cells = line.split(",").map((cell) => cell.trim());
    const [email = "", name = "", channel_url = "", subs = "", recent_video_title = "", recent_video_url = "", niche = "", notes = ""] = cells;
    return {
      email,
      name,
      channel_url,
      subscriber_count: subs ? Number(subs.replace(/[^\d]/g, "")) || null : null,
      recent_video_title,
      recent_video_url,
      niche,
      notes,
    };
  }).filter((row) => String(row.email || "").includes("@"));
}

function KeyVault({ status, onChange }: { status: OutreachKeysStatus | null; onChange: (next: OutreachKeysStatus) => void }) {
  const [keys, setKeys] = useState("");
  const [baseUrlDraft, setBaseUrlDraft] = useState<string | null>(null);
  const [modelDraft, setModelDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);

  // Server value wins until the founder edits the field; no state-sync effect.
  const baseUrl = baseUrlDraft ?? status?.base_url ?? "https://api.deepseek.com/v1";
  const model = modelDraft ?? status?.model ?? "deepseek-flash";

  async function save() {
    setBusy(true);
    setNotice(null);
    try {
      const next = await saveOutreachKeys({
        api_keys: keys.split(/[\n,]+/).map((key) => key.trim()).filter(Boolean),
        base_url: baseUrl.trim(),
        model: model.trim(),
      });
      setKeys("");
      onChange(next);
      setNotice({ kind: "ok", text: `${next.keys.length} key${next.keys.length === 1 ? "" : "s"} loaded in memory.` });
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Could not load keys." });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await testOutreachKeys();
      setNotice({ kind: "ok", text: `Fallback working. ${result.key} answered with ${result.model}.` });
      const next = await fetchOutreachKeys();
      onChange(next);
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Key test failed." });
    } finally {
      setBusy(false);
    }
  }

  async function clear() {
    setBusy(true);
    setNotice(null);
    try {
      await clearOutreachKeys();
      onChange({ configured: false, base_url: baseUrl, model, keys: [], expires_in_seconds: 0 });
      setNotice({ kind: "ok", text: "Keys cleared from backend memory." });
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Could not clear keys." });
    } finally {
      setBusy(false);
    }
  }

  return <section className={styles.outreachCard}>
    <div className={styles.outreachCardHead}>
      <div><p className={styles.eyebrow}>Agent setup</p><h2>Model pool (DeepSeek / Claude / any OpenAI-compatible)</h2><p>Paste 2–3 keys. They are tried in order and the next key takes over on failure. Point Base URL + Model at any provider — e.g. a free Claude route via an OpenAI-compatible gateway. Keys live in backend memory for 12 hours — never in the database, files, or logs.</p></div>
      <span className={`${styles.outreachPill} ${status?.configured ? styles.outreachPillOk : ""}`}><KeyRound size={13} />{status?.configured ? `${status.keys.length} loaded` : "Not loaded"}</span>
    </div>
    <div className={styles.outreachGrid}>
      <label className={styles.outreachField}><span>API keys (one per line)</span><textarea rows={3} value={keys} onChange={(event) => setKeys(event.target.value)} placeholder="sk-…&#10;sk-…&#10;sk-…" autoComplete="off" spellCheck={false} /></label>
      <div className={styles.outreachTwoCol}>
        <label className={styles.outreachField}><span>Base URL</span><input value={baseUrl} onChange={(event) => setBaseUrlDraft(event.target.value)} /></label>
        <label className={styles.outreachField}><span>Model</span><input value={model} onChange={(event) => setModelDraft(event.target.value)} /></label>
      </div>
    </div>
    <div className={styles.outreachActions}>
      <button className={styles.primaryButton} type="button" disabled={busy || !keys.trim()} onClick={() => void save()}><KeyRound size={15} />Load keys</button>
      <button className={styles.outlineButton} type="button" disabled={busy || !status?.configured} onClick={() => void test()}><Sparkles size={15} />Test fallback</button>
      <button className={styles.outlineButton} type="button" disabled={busy || !status?.configured} onClick={() => void clear()}><Trash2 size={15} />Clear</button>
    </div>
    {notice && <p className={notice.kind === "ok" ? styles.outreachNoticeOk : styles.outreachNoticeError}>{notice.text}</p>}
    {status?.configured ? <div className={styles.outreachKeyList}>{status.keys.map((key, index) => <div key={key.masked + index} className={styles.outreachKeyRow}><span className={styles.outreachKeyIndex}>{index + 1}</span><code>{key.masked}</code><span className={key.available ? styles.outreachPillOk : styles.outreachPillWarn}>{key.available ? "ready" : `cooldown ${key.cooldown_seconds}s`}</span><small>{key.successes} ok · {key.failures} failed{key.last_error ? ` · ${key.last_error}` : ""}</small></div>)}</div> : null}
  </section>;
}

function Funnel({ steps }: { steps: Array<{ label: string; value: number }> }) {
  const max = Math.max(...steps.map((step) => step.value), 1);
  return <div className={styles.funnel}>
    {steps.map((step) => <div key={step.label} className={styles.funnelRow}>
      <span>{step.label}</span>
      <div className={styles.funnelTrack}><div className={styles.funnelFill} style={{ width: `${Math.max((step.value / max) * 100, step.value ? 4 : 1)}%` }} /></div>
      <b>{step.value}</b>
    </div>)}
  </div>;
}

function ScoreDistribution({ rows }: { rows: FeedbackRequestRow[] }) {
  const scores = rows.filter((row) => row.score).map((row) => row.score as number);
  const counts = Array.from({ length: 10 }, (_, index) => scores.filter((score) => score === index + 1).length);
  const max = Math.max(...counts, 1);
  if (!scores.length) return null;
  return <div className={styles.distroGrid} role="img" aria-label={`Feedback scores: ${counts.map((count, index) => `${index + 1}:${count}`).join(", ")}`}>
    {counts.map((count, index) => <div key={index} className={styles.distroCol}>
      <span className={styles.distroVal}>{count || ""}</span>
      <div className={styles.distroBar} style={{ height: `${Math.max((count / max) * 100, count ? 8 : 2)}%` }} />
      <span className={styles.distroNum}>{index + 1}</span>
    </div>)}
  </div>;
}

export default function OutreachPanel({ section }: { section: "outreach" | "feedback" }) {
  const [overview, setOverview] = useState<OutreachOverview | null>(null);
  const [campaigns, setCampaigns] = useState<OutreachCampaign[]>([]);
  const [selectedCampaign, setSelectedCampaign] = useState("");
  const [leads, setLeads] = useState<OutreachLead[]>([]);
  const [drafts, setDrafts] = useState<OutreachDraft[]>([]);
  const [feedback, setFeedback] = useState<FeedbackRequestRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);

  const [showCampaignForm, setShowCampaignForm] = useState(false);
  const [campaignDraft, setCampaignDraft] = useState({ name: "", goal: "", ideal_customer: "", offer: "", tone: "direct, warm, specific", message_format: "" });
  const [leadText, setLeadText] = useState("");
  const [formatDraft, setFormatDraft] = useState<string | null>(null);
  const [feedbackEmails, setFeedbackEmails] = useState("");
  const [feedbackNote, setFeedbackNote] = useState("");
  const [feedbackAll, setFeedbackAll] = useState(true);

  const selected = useMemo(() => campaigns.find((campaign) => campaign.id === selectedCampaign) || null, [campaigns, selectedCampaign]);

  const loadCore = useCallback(async () => {
    try {
      const [nextOverview, campaignData, feedbackData] = await Promise.all([
        fetchOutreachOverview(),
        fetchCampaigns(),
        fetchFeedbackRequests(),
      ]);
      setOverview(nextOverview);
      setCampaigns(campaignData.campaigns);
      setFeedback(feedbackData.requests);
      setSelectedCampaign((current) => current || campaignData.campaigns[0]?.id || "");
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Could not load outreach data." });
    } finally {
      setLoading(false);
    }
  }, []);

  const loadPipeline = useCallback(async (campaignId: string) => {
    if (!campaignId) return;
    try {
      const [leadData, draftData] = await Promise.all([fetchLeads(campaignId), fetchDrafts(campaignId)]);
      setLeads(leadData.leads);
      setDrafts(draftData.drafts);
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Could not load leads." });
    }
  }, []);

  useEffect(() => {
    const id = window.setTimeout(() => void loadCore(), 0);
    return () => window.clearTimeout(id);
  }, [loadCore]);
  useEffect(() => {
    const id = window.setTimeout(() => void loadPipeline(selectedCampaign), 0);
    return () => window.clearTimeout(id);
  }, [selectedCampaign, loadPipeline]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setNotice(null);
    try { await action(); } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Action failed." });
    } finally { setBusy(false); }
  }

  async function handleCreateCampaign() {
    await run(async () => {
      const created = await createCampaign(campaignDraft);
      setCampaigns((current) => [created.campaign, ...current]);
      setSelectedCampaign(created.campaign.id);
      setCampaignDraft({ name: "", goal: "", ideal_customer: "", offer: "", tone: "direct, warm, specific", message_format: "" });
      setShowCampaignForm(false);
      setNotice({ kind: "ok", text: "Campaign created." });
    });
  }

  async function handleImport() {
    if (!selectedCampaign) return;
    const rows = parseLeadRows(leadText);
    if (!rows.length) { setNotice({ kind: "error", text: "Add at least one email line." }); return; }
    await run(async () => {
      const result = await importLeads(selectedCampaign, rows);
      setLeadText("");
      await loadPipeline(selectedCampaign);
      await loadCore();
      setNotice({ kind: "ok", text: `${result.created} leads added, ${result.skipped} skipped.` });
    });
  }

  async function handleGenerate() {
    if (!selectedCampaign) return;
    await run(async () => {
      const result = await generateDrafts(selectedCampaign, [], 3);
      await loadPipeline(selectedCampaign);
      await loadCore();
      if (result.drafts.length) {
        setNotice({ kind: "ok", text: `${result.drafts.length} draft${result.drafts.length === 1 ? "" : "s"} generated for review.` });
      } else {
        setNotice({ kind: "error", text: result.errors[0]?.error || "No drafts generated." });
      }
    });
  }

  async function handleDraftStatus(id: string, status: "approved" | "rejected") {
    await run(async () => {
      await updateDraft(id, { status });
      setDrafts((current) => current.map((draft) => draft.id === id ? { ...draft, status } : draft));
      await loadCore();
    });
  }

  async function handleSendFeedback() {
    await run(async () => {
      const emails = feedbackEmails.split(/[\n,]+/).map((email) => email.trim()).filter(Boolean);
      if (!feedbackAll && !emails.length) {
        setNotice({ kind: "error", text: "Enter at least one verified user email, or choose all users." });
        return;
      }
      const result = await sendFeedbackRequests({
        all_users: feedbackAll,
        emails: feedbackAll ? [] : emails,
        limit: 25,
        custom_note: feedbackNote,
      });
      setFeedbackEmails("");
      setFeedbackNote("");
      await loadCore();
      setNotice({
        kind: result.sent.length ? "ok" : "error",
        text: result.sent.length
          ? `${result.sent.length} personalized feedback email${result.sent.length === 1 ? "" : "s"} sent.`
          : result.failed[0]?.error || "No emails sent.",
      });
    });
  }

  if (loading) return <div className={styles.recordsLoading}><span className={styles.loadingMark} aria-hidden="true" />Loading outreach workspace…</div>;

  if (section === "feedback") {
    return <div className={styles.outreachShell}>
      <header className={styles.outreachHead}>
        <div><p className={styles.eyebrow}>Product learning loop</p><h1>User feedback</h1><p>Send a personalized email tied to each creator&apos;s real usage. Replies land here and in the founder inbox.</p></div>
        <button className={styles.outlineButton} type="button" onClick={() => void loadCore()} disabled={busy}><RefreshCw size={14} />Refresh</button>
      </header>
      {notice && <p className={notice.kind === "ok" ? styles.outreachNoticeOk : styles.outreachNoticeError}>{notice.text}</p>}
      {feedback.some((row) => row.score) && <section className={styles.outreachCard}>
        <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Sentiment</p><h2>Score distribution</h2><p>How well users say RelatiV is working, 1 (broken) to 10 (effortless).</p></div><span className={styles.outreachPill}><MessageSquareQuote size={13} />avg {(() => { const scores = feedback.filter((row) => row.score).map((row) => row.score as number); return scores.length ? (scores.reduce((a, b) => a + b, 0) / scores.length).toFixed(1) : "—"; })()}/10</span></div>
        <ScoreDistribution rows={feedback} />
      </section>}
      <section className={styles.outreachCard}>
        <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Personalized request</p><h2>Ask the right users</h2><p>Each email mentions their actual clip count and plan, then links to a private form.</p></div><span className={styles.outreachPill}><MessageSquareQuote size={13} />{feedback.filter((row) => row.status === "submitted").length} responses</span></div>
        <label className={styles.outreachCheck}><input type="checkbox" checked={feedbackAll} onChange={(event) => setFeedbackAll(event.target.checked)} /><span>Send to the 25 most recent verified users</span></label>
        {!feedbackAll && <label className={styles.outreachField}><span>Verified user emails</span><textarea rows={3} value={feedbackEmails} onChange={(event) => setFeedbackEmails(event.target.value)} placeholder="creator@example.com" /></label>}
        <label className={styles.outreachField}><span>Optional personal note (inserted into every email)</span><textarea rows={2} value={feedbackNote} onChange={(event) => setFeedbackNote(event.target.value)} placeholder="I'm tightening the clip editor this week and your experience would change what I build next." /></label>
        <div className={styles.outreachActions}><button className={styles.primaryButton} type="button" disabled={busy} onClick={() => void handleSendFeedback()}><Mail size={15} />Send feedback requests</button></div>
      </section>
      <section className={styles.outreachCard}>
        <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Responses</p><h2>What users are telling you</h2></div></div>
        {feedback.length ? <div className={styles.outreachTableWrap}><table className={styles.outreachTable}><thead><tr><th>User</th><th>Status</th><th>Score</th><th>What is breaking</th><th>Most useful</th><th>Sent</th></tr></thead><tbody>
          {feedback.map((row) => <tr key={row.id}><td>{row.email}<small>{String(row.context?.plan_tier || "")}</small></td><td><span className={row.status === "submitted" ? styles.outreachPillOk : row.status === "failed" ? styles.outreachPillWarn : styles.outreachPill}>{row.status}</span></td><td>{row.score ? `${row.score}/10` : "—"}</td><td className={styles.outreachCellText}>{row.responses?.what_broken || "—"}</td><td className={styles.outreachCellText}>{row.responses?.most_useful || row.responses?.improve || "—"}</td><td>{fmt(row.sent_at || row.created_at)}</td></tr>)}
        </tbody></table></div> : <div className={styles.outreachEmpty}><MessageSquareQuote size={18} />No feedback requests yet.</div>}
      </section>
    </div>;
  }

  return <div className={styles.outreachShell}>
    <header className={styles.outreachHead}>
      <div><p className={styles.eyebrow}>Founder-led growth</p><h1>Outreach Agent</h1><p>Your DeepSeek (or any OpenAI-compatible) agent: load keys, define the format, import creators, review drafts. Nothing sends without approval.</p></div>
      <div className={styles.outreachStats}>
        <span><b>{overview?.counts.leads || 0}</b> leads</span>
        <span><b>{overview?.counts.drafts_pending || 0}</b> pending</span>
        <span><b>{overview?.counts.drafts_approved || 0}</b> approved</span>
      </div>
    </header>
    {notice && <p className={notice.kind === "ok" ? styles.outreachNoticeOk : styles.outreachNoticeError}>{notice.text}</p>}

    <KeyVault status={overview?.keys || null} onChange={(next) => setOverview((current) => current ? { ...current, keys: next } : current)} />

    <section className={styles.outreachCard}>
      <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Pipeline health</p><h2>From lead to approved message</h2><p>Every stage requires you. Nothing leaves the building unapproved.</p></div></div>
      <Funnel steps={[
        { label: "Leads", value: overview?.counts.leads || 0 },
        { label: "Drafted", value: (overview?.counts.drafts_pending || 0) + (overview?.counts.drafts_approved || 0) },
        { label: "Approved", value: overview?.counts.drafts_approved || 0 },
      ]} />
    </section>

    <section className={styles.outreachCard}>
      <div className={styles.outreachCardHead}>
        <div><p className={styles.eyebrow}>Campaigns</p><h2>Who are we writing to?</h2><p>Keep the target narrow. A campaign is one offer, one audience, and one tone.</p></div>
        <button className={styles.outlineButton} type="button" onClick={() => setShowCampaignForm((value) => !value)}>{showCampaignForm ? <X size={14} /> : <Plus size={14} />}{showCampaignForm ? "Cancel" : "New campaign"}</button>
      </div>
      {showCampaignForm && <div className={styles.outreachFormGrid}>
        <label className={styles.outreachField}><span>Name</span><input value={campaignDraft.name} onChange={(event) => setCampaignDraft({ ...campaignDraft, name: event.target.value })} placeholder="Podcast creators · 5K–100K" /></label>
        <label className={styles.outreachField}><span>Ideal customer</span><textarea rows={2} value={campaignDraft.ideal_customer} onChange={(event) => setCampaignDraft({ ...campaignDraft, ideal_customer: event.target.value })} placeholder="English-speaking interview creators, 5K–100K subscribers, 20+ minute episodes, at least twice monthly." /></label>
        <label className={styles.outreachField}><span>Offer</span><textarea rows={2} value={campaignDraft.offer} onChange={(event) => setCampaignDraft({ ...campaignDraft, offer: event.target.value })} placeholder="We turn one recent episode into 5 ready-to-post clips. First sample is free." /></label>
        <label className={styles.outreachField}><span>Goal</span><input value={campaignDraft.goal} onChange={(event) => setCampaignDraft({ ...campaignDraft, goal: event.target.value })} placeholder="Book a 10-minute demo" /></label>
        <label className={styles.outreachField}><span>Message format (the agent follows this structure)</span><textarea rows={4} value={campaignDraft.message_format} onChange={(event) => setCampaignDraft({ ...campaignDraft, message_format: event.target.value })} placeholder={"1. One-line hook referencing their latest video\n2. Why I'm emailing (one sentence)\n3. The offer: one episode → 5 clips, first sample free\n4. Ask: reply \"send one\" and it's yours\n5. Sign-off: — Deepraj, founder of RelatiV"} /></label>
        <div className={styles.outreachActions}><button className={styles.primaryButton} type="button" disabled={busy || campaignDraft.name.trim().length < 2} onClick={() => void handleCreateCampaign()}><Check size={15} />Create campaign</button></div>
      </div>}
      <div className={styles.outreachCampaignRow}>
        {campaigns.map((campaign) => <button key={campaign.id} type="button" className={`${styles.outreachCampaignChip} ${campaign.id === selectedCampaign ? styles.outreachCampaignActive : ""}`} onClick={() => { setFormatDraft(null); setSelectedCampaign(campaign.id); }}><b>{campaign.name}</b><small>{campaign.status} · {campaign.tone}</small></button>)}
        {!campaigns.length && <div className={styles.outreachEmpty}><Send size={18} />Create your first campaign to start.</div>}
      </div>
      {selected && <div className={styles.outreachCampaignDetail}>
        <p><b>Audience:</b> {selected.ideal_customer || "—"}</p>
        <p><b>Offer:</b> {selected.offer || "—"}</p>
        <label className={styles.outreachField}><span>Message format (agent follows this structure)</span><textarea rows={4} value={formatDraft ?? selected.message_format ?? ""} onChange={(event) => setFormatDraft(event.target.value)} placeholder="1. Hook referencing their latest video&#10;2. Why I'm emailing&#10;3. Offer + ask&#10;4. Sign-off" /></label>
        {formatDraft !== null && formatDraft !== (selected.message_format || "") && <div className={styles.outreachActions}><button className={styles.primaryButton} type="button" disabled={busy} onClick={() => void run(async () => { const updated = await updateCampaign(selected.id, { message_format: formatDraft }); setCampaigns((current) => current.map((c) => c.id === updated.campaign.id ? updated.campaign : c)); setFormatDraft(null); setNotice({ kind: "ok", text: "Message format saved." }); })}><Check size={15} />Save format</button><button className={styles.outlineButton} type="button" onClick={() => setFormatDraft(null)}>Discard</button></div>}
      </div>}
    </section>

    {selectedCampaign && <>
      <section className={styles.outreachCard}>
        <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Leads</p><h2>Import creator rows</h2><p>Paste CSV lines: email, name, channel URL, subscribers, recent video title, recent video URL, niche, notes. Only email is required. Rules-based scoring runs on import.</p></div><span className={styles.outreachPill}><Upload size={13} />{leads.length} in campaign</span></div>
        <label className={styles.outreachField}><span>Lead rows</span><textarea rows={5} value={leadText} onChange={(event) => setLeadText(event.target.value)} placeholder={"creator@example.com,Alex,https://youtube.com/@alex,42000,Why founders burn out,https://youtube.com/watch?v=…,Founder interviews,Met at SaaStr"} /></label>
        <div className={styles.outreachActions}><button className={styles.primaryButton} type="button" disabled={busy || !leadText.trim()} onClick={() => void handleImport()}><Upload size={15} />Import leads</button><button className={styles.outlineButton} type="button" disabled={busy || !leads.length} onClick={() => void handleGenerate()}><Sparkles size={15} />Generate 3 drafts</button><button className={styles.outlineButton} type="button" disabled={busy || !selectedCampaign} onClick={() => window.location.assign(exportDraftsUrl(selectedCampaign))}><Download size={15} />Export approved</button></div>
        {leads.length ? <div className={styles.outreachTableWrap}><table className={styles.outreachTable}><thead><tr><th>Creator</th><th>Fit</th><th>Why</th><th>Status</th><th></th></tr></thead><tbody>{leads.map((lead) => <tr key={lead.id}><td>{lead.name || lead.email.split("@")[0]}<small>{lead.email} · {lead.subscriber_count ? `${lead.subscriber_count.toLocaleString()} subs` : "subs unknown"}</small></td><td><span className={styles.outreachScore}>{lead.fit_score ?? "—"}</span></td><td className={styles.outreachCellText}>{(lead.fit_reasons || []).join(" · ") || "—"}</td><td><span className={styles.outreachPill}>{lead.status}</span></td><td><button className={styles.iconButton} type="button" aria-label={`Remove ${lead.email}`} onClick={() => void run(async () => { await deleteLead(lead.id); setLeads((current) => current.filter((row) => row.id !== lead.id)); })}><Trash2 size={13} /></button></td></tr>)}</tbody></table></div> : <div className={styles.outreachEmpty}><AlertTriangle size={18} />No leads yet. Paste a few creator rows above.</div>}
      </section>

      <section className={styles.outreachCard}>
        <div className={styles.outreachCardHead}><div><p className={styles.eyebrow}>Review queue</p><h2>Drafts</h2><p>Read every message before approving. The model only sees the facts you supplied.</p></div><span className={styles.outreachPill}><Sparkles size={13} />{drafts.filter((draft) => draft.status === "draft").length} to review</span></div>
        {drafts.length ? <div className={styles.outreachDraftList}>{drafts.map((draft) => <DraftCard key={`${draft.id}:${draft.updated_at}`} draft={draft} onStatus={handleDraftStatus} onSaved={() => void loadPipeline(selectedCampaign)} />)}</div> : <div className={styles.outreachEmpty}><Sparkles size={18} />Generate drafts from qualified leads.</div>}
      </section>
    </>}
  </div>;
}

function DraftCard({ draft, onStatus, onSaved }: { draft: OutreachDraft; onStatus: (id: string, status: "approved" | "rejected") => Promise<void>; onSaved: () => void }) {
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");

  async function save() {
    setSaving(true);
    setNotice("");
    try {
      await updateDraft(draft.id, { subject, body });
      setNotice("Saved");
      onSaved();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  return <article className={styles.outreachDraft}>
    <div className={styles.outreachDraftMeta}><span className={draft.status === "approved" ? styles.outreachPillOk : draft.status === "rejected" ? styles.outreachPillWarn : styles.outreachPill}>{draft.status}</span><small>{draft.model} · {Math.round((draft.confidence || 0) * 100)}% confidence</small></div>
    <label className={styles.outreachField}><span>Subject</span><input value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
    <label className={styles.outreachField}><span>Email body</span><textarea rows={7} value={body} onChange={(event) => setBody(event.target.value)} /></label>
    {draft.risk_flags?.length ? <p className={styles.outreachRisk}><AlertTriangle size={13} />{draft.risk_flags.join(" · ")}</p> : null}
    <div className={styles.outreachActions}>
      <button className={styles.outlineButton} type="button" disabled={saving} onClick={() => void save()}>{saving ? "Saving…" : "Save edits"}</button>
      <button className={styles.primaryButton} type="button" disabled={saving || draft.status === "approved"} onClick={() => void onStatus(draft.id, "approved")}><Check size={15} />Approve</button>
      <button className={styles.outlineButton} type="button" disabled={saving || draft.status === "rejected"} onClick={() => void onStatus(draft.id, "rejected")}><X size={15} />Reject</button>
    </div>
    {notice && <p className={styles.outreachNoticeOk}>{notice}</p>}
  </article>;
}
