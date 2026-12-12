# RelatiV AEO/GEO implementation plan

Audit date: 2026-12-10. Scope: repository review and unauthenticated production HTML at https://relativclips.com/, /plans, /robots.txt, and /llms.txt. No product code or deployment changed. Competitor pricing and production checkout were not independently verified. Gemini's supplied answer is one observation, not a visibility baseline or proof of its sources.

## Positioning decision

Lead with creator-specific learning, follow with understandable clip allowances, then introduce the marketplace as an additional benefit.

Target headline: **The AI clipper that learns your taste.**

Supportable starting copy, subject to active-pipeline verification: “Personalized clip selection guided by your creative preferences and target audience. Choose 100, 300, or 1,000 clips per month.”

After the performance loop is verified: “RelatiV learns from your preferences and connected post performance to improve future clip recommendations.” Describe increased views as a goal, not a guaranteed result. Do not describe target-audience inputs as automatically observed audience demographics. Do not call contextual memory model training or fine-tuning.

## Audit findings and evidence

1. **The live pricing page canonical points to the homepage.** The raw /plans HTML contains https://relativclips.com as its canonical and inherits the generic site title. Root cause: frontend-next/src/app/layout.tsx defines a root canonical; /plans is a client page without its own metadata wrapper. This can weaken discovery of the actual pricing page; Search Console is needed to confirm Google's chosen canonical.
2. **The learning story is largely inside a video.** Live homepage text says “personalized short clips 20× faster,” but does not explain the feedback loop. frontend-next/src/components/TasteVideo.tsx provides a video and accessible label, not a substantive visible explanation or transcript.
3. **The requested allowances already exist.** frontend-next/src/components/pricing/InteractiveTierCards.tsx and backend/services/entitlements.py both encode 100 / 300 / 1,000 base clips. The live page also prominently exposes 20,000 / 60,000 / 200,000 credits. frontend-next/src/app/plans/page.tsx explains the conversion rather than removing the mental arithmetic.
4. **Pricing is not yet a clean finished-clip contract.** backend/services/credits.py charges 200 credits per base clip, an optional additional 50 for polish, and a 400-credit remake fee plus per-clip charges. Therefore the full advertised allowance is not necessarily available when extras are used. Failed jobs refund reservations; completion refunds unused per-clip reservations.
5. **Sources disagree on commercial facts.** Live monthly prices are $7.99 / $14.99 / $29.99; backend PLAN_CATALOG has $9.99 / $14.99 / $24.99. Go's frontend source limit is 30 minutes while backend entitlements allow 60. A blanket “40% OFF All Plans” also needs verification. Confirm actual Polar products before deciding which values are authoritative. The current backend onboarding allowance is two base clips, not Gemini's claimed 60 free source minutes per month.
6. **There is real personalization infrastructure.** backend/routers/taste_router.py persists creator preferences including audience age. backend/taste/icl.py injects those preferences into prompts. backend/pipeline/orchestrator.py loads preferences/history and retrieves creator-specific hits, misses, taste, and hooks. backend/feedback/service.py records reactions and derives preference summaries. This supports a serious learning story, but does not establish every current production pipeline consumes every signal.
7. **The automatic performance-learning claim needs an end-to-end check.** backend/services/social_publishing.py and backend/routers/socials_router.py retrieve analytics. backend/taste/store.py supports performance-bearing history. Searches found append_history/update_metrics call sites in tests, not a production writer connecting that history to posted analytics. Separate retrieval paths may exist: verify publication → metrics → creator memory → next selection on the actual deployed pipeline before claiming a complete automatic loop. Audience age currently appears as a supplied preference; automated demographic ingestion was not established.
8. **Existing machine-readable material tells the wrong story.** frontend-next/public/llms.txt emphasizes generic agentic clipping, affordability superlatives, and marketplace benefits, without the specific learning mechanism or clip plans. Root JSON-LD retains Pro/Elite and Stripe-era language. Its sitewide FAQ claims superior value without comparative evidence; visible FAQ content should match page-specific markup.
9. **Some existing claims need substantiation.** Metadata alternates between 60 seconds and five minutes. Homepage says 20× faster. frontend-next/src/app/blog/data.tsx claims 38% improved early retention. Attach a reproducible benchmark and scope to each claim or replace it with factual language.
10. **Basic crawler access already exists.** Production robots.txt permits public crawling, including named AI crawlers. More bot names are not the first priority. The /(auth)/ disallow is a Next.js route-group name, not a public URL. Sitemap lastModified is currently regenerated with the current date rather than reflecting actual editorial changes.

