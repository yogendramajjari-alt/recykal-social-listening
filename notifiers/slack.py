"""Post a mention to Slack via an incoming webhook (Block Kit formatted)."""
import requests

from common import log
from summarizer import kind_label


def send_slack(mention, cfg):
    sc = cfg.get("slack", {})
    if not sc.get("enabled") or not sc.get("webhook_url"):
        return False

    headline = kind_label(mention["kind"])
    who = mention["actor_name"]
    if mention.get("actor_headline"):
        who += f"  ·  {mention['actor_headline']}"

    text = mention.get("text") or "_(no text — e.g. a reaction or reshare)_"
    if len(text) > 2800:
        text = text[:2800] + " …"

    context_bits = []
    if mention.get("sentiment"):
        emoji = {"positive": "🟢", "negative": "🔴"}.get(mention["sentiment"], "⚪")
        context_bits.append(f"{emoji} {mention['sentiment'].title()}")
    if mention.get("occurred_at"):
        context_bits.append(mention["occurred_at"])

    platform = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook",
                "youtube": "YouTube", "twitter": "X / Twitter"}.get(mention.get("source"), "Social")
    priority = (mention.get("priority") or "").upper()
    category = mention.get("category") or ""
    # P1/P2 or a negative mention is urgent; P1 is a hard escalation
    urgent = priority in ("P1", "P2") or mention.get("sentiment") == "negative"
    p1 = priority == "P1"
    blocks = []
    if p1:
        blocks.append({"type": "section", "text": {"type": "mrkdwn",
            "text": "🚨🚨 <!channel> *P1 CRITICAL — escalate to Ayesha + leadership NOW* 🚨🚨"}})
    elif urgent:
        blocks.append({"type": "section", "text": {"type": "mrkdwn",
            "text": f"🚨 <!channel> *{priority or 'Negative'} — needs a fast human response*"}})
    _pin = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "🟢"}.get(priority, "")
    blocks += [
        {"type": "header", "text": {"type": "plain_text", "text": f"{_pin} {platform} mention of Recykal"}},
        {"type": "section", "text": {"type": "mrkdwn",
            "text": f"*{headline}*" + (f"   ·   *{priority}*" if priority else "") + (f"   ·   _{category}_" if category else "")}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Who:*\n{who}"},
            {"type": "mrkdwn", "text": f"*Profile:*\n<{mention.get('actor_url') or '#'}|View>"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*What they posted:*\n>{text}"}},
    ]
    if mention.get("why"):
        blocks.append({"type": "section",
                       "text": {"type": "mrkdwn", "text": f"*Why they likely tagged us:* {mention['why']}"}})
    if context_bits:
        blocks.append({"type": "context",
                       "elements": [{"type": "mrkdwn", "text": "  •  ".join(context_bits)}]})
    if mention.get("permalink"):
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": f"Open on {platform}"},
             "url": mention["permalink"], "style": "primary"}]})
    blocks.append({"type": "divider"})

    payload = {
        "text": f"{'🚨 NEGATIVE — ' if urgent else ''}{platform} mention of Recykal — {headline} by {mention['actor_name']}",
        "blocks": blocks,
    }
    # negatives can go to a dedicated urgent channel if one is configured
    target = sc.get("urgent_webhook") if (urgent and sc.get("urgent_webhook")) else sc["webhook_url"]
    try:
        resp = requests.post(target, json=payload, timeout=20)
        if resp.status_code == 200:
            return True
        log(f"Slack webhook returned {resp.status_code}: {resp.text[:200]}", "ERROR")
    except Exception as e:  # noqa: BLE001
        log(f"Slack send failed: {e}", "ERROR")
    return False


def send_lead(mention, cfg, case_id=None):
    """Route a business/partnership lead to the sales team (SOP §7).
    Uses slack.leads_webhook if set, else the main webhook."""
    sc = cfg.get("slack", {})
    target = sc.get("leads_webhook") or sc.get("webhook_url")
    if not sc.get("enabled") or not target:
        return False

    platform = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook",
                "youtube": "YouTube", "twitter": "X / Twitter"}.get(mention.get("source"), "Social")
    who = mention.get("actor_name") or "Someone"
    if mention.get("actor_headline"):
        who += f"  ·  {mention['actor_headline']}"
    text = (mention.get("text") or "_(no text)_")
    if len(text) > 1500:
        text = text[:1500] + " …"

    blocks = [
        {"type": "section", "text": {"type": "mrkdwn",
            "text": "🤝 <!channel> *New business lead — route to Sales / BD*"}},
        {"type": "section", "text": {"type": "mrkdwn",
            "text": f"*{platform} lead*" + (f"   ·   {case_id}" if case_id else "")}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*From:*\n{who}"},
            {"type": "mrkdwn", "text": f"*Profile:*\n<{mention.get('actor_url') or '#'}|View>"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*What they said:*\n>{text}"}},
    ]
    if mention.get("why"):
        blocks.append({"type": "section",
                       "text": {"type": "mrkdwn", "text": f"*Opportunity:* {mention['why']}"}})
    if mention.get("permalink"):
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": f"Open on {platform}"},
             "url": mention["permalink"], "style": "primary"}]})
    blocks.append({"type": "divider"})

    payload = {"text": f"🤝 New business lead from {who} on {platform}", "blocks": blocks}
    try:
        resp = requests.post(target, json=payload, timeout=20)
        if resp.status_code == 200:
            return True
        log(f"Slack lead webhook returned {resp.status_code}: {resp.text[:200]}", "ERROR")
    except Exception as e:  # noqa: BLE001
        log(f"Slack lead send failed: {e}", "ERROR")
    return False
