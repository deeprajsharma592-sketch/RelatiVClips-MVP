"""Personalized product-feedback requests for signed-in RelatiV users."""
from __future__ import annotations

import html
import os
from typing import Any

from ..services.email_service import OutgoingEmail


def _app_url() -> str:
    return (
        os.getenv("PUBLIC_APP_URL")
        or os.getenv("NEXT_PUBLIC_APP_URL")
        or os.getenv("FRONTEND_URL")
        or "https://relativclips.com"
    ).rstrip("/")


def personalized_context(user: Any, *, clips_created: int, last_task: str | None = None) -> dict[str, Any]:
    name = (getattr(user, "name", "") or "").strip() or str(getattr(user, "email", "")).split("@")[0]
    return {
        "name": name,
        "plan_tier": getattr(user, "plan_tier", "free") or "free",
        "role": getattr(user, "role", "creator") or "creator",
        "clips_created": clips_created,
        "last_task": last_task or "",
    }


def _personal_line(context: dict[str, Any]) -> str:
    name = context.get("name") or "there"
    clips = int(context.get("clips_created") or 0)
    plan = context.get("plan_tier") or "free"
    if clips <= 0:
        return f"Hi {name} — you set up your RelatiV account but haven't generated a clip yet. That's exactly the moment I want to hear from you."
    if clips == 1:
        return f"Hi {name} — you've generated 1 clip on RelatiV. I'd love to know what worked and what got in the way."
    return f"Hi {name} — you've generated {clips} clips on RelatiV ({plan} plan). Your experience is the most useful signal I have."


def build_feedback_email(
    *,
    to: str,
    token: str,
    context: dict[str, Any],
    custom_note: str = "",
) -> OutgoingEmail:
    link = f"{_app_url()}/feedback/{token}"
    line = _personal_line(context)
    note = (custom_note or "").strip()
    note_html = (
        f"<p style='margin:18px 0;color:#3f3a33;'>{html.escape(note)}</p>" if note else ""
    )
    html_body = f"""\
<div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#f4efe5;padding:32px;">
  <div style="max-width:560px;margin:0 auto;background:#fffdf8;border:1px solid #e7dfd2;border-radius:14px;padding:32px;">
    <div style="font-size:12px;letter-spacing:1.5px;color:#8b8478;font-weight:700;">RELATIV / PRODUCT FEEDBACK</div>
    <h1 style="font-size:25px;line-height:1.25;color:#25221f;margin:14px 0 10px;">What should we fix next?</h1>
    <p style="font-size:14px;line-height:1.65;color:#5f594f;">{html.escape(line)}</p>
    {note_html}
    <p style="font-size:14px;line-height:1.65;color:#5f594f;">Two minutes is enough. Tell me what is breaking, what feels confusing, and what would make RelatiV genuinely useful for your workflow.</p>
    <p style="margin:26px 0;">
      <a href="{link}" style="display:inline-block;background:#3478e5;color:#fff;text-decoration:none;padding:13px 20px;border-radius:8px;font-weight:600;font-size:14px;">Share your feedback</a>
    </p>
    <p style="font-size:12px;line-height:1.6;color:#8b8478;">The form is tied to this email and expires in 30 days. Replies to this message also reach the founder directly.</p>
  </div>
</div>"""
    text_body = (
        f"{line}\n\n"
        + (f"{note}\n\n" if note else "")
        + "Tell us what is breaking, what feels confusing, and what would make RelatiV more useful.\n\n"
        + f"{link}\n\nThis link expires in 30 days."
    )
    return OutgoingEmail(
        to=to,
        subject="Quick question about your RelatiV workflow",
        html=html_body,
        text=text_body,
    )
