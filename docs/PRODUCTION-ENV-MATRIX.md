# Production environment matrix — Azure VM

Audit: 2026-12-12. **187 distinct Python keys** across `backend/`, `composer/` and `deploy/` (all Python reads found in `backend/`), plus 5 Compose-only inputs. Python paths below are relative to `backend/`; `deploy/` paths are repository-relative. Comma-separated lines share a file. Includes dynamic keys, subscript reads, `setdefault` and test reads; excludes writes, mocked environments and comments. **Yes** means an active assignment exists in the root file, even if empty or a placeholder. No dotenv values are shown or validated. **⚠** marks a consequential default or lost capability.

## How Azure gets its settings

- Export Compose interpolation inputs on the VM before running Compose. The service `env_file` is not an interpolation source. `BACKEND_ENV_FILE` defaults to `../../.env.server` relative to `deploy/azure/`. Keep it outside Git, mode `0600`. Do not print rendered configuration.
- `deploy/azure/docker-compose.yml:19–30` overrides the service file: production mode, ops off, one concurrent job, queue depth 10, RunPod, public backend URL and `PUBLIC_URL` alias, output and Chroma paths, bgutil and thread count. Do not rely on overriding those in the service file. Outside Compose, `utils/config.py:12–14` loads `.env` before `.env.server`; `auth_utils.py:40` and `database/session.py:7` also load dotenv. Inject before import; do not ship a development `.env`.
- **⚠ Mode split:** `utils/ops_guard.py:72–79` takes the first nonempty `APP_ENV`, `ENVIRONMENT`, `ENV`, else development. Polar (`routers/billing_router.py:147–152`) takes `ENVIRONMENT` first, even if blank, then `APP_ENV`, never `ENV`. Use `production` consistently. Missing webhook secrets return 503 in production; outside production Polar and configured Stripe can accept unsigned events (`routers/billing_router.py:557–575`).
- **⚠ Startup vs readiness:** `main.py:105–128` checks JWT and fails on database initialization/reconciliation errors in production. Development can continue memory-only; that does not provide durable auth, billing or jobs. A valid boot does not prove storage, inference, transcription or payments work. Omit unused numeric settings rather than supplying empty strings: many are parsed at import.


## REQUIRED AT STARTUP

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `BACKEND_IMAGE` | Reviewed versioned Linux backend image; Compose rejects unset/empty. | `deploy/azure/docker-compose.yml:14` | No | No |
| `BGUTIL_IMAGE` | Reviewed bgutil image tag or digest; Compose rejects unset/empty. | `deploy/azure/docker-compose.yml:61` | No | No |
| `PUBLIC_BACKEND_URL` | External HTTPS API origin for signed downloads; mandatory Compose substitution. ⚠ Python alone returns an empty base if missing/invalid. | `deploy/azure/docker-compose.yml:25,26`<br>`services/download_tokens.py:82` | Yes | No |
| `JWT_SECRET` | Stable random signing secret for sessions and media. Secure mode rejects absent, short (<32 characters) or example secrets (`auth_utils.py:51–73`). | `auth_utils.py:44` | Yes | Yes |
| `DATABASE_URL` | Reachable PostgreSQL DSN with schema permissions. ⚠ Defaults to local development Postgres, not a VM database service; failed production initialization aborts. | `database/session.py:26` | Yes | Yes |

## REQUIRED FOR CORE FLOW