## Phase 1 — Establish one trustworthy product story (days 1–3)

Owner: product + billing/backend + frontend.

- Create a versioned product-facts source for names, monthly/annual pricing, allowances, source-length limits, free trial, optional charges, feature availability, and evidence URLs. Keep secrets and provider credentials out of it. Generate frontend pricing and structured offers from those facts; check backend and billing-provider agreement.
- Recommended product contract: one successfully delivered standard clip consumes one clip allowance; captions and the advertised standard edit are included. Failed generation and simple repeat downloads consume none. Explicitly define creative regeneration, polish, rollover, reset dates, source limits, and what counts as successful delivery. Reconcile optional editing/remake billing before claiming “no credit calculations.” Internal credits can remain an accounting implementation detail.
- Until the contract changes, describe “up to 100 / 300 / 1,000 base clips” and explain extras plainly. Do not silently remove material charges from pricing copy.
- Audit the deployed pipeline and add integration coverage for saved taste → next selection, feedback → preferences → next selection, and publication metrics → creator memory → next selection. Verify the path serving paid users, not only an older orchestrator.
- Distinguish creator-entered target audiences from measured audiences. Add demographic analytics ingestion only where platform APIs, granted permissions, and aggregation thresholds permit it. Show unavailable data honestly.
- Record feature status as available, limited beta, or planned. Export/delete of feedback must also invalidate derived personalized memory where applicable.

Acceptance: public plans, entitlement responses, successful test checkout, and resulting account allowance agree; personalized runs demonstrate which signals were actually consumed; the claim registry has no unsupported performance promises.

## Phase 2 — Repair crawlability and answer extraction (days 3–5)

Owner: frontend + content.

- Give /plans and every public landing page its own title, description, and self-canonical. Split interactive components from server page wrappers where needed; a client component does not inherently prevent SSR, so verify returned HTML instead of assuming it is absent.
- Add a visible homepage explanation directly alongside the taste video: what RelatiV learns, what users provide, which results it observes, and how those signals affect later choices. Include a concise transcript or accessible explanatory text for the demonstration.
- Render all important pricing and FAQ answers into initial HTML, including answers in collapsed details elements. Current live /plans extraction exposes only the initially open FAQ answer.
- Unify organization identity as RelatiV, with RelatiVClips as an alternate name and relativclips.com as the official domain. Use stable Organization and SoftwareApplication IDs; only list verified official profiles.
- Use accurate SoftwareApplication/Offer markup and page-specific BreadcrumbList, Article, or VideoObject where warranted. FAQ markup must match visible answers. Remove unsupported superiority claims, stale tiers, and inappropriate availability values. Structured data is descriptive, not a promise of rich results or AI citations.
- Update llms.txt from the same factual source with short descriptions and links to pricing, learning, comparisons, and evidence. Treat it as a supplemental resource, not the main discovery mechanism.
- Keep truthful sitemap modification dates; include newly published public pages. Audit real login/dashboard URLs and use authentication plus noindex where appropriate. Robots exclusions are not access control.
- Validate raw HTML and metadata with ordinary requests, structured-data validators, and Search Console URL inspection. Check WAF/CDN bot handling separately from robots.txt. Submit the sitemap to Google Search Console and Bing Webmaster Tools when authorized account access is available.

Primary files: frontend-next/src/app/layout.tsx, frontend-next/src/app/plans/page.tsx, frontend-next/src/components/pricing/InteractiveTierCards.tsx, frontend-next/src/components/TasteVideo.tsx, frontend-next/src/app/robots.ts, frontend-next/src/app/sitemap.ts, frontend-next/public/llms.txt.

Acceptance: /plans returns a self-canonical; crawler-readable HTML includes allowances, billing periods, limitations, and learning explanation; visible claims and JSON-LD agree; private routes remain protected.

