# RelatiV Outreach

Supervised, founder-led outreach for RelatiV. The agent finds creator fit,
writes **one specific email**, and stops: nothing is sent without a human
approving the draft in the admin Control Room.

Runtime code lives in `backend/outreach/` (imported by
`backend/routers/outreach_router.py`) and the UI in
`frontend-next/src/app/admin/OutreachPanel.tsx`. This folder holds the
product spec, prompt, data templates, and operating rules.

## Flow

```
Campaign (audience + offer + tone)
        ↓
Lead import (CSV paste, rules-scored on arrival)
        ↓
DeepSeek research + draft (key fallback pool)
        ↓
Human approval in /admin → Outreach → Drafts
        ↓
Export approved CSV → send from the dedicated mailbox
        ↓
Mark replies / bounces / opt-outs as lead status
```

## API keys — fallback, never stored

- Paste 2–3 DeepSeek (or any OpenAI-compatible) keys in
  **/admin → Growth → Outreach → DeepSeek fallback pool**.
- Keys are tried **in order**. Auth/billing failure → that key cools down 1 h,
  rate limit → 60 s, network/5xx → 5 min, and the next key takes over.
- Keys are held **in backend memory for 12 h only**. They are never written to
  the database, files, `.env`, or logs, and never appear in audit events.
  A backend restart clears them. Paste them again when needed.
- Base URL is configurable (`https://api.deepseek.com/v1` default, model
  `deepseek-flash` = V4.1 Flash), so a JarvisLabs or OpenRouter endpoint can
  replace DeepSeek by changing two fields in the console. OpenRouter URLs default
  to `deepseek/deepseek-v4.1-flash-1017`. Retired V3 IDs (`deepseek-chat`,
  `deepseek-reasoner`, `deepseek-r1`) are rejected and replaced with the current
  default.

## Prompt

See [prompt.md](prompt.md). Hard rules: only supplied facts, one recent video
reference maximum, no invented praise/customers/results, JSON-only output that
is validated and merged with deterministic rule scoring.

## Files

| File | Purpose |
|---|---|
| `prompt.md` | The exact system prompt shipped in `backend/outreach/agent.py` |
| `sample-leads.csv` | Lead template for the import box |
| `campaign-checklist.md` | How to run the first campaign without burning the domain |

## Admin console placement

Control Room sidebar, **GROWTH** section (second part of the navbar):

- **Outreach** — key vault, campaigns, lead import, draft review, CSV export.
- **User feedback** — personalized feedback requests + responses.
