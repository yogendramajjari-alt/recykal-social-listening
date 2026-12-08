"""Send a mention summary by email via Resend (same provider used across the
other Recykal projects). Falls back to plain text if HTML isn't wanted."""
import html

import requests

from common import log
from summarizer import kind_label, plain_text_summary

RESEND_URL = "https://api.resend.com/emails"


def _html_body(m):
    def esc(s):
        return html.escape(s or "")

    tone = ""
    if m.get("sentiment"):
        color = {"positive": "#1a7f37", "negative": "#c0362c"}.get(m["sentiment"], "#57606a")
        tone = (f'<span style="background:{color};color:#fff;padding:2px 8px;'
                f'border-radius:10px;font-size:12px">{esc(m["sentiment"].title())}</span>')

    why = f'<p style="margin:8px 0;color:#444"><b>Why they likely tagged us:</b> {esc(m.get("why",""))}</p>' if m.get("why") else ""
    text = esc(m.get("text") or "(no text content — e.g. a reaction or reshare)").replace("\n", "<br>")
    link = m.get("permalink") or "#"
    profile = m.get("actor_url") or "#"

    return f"""\
<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:620px;margin:auto">
  <div style="border:1px solid #e5e7eb;border-radius:12px;overflow:hidden">
    <div style="background:#0a66c2;color:#fff;padding:14px 20px;font-size:15px;font-weight:600">
      LinkedIn mention of Recykal
    </div>
    <div style="padding:20px">
      <p style="font-size:16px;margin:0 0 12px">{esc(kind_label(m["kind"]))} &nbsp; {tone}</p>
      <p style="margin:6px 0"><b>Who:</b> {esc(m["actor_name"])}{(' — ' + esc(m["actor_headline"])) if m.get("actor_headline") else ''}</p>
      <p style="margin:6px 0"><b>When:</b> {esc(m.get("occurred_at") or "just now")}</p>
      {why}
      <div style="background:#f6f8fa;border-left:3px solid #0a66c2;padding:12px 14px;margin:14px 0;border-radius:6px">
        <div style="font-size:12px;color:#666;margin-bottom:6px">WHAT THEY POSTED</div>
        <div style="font-size:14px;color:#111;line-height:1.5">{text}</div>
      </div>
      <p style="margin:18px 0 6px">
        <a href="{esc(link)}" style="background:#0a66c2;color:#fff;text-decoration:none;padding:10px 18px;border-radius:8px;font-size:14px">Open on LinkedIn</a>
        &nbsp;&nbsp;<a href="{esc(profile)}" style="color:#0a66c2;font-size:14px">View profile</a>
      </p>
    </div>
  </div>
  <p style="color:#9ca3af;font-size:12px;text-align:center;margin-top:12px">
    Recykal LinkedIn Mention Monitor · automated alert
  </p>
</div>"""


def send_email(mention, cfg, subject_prefix="LinkedIn mention"):
    ec = cfg.get("email", {})
    if not ec.get("enabled"):
        return False
    if ec.get("provider") != "resend" or not ec.get("resend_api_key"):
        log("Email: only Resend is wired up and no resend_api_key set — skipping.", "WARN")
        return False

    subject = f"{subject_prefix}: {mention['actor_name']} {kind_label(mention['kind']).split(' ',1)[-1]}"
    payload = {
        "from": ec.get("from", "mentions@recykal.com"),
        "to": ec.get("to", []),
        "subject": subject[:120],
        "html": _html_body(mention),
        "text": plain_text_summary(mention),
    }
    try:
        resp = requests.post(RESEND_URL, json=payload, timeout=30, headers={
            "Authorization": f"Bearer {ec['resend_api_key']}",
            "Content-Type": "application/json",
        })
        if resp.status_code in (200, 201):
            return True
        log(f"Resend returned {resp.status_code}: {resp.text[:200]}", "ERROR")
    except Exception as e:  # noqa: BLE001
        log(f"Email send failed: {e}", "ERROR")
    return False
