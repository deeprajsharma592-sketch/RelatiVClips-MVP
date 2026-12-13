# Legal & compliance pages — RelatiV launch plan

Status: drafting plan · Not legal advice — have counsel review before publishing.
Benchmarked against OpusClip, Submagic and Klap (fetched 2026-12-13).

## The gap today

The signup form already requires accepting "Terms of Service and Privacy
Policy", but **neither page exists** — there is no `/terms`, `/privacy`,
`/security` or cookie notice in `frontend-next/src/app`. You are taking money
(Polar), processing uploaded video, and scanning faces in frames, with no
published legal basis. That is the single biggest compliance risk right now.

## Priority matrix

| Priority | Page | Why now |
|---|---|---|
| **P0 — before next payment** | Terms of Service | Contract, refunds, credits, IP licence, liability |
| **P0** | Privacy Policy | GDPR/CCPA/India DPDP; you already collect and process video |
| **P0** | Cookie Policy / consent | Only if you run analytics or marketing pixels |
| **P0** | Refund & Cancellation Policy | Consumer-law requirement in EU/UK/India; Polar disputes |
| **P1 — within 2 weeks** | Security / Trust page | Buyers ask; Submagic + OpusClip both publish one |
| **P1** | Subprocessor list | GDPR Art. 28; required for brand/enterprise deals |
| **P1** | DMCA / Copyright + takedown | You host user video and download YouTube sources |
| **P1** | Acceptable Use Policy | Abuse, CSAM, impersonation, scraping, resale |
| **P2 — marketplace launch** | Creator/Brand/Clipper terms | Payouts, CPM, disputes, taxes, fraud |
| **P2** | DPA (downloadable) | Brand/agency procurement; SCCs for EU |
| **P2** | Grievance / contact page | India IT Rules 2021 grievance officer |
| **P3** | AI disclosure page | Model providers, face data, opt-out |
| **P3** | Accessibility statement | Enterprise/brand deals, EU Accessibility Act |

## What each page must contain (RelatiV-specific)

### 1. Terms of Service (`/terms`)

