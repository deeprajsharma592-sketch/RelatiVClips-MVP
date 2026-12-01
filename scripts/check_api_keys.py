#!/usr/bin/env python3
"""Probe every configured LLM/API key with one tiny request.

Usage (local or over SSH on the server):

    cd ~/relativ\ server
    ./venv/bin/python scripts/check_api_keys.py
    # or
    .venv_edit/bin/python scripts/check_api_keys.py

Never prints a key. Exits 1 if a configured provider fails, 0 if all configured
providers answer, and lists unconfigured providers as SKIP.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib import error, request


def load_env(path: Path = Path(".env")) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return default


def fingerprint(key: str) -> str:
    if not key:
        return "unset"
    return f"set({len(key)} chars, …{key[-4:]})"


def post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float = 20.0) -> tuple[int, str]:
    try:
        import httpx

        response = httpx.post(url, json=payload, headers=headers, timeout=timeout)
        return response.status_code, response.text
    except Exception:
        pass
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with request.urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, body
    except error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001 - report the transport error
        return 0, f"{type(exc).__name__}: {exc}"


def check_openai_compatible(label: str, base: str, key: str, model: str) -> dict[str, Any]:
    base = base.rstrip("/")
    if base.endswith("/v1"):
        url = base + "/chat/completions"
    else:
        url = base + "/v1/chat/completions"
    started = time.perf_counter()
    status, body = post_json(
        url,
        {
            "model": model,
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
            "max_tokens": 8,
            "temperature": 0,
        },
        {"Authorization": f"Bearer {key}"},
    )
    elapsed = round(time.perf_counter() - started, 2)
    ok = status == 200
    snippet = body[:220].replace("\n", " ")
    return {"provider": label, "ok": ok, "status": status, "seconds": elapsed, "model": model, "body": snippet}


def check_anthropic(key: str, model: str) -> dict[str, Any]:
    started = time.perf_counter()
    status, body = post_json(
        "https://api.anthropic.com/v1/messages",
        {
            "model": model,
            "max_tokens": 8,
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
        },
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    elapsed = round(time.perf_counter() - started, 2)
    return {
        "provider": "anthropic",
        "ok": status == 200,
        "status": status,
        "seconds": elapsed,
        "model": model,
        "body": body[:220].replace("\n", " "),
    }


def main() -> int:
    load_env()
    checks: list[dict[str, Any]] = []
    skipped: list[str] = []

    edit_base = env("EDIT_LLM_BASE_URL", "JARVISLABS_BASE_URL", "DEEPSEEK_BASE_URL", default="https://models.jarvislabs.net/v1")
    edit_key = env("EDIT_LLM_API_KEY", "JARVISLABS_API_KEY", "DEEPSEEK_API_KEY")
    edit_model = env("EDIT_LLM_MODEL", "JARVISLABS_MODEL", default="deepseek-v4.1-flash-1017")
    if edit_key:
        checks.append(check_openai_compatible("edit-llm", edit_base, edit_key, edit_model))
    else:
        skipped.append("edit-llm (EDIT_LLM_API_KEY)")

    judge_base = env("EDIT_JUDGE_BASE_URL", "JARVISLABS_BASE_URL", default="https://models.jarvislabs.net/v1")
    judge_key = env("EDIT_JUDGE_API_KEY", "JARVISLABS_API_KEY")
    judge_model = env("EDIT_JUDGE_MODEL", default="deepseek-v4.1-flash-1017")
    if judge_key and not (judge_key == edit_key and judge_base == edit_base and judge_model == edit_model):
        checks.append(check_openai_compatible("edit-judge", judge_base, judge_key, judge_model))
    elif not judge_key:
        skipped.append("edit-judge (EDIT_JUDGE_API_KEY)")

    jarvis_key = env("JARVISLABS_API_KEY")
    jarvis_base = env("JARVISLABS_BASE_URL", default="https://models.jarvislabs.net/v1")
    jarvis_model = env("JARVISLABS_MODEL", default="deepseek-v4.1-flash-1017")
    if jarvis_key and jarvis_key != edit_key:
        checks.append(check_openai_compatible("jarvislabs", jarvis_base, jarvis_key, jarvis_model))
    elif not jarvis_key:
        skipped.append("jarvislabs (JARVISLABS_API_KEY)")

    anthropic_key = env("ANTHROPIC_API_KEY")
    if anthropic_key:
        checks.append(check_anthropic(anthropic_key, env("ANTHROPIC_MODEL", default="claude-haiku-5-5")))
    else:
        skipped.append("anthropic (ANTHROPIC_API_KEY)")

    openrouter_key = env("OPENROUTER_API_KEY")
    if openrouter_key:
        checks.append(
            check_openai_compatible(
                "openrouter",
                env("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1"),
                openrouter_key,
                env("OPENROUTER_MODEL", default="anthropic/claude-haiku-5.5"),
            )
        )
    else:
        skipped.append("openrouter (OPENROUTER_API_KEY)")

    deepseek_key = env("DEEPSEEK_API_KEY")
    if deepseek_key and deepseek_key != edit_key:
        checks.append(
            check_openai_compatible(
                "deepseek",
                env("DEEPSEEK_BASE_URL", default="https://api.deepseek.com"),
                deepseek_key,
                env("DEEPSEEK_MODEL", default="deepseek-flash"),
            )
        )

    openai_key = env("OPENAI_API_KEY")
    if openai_key:
        checks.append(check_openai_compatible("openai", "https://api.openai.com/v1", openai_key, env("OPENAI_MODEL", default="gpt-4o-mini")))
    else:
        skipped.append("openai (OPENAI_API_KEY)")

    print(json.dumps({"checks": checks, "skipped": skipped}, indent=2))
    for item in checks:
        mark = "OK" if item["ok"] else "FAIL"
        print(f"{mark:4} {item['provider']:12} {item['status']} {item['seconds']}s  {item.get('model','')}  {item['body'][:120]}")
    if skipped:
        print("SKIP " + ", ".join(skipped))
    return 0 if all(item["ok"] for item in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