### Production identity and browser access

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `APP_ENV` | Set production (Azure pins it). ⚠ Missing all mode keys bypasses production guards. | `routers/billing_router.py:148`<br>`utils/ops_guard.py:74` | Yes | No |
| `ENVIRONMENT` | Set production to align Polar with the app, or omit when APP_ENV is production. ⚠ Never set blank or conflicting. | `routers/billing_router.py:148`<br>`utils/ops_guard.py:75` | No | No |
| `COOKIE_SECURE` | Secure cookies default on. ⚠ False permits ephemeral signing when JWT is missing, even under production checks. | `auth_utils.py:48` | Yes | No |
| `IP_SALT` | Private salt for IP hashes. ⚠ Otherwise a known constant. | `auth_utils.py:233` | No | No |
| `ADMIN_EMAILS` | Comma-separated approved company admins. ⚠ Omission enables built-in accounts; empty disables this list. | `utils/admin_access.py:10` | Yes | No |
| `ADMIN_EMAIL_OVERRIDES` | Explicit external admin exceptions. ⚠ Omission enables a built-in external address; set empty for none. | `utils/admin_access.py:19` | Yes | No |
| `SUPABASE_URL` | Project origin for Supabase Auth, optional storage and publishing host checks. | `services/clip_storage.py:64`<br>`services/social_publishing.py:732`<br>`services/supabase_auth.py:15` | Yes | Yes |
| `SUPABASE_PUBLISHABLE_KEY` | Auth verification key paired with project URL. ⚠ An incomplete pair switches to local auth routes (`main.py:307`) and disables Supabase verification. | `services/supabase_auth.py:17` | Yes | Yes |
| `SUPABASE_ANON_KEY` | Legacy alternative to publishable key, not an additional requirement. | `services/supabase_auth.py:18` | No | No |
| `CORS_ORIGINS` | Comma-separated exact trusted HTTPS browser origins. ⚠ Defaults include localhost and several domains. | `main.py:279` | Yes | No |
| `CORS_ORIGIN_REGEX` | Additional credentialed origin pattern. ⚠ Omitted/blank allows loopback on arbitrary ports even with an explicit list. Use `^$` for list-only. | `main.py:293` | No | No |
| `FRONTEND_URL` | HTTPS frontend origin for verification, billing redirects, social callbacks and outreach. ⚠ Otherwise links may target the built-in site. | `outreach/feedback.py:15`<br>`routers/auth_router.py:406`<br>`routers/billing_router.py:62`<br>`routers/email_auth_router.py:38`<br>`routers/socials_router.py:222` | Yes | No |

### Durable clip storage — choose one complete provider

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `R2_ACCOUNT_ID` | Derives R2 endpoint if no explicit endpoint. ⚠ Incomplete R2 falls through to Supabase, then local-only renders (`services/clip_storage.py:82–88`). | `services/clip_storage.py:45` | Yes | No |
| `R2_ENDPOINT` | Alternative S3 API endpoint; also adds a publishing source host. | `services/clip_storage.py:44`<br>`services/social_publishing.py:732` | Yes | No |
| `R2_BUCKET` | Private destination bucket for rendered clips. | `services/clip_storage.py:48` | Yes | No |
| `R2_ACCESS_KEY_ID` | Bucket-scoped R2 credential identifier. | `services/clip_storage.py:49` | Yes | No |
| `R2_SECRET_ACCESS_KEY` | Matching R2 signing secret. | `services/clip_storage.py:50` | Yes | No |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only fallback storage credential paired with project URL; unnecessary for R2 or Supabase Auth alone. | `services/clip_storage.py:65` | Yes | No |
| `SUPABASE_STORAGE_BUCKET` | Supabase alternative bucket; defaults to `clips`. | `services/clip_storage.py:66` | Yes | No |
| `SUPABASE_STORAGE_PUBLIC` | ⚠ Defaults to public URL generation. For Supabase storage set false and enforce bucket privacy separately. | `services/clip_storage.py:69` | Yes | No |

### Inference and transcription

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `ANTHROPIC_API_KEY` | Direct Claude selection and default creative director. ⚠ With no usable chain, selection can degrade to heuristics (`llm/chain.py:372–419`). | `captioning/hinglish.py:356`<br>`pipeline/creative_director.py:180`<br>`taste/providers/__init__.py:30`<br>`tests/test_claude_live.py:12`<br>`utils/config.py:37` | Yes | No |
| `OPENROUTER_API_KEY` | Alternative Haiku/DeepSeek selection transport; does not configure the default Claude director. | `captioning/hinglish.py:356`<br>`pipeline/creative_director.py:180`<br>`taste/providers/__init__.py:30`<br>`utils/config.py:43` | Yes | No |
| `JARVISLABS_API_KEY` | Alternative DeepSeek transport; select JarvisLabs explicitly for the director (`pipeline/production_director.py:54–66`). | `llm/chain.py:264,269,274`<br>`pipeline/creative_director.py:180,246`<br>`utils/config.py:57` | Yes | No |
| `TRANSCRIPTION_PROVIDER` | Azure forces `runpod`. ⚠ Outside Compose auto mode can run Whisper locally; forced mode fails at use without credentials (`services/transcription.py:335–359`). | `services/transcription.py:354`<br>`utils/config.py:95` | No | No |
| `RUNPOD_API_KEY` | Serverless Whisper authorization. | `services/transcription.py:340`<br>`utils/config.py:80` | Yes | No |
| `RUNPOD_WHISPER_ENDPOINT_ID` | Bare Whisper endpoint ID. ⚠ Service reads it directly; URL-only configuration is insufficient. | `services/transcription.py:326`<br>`utils/config.py:82` | No | No |