- **Who may use it** — 18+ (or 16 with guardian); business authority clause.
- **Accounts** — one person per account, credential responsibility, Google/Supabase sign-in.
- **Service description** — AI clipping of long-form video into 9:16 shorts; outputs are suggestions, user reviews/publishes.
- **Your content** — you must own or have permission for every source (uploads, YouTube URLs, Drive files). Explicit representation that downloading/processing third-party video does not violate rights.
- **Licence you grant RelatiV** — limited, revocable, worldwide licence to host, transcode, analyse (including face detection), and render your content solely to provide the service; delete on request.
- **Output ownership** — user owns rendered clips, subject to source rights and platform terms; RelatiV owns the software, templates, models, and the "look".
- **Credits & plans** — what a credit buys, expiry, no cash value, fair-use, overage, rollover.
- **Payments** — Polar as merchant of record, auto-renewal, price changes with notice, taxes/VAT/GST, failed payments, chargebacks.
- **Refunds** — link to `/refund-policy`; EU/UK 14-day digital-service withdrawal carve-out once rendering starts; India Consumer Protection Act 2019.
- **Acceptable use** — link to `/acceptable-use`; prohibited content, no CSAM, no non-consensual likeness/voice, no scraping the service, no reselling credits, no evading limits.
- **AI outputs** — no guarantee of accuracy/virality; user must review before publishing; platform AI-label rules are the user's responsibility.
- **Marketplace terms** (phase 2) — brand campaigns, clipper eligibility, CPM/slots, payout timing, fraud, tax responsibility, 1099-K/GST where applicable.
- **Third-party platforms** — YouTube/Google, TikTok, Instagram, LinkedIn terms apply; API Services user data handling (see Submagic's model).
- **Copyright/DMCA** — link to `/dmca`; repeat-infringer termination.
- **Suspension/termination** — for breach, abuse, non-payment; data export window.
- **Disclaimers** — as-is, no warranty of uptime/quality; beta features.
- **Liability cap** — fees paid in the last 12 months (or a fixed floor); exclude indirect damages; carve-outs where law forbids.
- **Indemnity** — user indemnifies for content rights and unlawful use.
- **Governing law & venue** — India (if the entity is Indian) or Delaware, consistent with your incorporation; consumer protections of user's country still apply.
- **Changes** — notice for material changes; continued use = acceptance.
- **Contact** — legal@relativclips.com.

### 2. Privacy Policy (`/privacy`)

Mirror the structure OpusClip/Submagic use — regulators recognise it:

- **Controller identity** — legal entity, registered address, DPO/privacy contact.
- **Data inventory table** (category → purpose → legal basis → recipients):

| Category | Examples | Purpose | Basis |
|---|---|---|---|
| Account | name, email, Google ID | auth, support | contract |
| Content | uploaded video/audio, YouTube URLs, transcripts, rendered clips | provide service | contract |
| **Face/vision data** | face box coordinates per frame, track IDs | framing, stacking, captions placement | contract / legitimate interest |
| Usage | pages, clicks, IP, device, timestamps | security, analytics | legitimate interest / consent |
| Payments | customer ID, last4, invoices (via Polar) | billing, tax | contract/legal obligation |
| Social | connected account handle, tokens, post stats | publishing you request | consent |
| Communications | support emails, feedback responses | support | legitimate interest |
| AI inputs | transcript/frames sent to model providers | generate edits | contract |

- **Face data section (non-negotiable for you)** — you run OpenCV/MediaPipe tracking and stack faces. State: positions only, no recognition/identification, no biometric templates, not sold, retention period, runs on your infrastructure, sent to model providers only when needed for framing. Submagic publishes exactly this; do the same.
- **AI processing section** — name the providers and what they receive (transcripts, keyframes, prompts): DeepSeek/JarvisLabs (OpenAI-compatible endpoints), any image/video generation provider, Monid (transcripts/metadata), plus your self-hosted models. State DPAs are in place.
- **YouTube API Services** — if you fetch transcripts/metadata or publish, include Google's required disclosure and link to Google Privacy Policy + revoke access at myaccount.google.com.
- **Connected social accounts** — tokens stored encrypted, revocable, what is posted only on request.
- **Cookies** — link `/cookies`; categories; consent mechanism; no non-essential cookies before consent (EU/UK).
- **Retention** — be concrete: temp render files 24–48 h; source uploads N days after render; clips until deletion; transcripts cached N days; account data until deletion + 30-day backups; invoices 7–10 years.
- **Sharing/subprocessors** — link `/subprocessors`; no sale of personal data; legal requests; business transfer.
- **International transfers** — US/EU/India hosting; SCCs + UK addendum; India DPDP cross-border note.
- **Rights** — access, correction, deletion, portability, restriction, objection, withdraw consent, non-discrimination; how to exercise (email + in-app delete); response timelines (30 days GDPR, 45 CCPA, 30 DPDP).
- **AI training opt-out** — commit that customer content is **not** used to train foundation models; if you ever use it, provide an opt-out (OpusClip has one).
- **Children** — not for under 16/18; COPPA statement.
- **Security summary** — link `/security`.
- **Complaints** — supervisory authority list; India Data Protection Board.
- **Version + last updated** + changelog.

### 3. Cookie Policy (`/cookies`)

Only if you add analytics/marketing. Table of cookie name, provider, purpose,
duration, type (essential/analytics/marketing), plus a consent banner that
blocks non-essential cookies until opt-in (GDPR) and honours GPC.

### 4. Refund & Cancellation (`/refund-policy`)

- Monthly: cancel anytime, access until period end.
- EU/UK 14-day withdrawal **unless** digital content/service started with express consent (state this at checkout).
- Unused credits: refundable only within X days and only if unspent.
- Failed renders: automatic credit restore (state the SLA).
- Chargebacks: account suspension pending resolution.
- How to request; processing time (5–10 business days).

### 5. Security / Trust (`/security`)

What you can truthfully claim today:

- Encryption in transit (TLS 1.2+) and at rest (Supabase/managed disk).
- Auth: Supabase + server-side session cookies; admin passkeys + email-code fallback; least-privilege admin.
- Isolation: per-user media paths, signed short-lived media URLs, no public buckets.
- Secrets: server-side env only, never in the frontend; rotation policy.
- Retention: automated temp-file cleanup; account deletion cascade.
- Logging/audit: admin actions audited; no raw IPs stored (hashed).
- Backups: daily DB dumps, restore tested quarterly.
- Incident response: 72-hour GDPR breach notification commitment; status page.
- Vulnerability disclosure: security@relativclips.com + safe-harbour statement.
- Subprocessors link.
- **Do not claim** SOC 2, ISO 27001 or "HIPAA compliant" until certified.

### 6. Subprocessors (`/subprocessors`)

Publish the real list with purpose + region:

| Provider | Purpose | Region |
|---|---|---|
| Supabase | auth, Postgres | US/EU |
| Cloudflare | DNS, tunnel, CDN | global |
| VPS/Hetzner | app + render workers | EU |
| Polar | payments (merchant of record) | US/EU |
| DeepSeek / JarvisLabs | LLM editing, critique | US/IN |
| Monid | free transcript/metadata fallback | US |
| Resend/SMTP | transactional email | US |
| YouTube/Google API | source metadata, transcripts, publishing | US |
| Storage provider (R2/S3) | media if adopted | — |

Commit to 30-day notice before adding a new subprocessor.

### 7. DMCA / Copyright (`/dmca`)

- Designated agent name, address, email (required for US safe harbour).
- Notice contents (signature, work, location, good-faith statement, perjury statement).
- Counter-notice procedure; 10–14 day restoration.
- Repeat-infringer termination.
- India: grievance officer + IT Rules 2021 takedown workflow.

### 8. Acceptable Use (`/acceptable-use`)

Prohibited: CSAM, non-consensual intimate imagery, deepfakes of real people
without consent, voice/likeness cloning without permission, hate/harassment,
malware, scraping the platform, credential sharing, reselling credits/API,
circumventing quotas, spamming connected platforms, evading copyright.

### 9. Marketplace terms (phase 2)

Separate documents per role: **Creator**, **Brand**, **Clipper**. Cover
campaign acceptance, deliverables, review windows, CPM/slot payout math,
chargebacks, fraud, taxes (clipper responsible; 1099-K/GST where required),
payout minimums and timing, dispute escalation, platform-fee changes.

### 10. DPA (`/dpa`)

Downloadable PDF for brand/agency customers: processing purpose, duration,
categories, security measures, subprocessor list, SCCs + UK addendum, audit
rights, deletion/return, breach notification.

## Competitor benchmark

| Element | OpusClip | Submagic | Klap | RelatiV |
|---|---|---|---|---|
| Detailed privacy w/ legal-basis table | ✅ | ✅ | basic | **needed** |
| Named subprocessor table | ✅ (trust portal) | ✅ (full table) | ❌ | **needed** |
| Face/vision data section | ❌ | ✅ **explicit** | ❌ | **needed** (you run CV) |
| AI-provider disclosure | partial | ✅ named providers | ❌ | **needed** |
| YouTube API Services clause | partial | ✅ | ✅ | **needed** |
| DMCA + designated agent | ✅ | partial | ❌ | **needed** |
| Refund policy | ✅ | ✅ | ✅ detailed | **needed** |
| Trust/security page | ✅ | partial | ❌ | **needed** |
| AI-training opt-out | ✅ | ❌ | ❌ | recommended |
| Marketplace/payout terms | n/a | n/a | n/a | **unique to you** |

Takeaways: Submagic is the best model for your privacy page (face data + AI +
subprocessors). OpusClip is the best model for terms + DMCA + state-law
sections. Klap shows the minimum viable terms — do more than Klap.

## Jurisdiction coverage

| Regime | Trigger | What it requires |
|---|---|---|
| India DPDP Act 2023 | your entity/users in India | notice, consent, grievance officer, breach notice, erasure |
| India IT Rules 2021 | hosting user content | grievance officer, takedown timelines, monthly reports |
| GDPR + UK GDPR | any EU/UK user | lawful basis, rights, SCCs, DPO contact, cookie consent |
| CCPA/CPRA + ~12 states | US users | notice at collection, opt-out of sale/share, deletion |
| COPPA | US children | 13+ minimum, no knowing collection |
| EU AI Act (transparency) | AI-generated media | disclose synthetic/altered content; platform labelling |
| Consumer law (EU/UK/IN) | paid subscriptions | clear pricing, cancellation, refunds, no dark patterns |

## Implementation checklist (in repo)

- [ ] Add routes: `/terms`, `/privacy`, `/cookies`, `/refund-policy`, `/security`, `/subprocessors`, `/dmca`, `/acceptable-use`, `/grievance` (+ `/dpa` PDF later).
- [ ] Footer links on every page; signup checkbox links real pages.
- [ ] Record accepted version + timestamp at signup (`terms_version`, `privacy_version`) in `users`.
- [ ] Cookie consent banner before any analytics/marketing script.
- [ ] In-app account deletion + data export (GDPR/CCPA/DPDP).
- [ ] `legal@`, `privacy@`, `security@`, `dmca@` mailboxes or aliases.
- [ ] Publish "Last updated" + version history.
- [ ] Incident-response runbook (who, within 72 h, status page).
- [ ] Vendor DPAs: Supabase, Cloudflare, Polar, DeepSeek/JarvisLabs, Monid, email provider.
- [ ] Confirm entity (India Pvt Ltd vs US LLC) before naming the controller and governing law.

## Effort & cost

| Item | Effort | Notes |
|---|---|---|
| Draft all pages from templates | 1–2 days | can start from OpusClip/Submagic structure |
| Lawyer review (India + EU/US) | 3–7 days, $300–$1,500 | essential for limitation of liability, DPDP, marketplace payouts |
| Engineering (routes, consent, acceptance tracking) | 1–2 days | fits existing Next.js app |
| DPA + SCC pack | 2–4 h + counsel | needed for brand deals |

## Immediate next steps

1. Confirm the legal entity and governing law (India vs US).
2. Draft `/terms` and `/privacy` first (they unblock signup + payments).
3. Add `/refund-policy` before the next Polar checkout.
4. Then security, subprocessors, DMCA, acceptable use.
5. Only after that: marketplace role terms before paying clippers.

I can scaffold the Next.js pages with this structure and placeholder legal copy
(marked `DRAFT — counsel review required`) so the footer, signup links and
versioned acceptance are live while the lawyers review the text.