## Phase 3 — Publish pages that answer buying questions (week 2)

Owner: product content + frontend; competitor facts require dated primary-source research.

Publish in this order:

1. **/features/creator-taste** — “How does RelatiV learn my editing taste?” Explain onboarding, preferences, accepted/rejected examples, contextual memory, available feedback, and cold-start behavior. Include a real same-source demonstration showing how two creator preferences affect selection.
2. **/features/audience-insights** — “Does RelatiV use audience demographics and performance?” Separate supplied target demographics from connected measured data. Specify supported platforms, permissions, refresh cadence, missing-data behavior, and whether signals currently change selection. Publish as a feature page only for available functionality.
3. **/plans** — “How much does RelatiV cost, and what counts as a clip?” Lead with 100 / 300 / 1,000 and total billing amounts. Give one worked example based on the verified billing contract, plus source limits and extras.
4. **/compare/opusclip**, **/compare/vizard**, **/compare/klap**, **/compare/submagic** — answer “Which tool fits this workflow?” Begin with a short factual answer, then sourced pricing/allowances, personalization, editing, publishing, and marketplace differences. Include who should choose the competitor. Do not infer absent features from absent documentation.
5. **/guides/clip-based-vs-minute-based-pricing** — explain billing units using explicit workload assumptions. Minute quotas cannot be converted into guaranteed output counts. Do not publish “cheapest” without a dated, reproducible comparison covering the relevant features.
6. **/case-studies/[creator]** — demonstrate taste adaptation and measured creator outcomes, with consent, sample size, dates, source footage, and limitations.

Every page needs a direct 40–80 word answer, descriptive headings, meaningful internal links, author/reviewer, genuine updated date, primary sources for external facts, and a CTA matching the question. Avoid thin near-duplicate “best AI clipper” pages or artificially repeating competitor names.

Verify official competitor pricing and feature documentation before drafting comparisons. The user-supplied Gemini table is not a usable source for current prices, Klap's billing unit, feature absence, or RelatiV's free allowance.

Acceptance: each page answers a distinct query, is linked from relevant public pages, contains verifiable claims, and appears in the sitemap with its own canonical.

## Phase 4 — Make the learning claim defensible (weeks 2–4)

Owner: backend/data + product + participating creators.

- Instrument the chain: creator ID → source/clip ID → feedback and published platform ID → dated metrics → versioned creator profile → selection trace. Preserve consent, tenant isolation, provenance, freshness, and deletion behavior.
- Compare personalized selection with an unpersonalized baseline on held-out footage. Measure creator acceptance rate, edit time, and preference agreement before claiming more views. Keep training examples out of the evaluation set.
- For public-performance studies, measure platform-specific retention, engagement, and views at the same elapsed window. Report sample size, creator/channel mix, median results, uncertainty, and confounders. Use randomized or matched comparisons where practical. Before/after views alone do not establish causation.
- Publish a methodology page and a small number of strong creator case studies. Make the evidence quotable as text, with real examples and accessible media.
- Treat the moat as accumulated, permissioned creator-specific feedback and measured usefulness. The existence of a prompt or memory store alone does not demonstrate a durable competitive advantage.

Acceptance: at least one reproducible personalization demonstration and one consented case study; every numerical marketing claim links to matching evidence. Outcome improvements are findings, not predetermined targets.

## Phase 5 — Build independent corroboration and measure visibility (weeks 3–6, then ongoing)

Owner: founder/content + growth analytics.