### Polar billing

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `POLAR_WEBHOOK_SECRET` | Endpoint signing secret; missing in production rejects events, not process startup. | `routers/billing_router.py:63` | Yes | No |
| `POLAR_GO_PRODUCT_ID` | Creator Go mapping. ⚠ Without matching product ID or valid plan metadata, entitlement resolution can fail (`routers/billing_router.py:196–204,340`). | `routers/billing_router.py:68` | Yes | No |
| `POLAR_PRO_PRODUCT_ID` | Creator Pro mapping when metadata does not resolve. | `routers/billing_router.py:69` | Yes | No |
| `POLAR_MAX_PRODUCT_ID` | Creator Max mapping when metadata does not resolve. | `routers/billing_router.py:70` | Yes | No |

## OPTIONAL

### VM, operations and persistence

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `BACKEND_ENV_FILE` | Compose service env file path; use an absolute path if stored elsewhere. | `deploy/azure/docker-compose.yml:18` | No | No |
| `BACKEND_CPU_LIMIT` | Backend container CPU quota. | `deploy/azure/docker-compose.yml:41` | No | No |
| `BACKEND_MEMORY_LIMIT` | Backend container memory limit. | `deploy/azure/docker-compose.yml:40` | No | No |
| `ENV` | Last production-mode alias; ignored by Polar. | `utils/ops_guard.py:76` | No | No |
| `ENABLE_OPS_ROUTES` | Operator endpoints; disabled by default and pinned off on Azure. ⚠ Enabled outside production requires no token. | `utils/ops_guard.py:69` | Yes | No |
| `OPS_TOKEN` | Required only for enabled production ops routes; absent denies access. | `utils/ops_guard.py:89` | Yes | No |
| `JWT_TTL_DAYS` | Session token lifetime in days. | `auth_utils.py:46` | Yes | No |
| `LOG_SALT_PEPPER` | ⚠ Without a stable log hashing secret, hashes vary across processes/restarts. | `services/anonymized_logger.py:36` | No | No |
| `CHROMA_PERSIST_DIR` | Vector store location; Azure pins a mounted directory. | `database/rag_store.py:50` | No | No |
| `PIPELINE_MAX_CONCURRENT` | Concurrent jobs per process; Azure pins one. | `utils/task_queue.py:398`<br>`utils/task_store.py:649` | No | No |
| `PIPELINE_MAX_QUEUE_DEPTH` | Pending job limit; Azure pins ten. | `utils/task_queue.py:76` | No | No |
| `PIPELINE_ORPHAN_TIMEOUT` | Running-job orphan threshold in seconds. | `utils/task_queue.py:54` | No | No |
| `PIPELINE_VERSION` | Processing pipeline generation. | `utils/config.py:302` | No | No |
| `R2_PUBLIC_URL` | Public media base and approved publishing host. Leave unset for private presigned GETs; do not enable public bucket access. | `services/clip_storage.py:58`<br>`services/social_publishing.py:732` | Yes | No |
| `R2_REGION` | Storage request signing region. | `services/clip_storage.py:59` | No | No |
| `R2_MAX_BYTES` | Storage size guard. ⚠ Default cap can skip uploads when reached. | `services/clip_storage.py:270` | Yes | No |

