#!/usr/bin/env python3
"""Isolated server-side multi-model clip-selection audit CLI.

Must be run on ``relativserver`` with a rotated OpenRouter key in the process env:

    export OPENROUTER_AUDIT_API_KEY="sk-or-v1-..."
    ./venv/bin/python -m experiments.model_audit.run_audit \
        --url "https://youtu.be/i0dfntgO7dc" \
        --user-email "<your_email>" \
        --clips 3
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from pathlib import Path

from .sandbox import capture_env_openrouter_key, load_infra_dotenv

# Capture process-provided OpenRouter key BEFORE any backend import invokes load_dotenv().
_ENV_OPENROUTER_KEY, _ENV_KEY_SOURCE = capture_env_openrouter_key()


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Isolated multi-model OpenRouter clip-selection server audit.")
    ap.add_argument("--url", default="https://youtu.be/i0dfntgO7dc", help="Source YouTube URL")
    ap.add_argument("--models", nargs="+", default=None, help="Subset of audit slugs or short_ids (default: all 7)")
    ap.add_argument("--clips", type=int, default=3, help="Max clips per model (default: 3)")
    ap.add_argument("--user-email", default="", help="Target Clip Vault user email (no credits deducted)")
    ap.add_argument("--work-dir", default="temp/model_audit", help="Isolated artifact/cache root")
    ap.add_argument("--run-id", default="", help="Optional deterministic run identifier")
    ap.add_argument("--max-budget-usd", type=float, default=5.0, help="Experimental OpenRouter spend cap")
    ap.add_argument("--disable-editing", action="store_true", help="Pass enable_editing=False (default: True)")
    ap.add_argument("--skip-vault", action="store_true", help="Skip Postgres/R2 Clip Vault delivery")
    ap.add_argument("--selection-only", action="store_true", help="Run all selection stages but skip rendering/delivery")
    ap.add_argument(
        "--signal-mode",
        choices=["transcript", "sound", "video"],
        default="sound",
        help="Signals given to the selector: transcript only, +audio energy, or +visual activity",
    )
    ap.add_argument("--check-only", action="store_true", help="Verify env key, model slugs, DB user, and R2 config")
    ap.add_argument("--allow-local", action="store_true", help="Override macOS local-machine safeguard")
    return ap


async def _run_async(args: argparse.Namespace) -> int:
    load_infra_dotenv(Path(".env"))

    from .ingest import run_shared_ingest
    from .models import resolve_audit_models
    from .openrouter_client import OpenRouterAuditClient
    from .render_and_deliver import lookup_user_id_by_email, render_and_deliver_model_clips
    from .report import write_audit_reports
    from .sandbox import AuditSandbox
    from .selector_runner import run_model_selection

    if not _ENV_OPENROUTER_KEY:
        print(
            "ERROR: No rotated OpenRouter key found in process environment.\n"
            "Supply OPENROUTER_AUDIT_API_KEY (or OPENROUTER_API_KEY) via env vars before launching; "
            "this harness deliberately refuses to read production OpenRouter keys out of .env.",
            file=sys.stderr,
        )
        return 2

    # Ensure later dotenv() imports (e.g. database.session) never overwrite env with stale .env OpenRouter keys.
    os.environ["OPENROUTER_API_KEY"] = _ENV_OPENROUTER_KEY

    if sys.platform == "darwin" and not args.allow_local and not args.check_only:
        print(
            "ERROR: Refusing to execute full video audit on local macOS host. "
            "Run on relativserver (or pass --allow-local explicitly if intended).",
            file=sys.stderr,
        )
        return 2

    specs = resolve_audit_models(args.models)
    client = OpenRouterAuditClient(
        _ENV_OPENROUTER_KEY,
        max_budget_usd=args.max_budget_usd,
    )
    meta = client.check_key_and_catalog(specs)
    routing = client.probe_model_routing(specs)
    reachable_count = sum(1 for err in routing.values() if err is None)

    user_id: str | None = None
    if not args.skip_vault:
        user_id = await lookup_user_id_by_email(args.user_email)

    if args.check_only:
        from backend.services.clip_storage import get_storage_backend
        print(
            f"PREFLIGHT OK | key_source={_ENV_KEY_SOURCE} | label={meta.get('label')} | "
            f"remaining=${meta.get('limit_remaining')} | models={len(specs)} | "
            f"reachable={reachable_count}/{len(specs)} | storage={get_storage_backend()} | "
            f"vault_user={user_id or 'skipped'}"
        )
        for slug, err in routing.items():
            print(f"  probe {slug}: {'OK' if err is None else err}")
        return 0 if reachable_count == len(specs) else 3

    if reachable_count == 0:
        print(
            "ERROR: 0 of %d models are currently reachable with this OpenRouter key:\n" % len(specs)
            + "\n".join(f"  - {slug}: {err}" for slug, err in routing.items()),
            file=sys.stderr,
        )
        return 3

    run_id = args.run_id.strip() or uuid.uuid4().hex[:10]
    sandbox = AuditSandbox.create(run_id=run_id, base_dir=args.work_dir)
    log = sandbox.setup_logging(run_id)
    log.info(
        "Starting isolated audit %s (%d models, max_clips=%d, editing=%s, vault_user=%s, key_source=%s, signal_mode=%s)",
        run_id,
        len(specs),
        args.clips,
        not args.disable_editing,
        user_id or "skipped",
        _ENV_KEY_SOURCE,
        args.signal_mode,
    )

    ingest = run_shared_ingest(args.url, sandbox, log, run_id=run_id, signal_mode=args.signal_mode)
    paired_results = []
    for spec in specs:
        log.info("=== Competing Model: %s (%s) ===", spec.label, spec.slug)
        sel = run_model_selection(
            spec,
            ingest,
            client,
            log,
            requested_clip_count=max(1, min(3, int(args.clips))),
        )
        if args.selection_only:
            from .render_and_deliver import ModelDeliveryResult
            deliv = ModelDeliveryResult(
                model=spec,
                task_id=f"selection-only-{run_id[:8]}-{spec.short_id[:16]}",
            )
        else:
            deliv = await render_and_deliver_model_clips(
                selection=sel,
                ingest=ingest,
                sandbox=sandbox,
                log=log,
                run_id=run_id,
                user_id=user_id,
                enable_editing=not args.disable_editing,
                requested_clip_count=max(1, min(3, int(args.clips))),
                deliver_to_vault=not args.skip_vault,
            )
        paired_results.append((sel, deliv))

    json_path, md_path = write_audit_reports(
        run_id=run_id,
        ingest=ingest,
        results=paired_results,
        reports_dir=sandbox.reports_dir,
        key_label=meta.get("label"),
    )
    log.info("Audit complete! Total OpenRouter spend: $%.4f", client.spent_usd())
    log.info("Markdown report: %s", md_path)
    log.info("JSON report: %s", json_path)
    print(md_path.read_text(encoding="utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return asyncio.run(_run_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