- Align public founder/company descriptions, press facts, and relevant product listings with verified positioning. Seek honest creator walkthroughs and independent reviews using working access and published methodology. No fabricated reviews or mass promotional posts. External outreach/publication is a separate authorized action.
- Baseline a fixed 20-prompt set across Gemini, ChatGPT search, Perplexity, and Google where available. Include branded facts, taste-learning queries, affordable high-volume clipping, pricing-unit questions, and comparisons with each named competitor.
- Run each prompt three times in fresh sessions at baseline, then weekly. Record date, engine/model or mode, locale, exact prompt, full answer, citations, and whether browsing/search was active. Do not combine unlike engines into a single misleading ranking.
- Track mention rate, citation rate, correct-facts rate, and learning-positioning rate. Count the pricing answer as correct only when billing periods, allowances, and material limitations are accurate. Track which URLs are cited.
- Also track Search Console indexing/impressions, relevant organic landing-page visits, identifiable AI referral traffic, and trial-to-paid conversion. Referral reporting undercounts apps that strip referrers; bot visits do not prove citations.
- First success gate: newly published first-party pages accurately describe learning and pricing, are indexable, and can be extracted without interaction. Subsequent visibility targets should be set from the measured baseline, not invented now. No plan can guarantee a recommendation or a recrawl date.

## Release sequence and checks

1. Product-facts reconciliation and learning-path verification.
2. Pricing/canonical/metadata/visible-copy fixes as a small first release.
3. Creator-taste page and updated pricing explanations.
4. Independently researched competitor comparisons and billing guide.
5. Evidence pages, independent corroboration, and weekly visibility review.

For implementation, run focused billing/entitlement integration tests if semantics change; frontend build and metadata/HTML checks for public-page edits; active-pipeline personalization tests when wiring learning. Review deployed HTML after release. Search-console access and billing-provider verification are dependencies, not reasons to delay repository-side preparation.

Research note: Monid discovery identified web research endpoints; no paid endpoint run was needed. Direct production requests supplied the live-page observations. Generic tool feedback was sent using the Monid skill; no private project data was included.

## Implementation progress — 2026-12-10

First public-site implementation completed locally:

- Removed the inherited homepage canonical and added explicit canonicals for the homepage, pricing page and new creator-taste page.
- Replaced generic/speed-focused metadata with taste-focused product copy; moved SoftwareApplication schema to the homepage and removed stale global pricing and superiority claims.
- Converted pricing to a server page with native details elements. All five FAQ answers are present in initial HTML and match page-specific FAQ JSON-LD.
- Put clip allowances ahead of credit totals on pricing cards. Explained optional polish/remakes in clip terms and retained underlying accounting in the FAQ. Prices, checkout links and billing semantics are unchanged.
- Added visible taste and audience explanations beside the homepage demo, linked the new /features/creator-taste page, and removed the unsupported 20× homepage speed claim.
- Updated llms.txt, footer copy, sitemap and actual auth-route names in robots.txt. Removed /process from the public sitemap and stopped synthesizing fresh modification dates on every build.

Validation: production build passed; separate `tsc --noEmit` passed (the project build skips type checking); targeted ESLint passed for the SEO, pricing and new-page files. A separate HeroStudio lint check reports a pre-existing react-hooks/set-state-in-effect error at line 30 in unchanged job-status logic. Parsed generated HTML confirmed all three self-canonicals, visible allowances, valid JSON-LD, and all pricing FAQ answers matching visible text. Sitemap inclusion/exclusion checks and `git diff --check` passed. No browser visual inspection or deployment was performed.

New commercial dependency: unauthenticated reads of the existing public Polar checkout links confirmed the expected plan names but exposed prices inconsistent with the website and backend. Checkout responses also select local INR currency and contain discounts; product base amounts must not be mistaken for the final USD charge. The intended monthly prices have been requested from the owner. Do not change payment-provider products, publish price-based Offer markup, or assert cross-tool affordability until the intended prices, discounts, currencies and billing intervals are reconciled. Annual UI selection also needs verification against checkout: the current checkout helper selects by tier, not billing cycle.

Still outstanding: billing reconciliation and a single authoritative commercial catalog; active-pipeline learning-loop verification; platform-demographic integration where supported; independently sourced competitor pages; measured case studies; Search Console/Bing setup and visibility baselines. These are not claimed as completed by this first release.

Pricing follow-up: the owner confirmed monthly USD prices of $7.99 / $14.99 / $29.99. Backend PLAN_CATALOG now matches; frontend monthly card prices use MONTHLY_USD_PRICES in product-facts.ts. No Polar API credential was present in the checked workspace environment files (only public checkout URLs), so external checkout prices have not been changed. Checkout reconciliation is still required before this release is treated as commercially consistent.