### Email, integrations and alternative payments

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `PUBLIC_APP_URL` | Preferred outreach feedback origin; falls through to NEXT_PUBLIC_APP_URL then FRONTEND_URL. | `outreach/feedback.py:13` | No | No |
| `NEXT_PUBLIC_APP_URL` | Secondary outreach origin. | `outreach/feedback.py:14` | No | No |
| `PUBLIC_API_URL` | Social OAuth callback origin. ⚠ Defaults to request base, potentially wrong behind a proxy. | `routers/socials_router.py:196,236` | Yes | No |
| `FEEDBACK_NOTIFY_EMAIL` | Recipient for feedback notices; falls back to first sorted admin, then a built-in address. | `routers/outreach_router.py:867` | Yes | No |
| `EMAIL_FROM` | Preferred outbound email sender. | `services/email_service.py:35,176` | No | No |
| `RESEND_FROM` | Resend sender alias. | `services/email_service.py:35` | No | No |
| `SMTP_FROM` | SMTP sender fallback. | `services/email_service.py:35,176` | No | No |
| `RESEND_API_KEY` | Primary email delivery credential. ⚠ With no Resend, Postmark or SMTP, mail content goes to logs instead of recipients (`services/email_service.py:82–94`). | `services/email_service.py:44,68` | Yes | No |
| `POSTMARK_TOKEN` | Postmark delivery fallback. | `services/email_service.py:49,75` | No | No |
| `SMTP_HOST` | SMTP relay hostname; enables SMTP delivery. | `services/email_service.py:54,82,165,212` | No | No |
| `SMTP_PORT` | Relay port. | `services/email_service.py:172,213` | No | No |
| `SMTP_USER` | Relay login name. | `services/email_service.py:173,214` | No | No |
| `SMTP_PASSWORD` | Relay password. | `services/email_service.py:174,215` | No | No |
| `GOOGLE_CLIENT_ID` | Google OAuth application ID for publishing. | `services/social_publishing.py:47` | Yes | No |
| `GOOGLE_CLIENT_SECRET` | Google OAuth application secret. | `services/social_publishing.py:48` | Yes | No |
| `META_APP_ID` | Meta OAuth application ID for Instagram. | `services/social_publishing.py:54` | No | No |
| `META_APP_SECRET` | Meta OAuth application secret. | `services/social_publishing.py:55` | No | No |
| `INSTAGRAM_APP_ID` | Legacy Meta ID fallback. | `services/social_publishing.py:54` | No | No |
| `INSTAGRAM_APP_SECRET` | Legacy Meta secret fallback. | `services/social_publishing.py:55` | No | No |
| `TWITCH_CLIENT_ID` | Twitch signals client identifier. | `signals/twitch_clips.py:14` | No | No |
| `TWITCH_CLIENT_SECRET` | Twitch client credential for token acquisition. | `signals/twitch_clips.py:15` | No | No |
| `TWITCH_AUTH_TOKEN` | Supplied Twitch access token. | `signals/twitch_clips.py:16` | No | No |
| `STRIPE_SECRET_KEY` | Enables alternative Stripe billing with installed SDK. | `routers/billing_router.py:59` | No | No |
| `STRIPE_PUBLISHABLE_KEY` | Stripe client-side key exposed by billing configuration. | `routers/billing_router.py:61` | No | No |
| `STRIPE_WEBHOOK_SECRET` | Signature verification for Stripe; required for production Stripe events. | `routers/billing_router.py:60` | No | No |
| `STRIPE_PRICE_ID_CLIPPER_PRO` | Stripe Clipper Pro checkout price. | `routers/billing_router.py:414,439` | No | No |
| `STRIPE_PRICE_ID_CLIPPER_ELITE` | Stripe Clipper Elite checkout price. | `routers/billing_router.py:414,439` | No | No |
| `RAZORPAY_KEY_ID` | Alternative Razorpay merchant key ID. | `routers/razorpay_router.py:31` | No | Yes |
| `RAZORPAY_KEY_SECRET` | Razorpay API and payment verification secret; indexed at verification, not boot. | `routers/razorpay_router.py:32,114` | No | Yes |

### Provider routing and budgets

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `DIRECTOR_API_KEY` | Alternate creative director credential. | `pipeline/creative_director.py:180` | No | No |
| `OPENAI_API_KEY` | Last OpenAI-compatible director credential fallback. | `pipeline/creative_director.py:180` | No | No |
| `CREATIVE_DIRECTOR_ENABLED` | Toggle creative direction on curated edits. | `pipeline/renderer.py:649` | Yes | No |
| `CREATIVE_DIRECTOR_PROVIDER` | Director gateway; defaults to Anthropic. | `pipeline/production_director.py:54` | Yes | No |
| `CREATIVE_DIRECTOR_MODEL` | Override director model. | `pipeline/production_director.py:55` | Yes | No |
| `CREATIVE_DIRECTOR_BASE_URL` | Override director endpoint; use only trusted origins. | `pipeline/production_director.py:56` | Yes | No |
| `CREATIVE_DIRECTOR_MAX_STEPS` | Director tool-step budget. | `pipeline/production_director.py:239` | Yes | No |
| `CREATOR_LEARNING_ENABLED` | ⚠ Creator-specific learning context is off by default. | `taste/context.py:91` | Yes | No |
| `JARVISLABS_BASE_URL` | JarvisLabs inference endpoint. | `llm/chain.py:270`<br>`pipeline/creative_director.py:242`<br>`utils/config.py:56` | Yes | No |
| `JARVISLABS_MODEL` | JarvisLabs model identifier. | `llm/chain.py:275`<br>`pipeline/creative_director.py:243`<br>`utils/config.py:58` | Yes | No |
| `JARVISLABS_REASONING_EFFORT` | Requested reasoning level. | `llm/chain.py:246` | Yes | No |
| `EDIT_LLM_API_KEY` | Alternate compatible inference credential when JarvisLabs key is absent. | `llm/chain.py:265,269,274`<br>`pipeline/creative_director.py:180,247` | Yes | Yes |
| `EDIT_LLM_BASE_URL` | Alternate edit inference endpoint. | `llm/chain.py:268` | Yes | Yes |
| `EDIT_LLM_MODEL` | Alternate edit model identifier. | `llm/chain.py:273` | Yes | Yes |
| `DEEPSEEK_API_KEY` | Direct DeepSeek credential and director fallback; not a standalone selection chain. | `pipeline/creative_director.py:180`<br>`utils/config.py:47` | No | No |
| `DEEPSEEK_BASE_URL` | Direct DeepSeek endpoint. | `utils/config.py:50` | No | No |
| `DEEPSEEK_MODEL` | Direct DeepSeek model. | `utils/config.py:49` | No | No |
| `GROQ_API_KEY` | Groq client and Hinglish caption availability. | `captioning/hinglish.py:356`<br>`llm/groq_client.py:26,34` | No | No |
| `GROQ_BASE_URL` | Groq-compatible API origin. | `llm/groq_client.py:16` | No | No |
| `GROQ_MODEL` | Groq model identifier. | `llm/groq_client.py:17` | No | No |
| `MINIMAX_API_KEY` | MiniMax client credential. | `llm/minimax_client.py:27,35` | No | No |
| `MINIMAX_BASE_URL` | MiniMax inference endpoint. | `llm/minimax_client.py:22` | No | No |
| `MINIMAX_MODEL` | MiniMax model identifier. | `llm/minimax_client.py:23` | No | No |
| `OPENROUTER_PROVIDER_SORT` | Provider ordering preference. | `llm/openrouter_client.py:47` | No | No |
| `OPENROUTER_MAX_INPUT_USD_PER_M` | Prompt price ceiling per million tokens. | `llm/openrouter_client.py:30` | No | No |
| `OPENROUTER_MAX_OUTPUT_USD_PER_M` | Completion price ceiling per million tokens. | `llm/openrouter_client.py:30` | No | No |
| `LLM_MAX_OUTPUT_TOKENS` | Completion token ceiling. | `llm/cost_control.py:58` | No | No |
| `LLM_DAILY_BUDGET_USD` | Daily spend budget for cost control. | `llm/cost_control.py:60` | No | No |
| `LLM_BUDGET_WARN_FRAC` | Budget fraction for warning. | `llm/cost_control.py:62` | No | No |
| `LLM_HARD_BUDGET_USD` | Router daily hard spend threshold. | `llm/model_router.py:72` | No | No |
| `LLM_SMART_THRESHOLD` | Smart routing threshold. | `llm/model_router.py:70` | No | No |
| `LLM_TIER` | Model routing strategy. | `llm/model_router.py:68` | No | No |
| `LLM_CIRCUIT_BREAKER_THRESHOLD` | Failure count to open provider circuit. | `utils/config.py:73` | No | No |
| `LLM_CIRCUIT_BREAKER_RESET_S` | Provider retry cooldown in seconds. | `utils/config.py:74` | No | No |
| `SMART_SKIP_MIN_MOMENTS` | Minimum moments for skipping inference. | `llm/cost_control.py:64` | No | No |
| `SMART_SKIP_MIN_SCORE` | Score threshold for skipping inference. | `llm/cost_control.py:65` | No | No |
| `OLLAMA_BASE_URL` | Vision service endpoint; defaults to localhost. | `utils/config.py:295` | No | No |
| `VISION_ENABLED` | Local vision analysis; off by default. | `utils/config.py:296` | No | No |
| `RELATIV_EDIT_OFFLINE` | Force offline editing; leave unset for live inference. | `pipeline/edit_llm.py:434` | No | No |

### Media acquisition and transcription overrides

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `RUNPOD_ENDPOINT_URL` | Legacy `/run` URL parsed by config only; not a substitute for the ID. | `services/transcription.py:329`<br>`utils/config.py:81` | No | No |
| `RUNPOD_WHISPER_MODEL` | Remote Whisper model choice. | `services/transcription.py:342`<br>`utils/config.py:91` | No | No |
| `WHISPER_MODEL` | Local Whisper model and cache identity. | `pipeline/edit_stages.py:703`<br>`pipeline/profile_stages.py:491`<br>`utils/config.py:97` | Yes | No |
| `WHISPER_COMPUTE_TYPE` | Local Whisper precision. | `pipeline/edit_stages.py:704`<br>`utils/config.py:98` | No | No |
| `WHISPER_LOCAL_ONLY` | Restrict model loading to cached files. | `pipeline/edit_stages.py:707`<br>`pipeline/transcription.py:60,110` | No | No |
| `WHISPER_VAD` | Voice activity detection switch. | `pipeline/edit_stages.py:705`<br>`pipeline/transcription.py:78` | No | No |
| `WHISPER_LANGUAGE` | Language hint; defaults to English. | `pipeline/edit_stages.py:706`<br>`pipeline/transcription.py:89` | No | No |
| `RESIDENTIAL_DOWNLOAD_URL` | Residential downloader origin. ⚠ Normally disabled if absent; standalone import fallback has a built-in tunnel URL. | `utils/config.py:23`<br>`utils/residential_downloader.py:27` | Yes | No |
| `RESIDENTIAL_DOWNLOAD_TOKEN` | Shared downloader credential; configure with the service. | `utils/config.py:25`<br>`utils/residential_downloader.py:32` | Yes | No |
| `RESIDENTIAL_DOWNLOAD_TIMEOUT` | Residential request timeout. | `utils/config.py:24` | No | No |
| `YT_PROXY` | Single YouTube download proxy. | `tests/test_youtube_bgutil.py:23`<br>`utils/config.py:168` | Yes | No |
| `YT_PROXY_POOL` | Rotating proxy list. | `main.py:517`<br>`utils/config.py:314` | No | No |
| `BGUTIL_POT_BASE_URL` | Proof-of-origin token service. ⚠ Defaults to loopback; Azure specifies sidecar DNS. | `utils/config.py:165` | Yes | No |
| `COOKIES_PATH` | Preferred YouTube cookie file; otherwise searches known locations. | `utils/config.py:234,235` | No | No |
| `YOUTUBE_COOKIES_FILE` | Alternative cookie file path. | `utils/config.py:234,235` | Yes | No |
| `YTDLP_PATH` | Downloader executable override. | `utils/config.py:218` | No | No |
| `YTAGENT_BGUTIL_HOME` | Token provider working directory. | `utils/ytagent_downloader.py:21,23` | Yes | No |
| `YTAGENT_ENABLED` | Enable agent downloader. | `utils/ytagent_downloader.py:24` | Yes | No |
| `YTAGENT_SINGLE_ATTEMPT` | Limit downloader attempts. | `utils/ytagent_downloader.py:25` | Yes | No |
| `YTAGENT_TIMEOUT_SECONDS` | Download timeout. | `utils/ytagent_downloader.py:26` | Yes | No |
| `YTAGENT_CAPTION_TIMEOUT` | Caption fetch timeout. | `utils/ytagent_downloader.py:27` | No | No |
| `YTAGENT_MAX_HEIGHT` | Maximum source height. | `utils/ytagent_downloader.py:28` | Yes | No |
| `YTAGENT_MIN_HEIGHT` | Minimum source height. | `utils/ytagent_downloader.py:29` | Yes | No |
| `YTAGENT_FORMAT` | Custom media selection expression. | `utils/ytagent_downloader.py:37` | Yes | No |
| `TEMP` | Temporary directory in Windows helper scripts only. | `pipeline/ytdlp-server-windows.py:12`<br>`ytdlp-server-windows.py:33` | No | No |

### Editing and rendering

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `FFMPEG_PATH` | FFmpeg executable override; otherwise use discovery. | `pipeline/edit_render.py:87`<br>`pipeline/edit_stages.py:159`<br>`pipeline/profile_stages.py:60`<br>`pipeline/stitching.py:22`<br>`utils/config.py:172` | No | No |
| `FFPROBE_PATH` | Media probe executable override. | `pipeline/profile_stages.py:76`<br>`utils/config.py:173` | No | No |
| `EDIT_SOURCE_ROOTS` | Additional allowed source directories; keep narrow. | `routers/edit_router.py:108` | No | No |
| `EDIT_CACHE_DIR` | Transcript cache path preserved by `setdefault`. | `pipeline/profile_stages.py:457` | No | No |
| `EDIT_RENDER_CACHE_DIR` | Render artifact cache location. | `pipeline/edit_render.py:50` | Yes | No |
| `EDIT_RENDER_CACHE` | Toggle render caching. | `pipeline/edit_render.py:325` | Yes | No |
| `EDIT_STRICT_RENDER` | ⚠ Off by default; enable to reject degraded renders. | `pipeline/edit_render.py:294`<br>`pipeline/renderer.py:1047` | No | No |
| `EDIT_ALLOW_RENDER_FALLBACK` | ⚠ Alternate rendering allowed by default unless strict. | `pipeline/edit_render.py:296` | No | No |
| `EDIT_FINAL_RENDER_WORKERS` | Final render parallelism. | `pipeline/edit_render.py:339` | Yes | No |
| `EDIT_MATTE_GPU_CONCURRENCY` | GPU matte worker slots. | `pipeline/text_behind.py:48` | No | No |
| `EDIT_MATTE_ONNX_PATH` | Segmentation model path. | `pipeline/text_behind.py:54` | No | No |
| `RELATIV_CURATED_AUTO_EDIT` | Automatic editing for curated clips. | `pipeline/renderer.py:622` | No | No |
| `HYPERFRAMES_ENABLED` | Enable HyperFrames rendering. | `pipeline/renderer.py:1040` | Yes | No |
| `HYPERFRAMES_STRICT` | ⚠ Non-strict by default; renderer may fall back. | `pipeline/renderer.py:1048` | No | No |
| `HYPERFRAMES_CLIP_RATIO` | Fraction of clips selected for HyperFrames. | `routers/youtube_router.py:2031` | No | No |
| `RENDER_BATCH_TIMEOUT_SECONDS` | Batch rendering timeout. | `routers/youtube_router.py:1657` | No | No |
| `RENDER_VERSION` | Cache invalidation version for renders. | `utils/config.py:109` | No | No |
| `PARALLEL_SURGICAL_WORKERS` | Parallel surgical processing worker count. | `utils/config.py:229` | No | No |
| `CTA_OUTRO_ENABLED` | Enable call-to-action outro. | `utils/config.py:110` | No | No |
| `CTA_OUTRO_SECONDS` | Outro duration. | `utils/config.py:111` | No | No |
| `ENABLE_CLOSING_CTA` | Closing call-to-action switch. | `utils/config.py:359` | No | No |
| `CLOSING_CTA_TEXT` | Closing message text. | `utils/config.py:360` | No | No |
| `CLOSING_PADDING_S` | Closing padding seconds. | `utils/config.py:361` | No | No |

### Clip selection and timing

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `CLIP_DURATION_HARD_MIN` | Minimum clip seconds. | `utils/config.py:102` | Yes | No |
| `CLIP_DURATION_HARD_MAX` | Maximum clip seconds. | `utils/config.py:103` | No | No |
| `STEEP_MIN_RELATIVE_DROP` | Relative drop threshold. | `utils/config.py:140` | No | No |
| `STEEP_MIN_RELATIVE_RISE` | Relative rise threshold. | `utils/config.py:141` | No | No |
| `ENABLE_YT_REPLAY` | Include YouTube replay signals. | `utils/config.py:330` | No | No |
| `ENABLE_TWITCH_SIGNALS` | Include Twitch signals. | `utils/config.py:331` | No | No |
| `SIGNAL_WEIGHT_EXTERNAL` | External signal contribution. | `utils/config.py:334` | No | No |
| `SIGNAL_WEIGHT_AUDIO` | Audio contribution. | `utils/config.py:335` | No | No |
| `SIGNAL_WEIGHT_TRANSCRIPT` | Transcript contribution. | `utils/config.py:336` | No | No |
| `HEATMAP_GRID_STEP_S` | Heatmap sampling interval. | `utils/config.py:339` | No | No |
| `HEATMAP_WINDOW_S` | Rolling baseline window. | `utils/config.py:340` | No | No |
| `HEATMAP_MASK_PCT` | Fraction masked at each edge. | `utils/config.py:341` | No | No |
| `HEATMAP_PEAK_MIN_DISTANCE_S` | Minimum peak separation. | `utils/config.py:342` | No | No |
| `HEATMAP_MAX_COVERAGE_PCT` | Maximum selected fraction. | `utils/config.py:343` | No | No |
| `LONG_VIDEO_THRESHOLD_S` | Long-form cutoff. | `utils/config.py:344` | No | No |
| `NARRATIVE_PADDING_START_S` | Lead-in padding. | `utils/config.py:347` | No | No |
| `NARRATIVE_PADDING_END_S` | Tail padding. | `utils/config.py:348` | No | No |
| `DEAD_AIR_MAX_S` | Silence limit. | `utils/config.py:349` | No | No |
| `PAUSE_BOUNDARY_THRESHOLD_S` | Pause threshold for cuts. | `utils/config.py:350` | No | No |
| `RANK_WEIGHT_STANDALONE` | Standalone clarity weight. | `utils/config.py:353` | No | No |
| `RANK_WEIGHT_COMPLETENESS` | Completeness weight. | `utils/config.py:354` | No | No |
| `RANK_WEIGHT_HOOK` | Hook weight. | `utils/config.py:355` | No | No |
| `RANK_WEIGHT_HEAT` | Heat score weight. | `utils/config.py:356` | No | No |

### Test-only switches — leave unset on the VM

| Variable | Purpose / omission risk | Read at | `.env.example` | `.env` |
|---|---|---|:---:|:---:|
| `PYTEST_CURRENT_TEST` | Pytest marker that also forces offline edit behavior. | `pipeline/edit_llm.py:434` | No | No |
| `SKIP_BGUTIL_LIVE` | Skip live token service test by default. | `tests/test_youtube_bgutil.py:85` | No | No |

## Before first production boot

This is one concrete full-flow profile: Azure Compose, Supabase Auth, private R2 outputs, default Anthropic director plus OpenRouter selection, RunPod and all three Polar tiers. The startup section distinguishes actual boot failures from production policy. No Supabase service role, R2 public URL, Stripe, SMTP or alternate provider credentials are needed for this profile. Durable clip outputs do not make local source uploads portable.

**VM shell, not the service file:** export `BACKEND_IMAGE` and `BGUTIL_IMAGE` as reviewed image references and `PUBLIC_BACKEND_URL` as the externally reachable HTTPS API origin. Export `BACKEND_ENV_FILE` only for a nondefault file location. Compose already supplies `APP_ENV=production`, `ENABLE_OPS_ROUTES=0` and `TRANSCRIPTION_PROVIDER=runpod`. Validate with `docker compose -f deploy/azure/docker-compose.yml config --quiet`; after starting, check `/health` for `db_available: true` and exercise a real job and signed test event before cutover.

**Exact `.env.server` inputs for this profile:** replace every angle-bracket field, keep the intentional blank override, and use independent random secrets. The two model keys cover different paths, not two mandatory boot checks.

```dotenv
ENVIRONMENT=production
DATABASE_URL=<TLS PostgreSQL connection URI for the production database>
JWT_SECRET=<persistent high-entropy random secret of at least 32 characters>
COOKIE_SECURE=true
IP_SALT=<independent private random salt>
ADMIN_EMAILS=<approved comma-separated company addresses or leave empty>
ADMIN_EMAIL_OVERRIDES=
SUPABASE_URL=<production Supabase project HTTPS origin>
SUPABASE_PUBLISHABLE_KEY=<matching project publishable key>
FRONTEND_URL=<canonical HTTPS frontend origin without trailing slash>
CORS_ORIGINS=<comma-separated trusted HTTPS frontend origins>
CORS_ORIGIN_REGEX=^$
R2_ACCOUNT_ID=<storage account identifier>
R2_BUCKET=<existing private output bucket name>
R2_ACCESS_KEY_ID=<bucket-scoped access key ID>
R2_SECRET_ACCESS_KEY=<matching secret access key>
ANTHROPIC_API_KEY=<production Claude API credential>
OPENROUTER_API_KEY=<production selection API credential>
RUNPOD_API_KEY=<production RunPod API credential>
RUNPOD_WHISPER_ENDPOINT_ID=<bare Whisper endpoint ID>
POLAR_WEBHOOK_SECRET=<production webhook signing secret>
POLAR_GO_PRODUCT_ID=<live Creator Go product ID>
POLAR_PRO_PRODUCT_ID=<live Creator Pro product ID>
POLAR_MAX_PRODUCT_ID=<live Creator Max product ID>
```
