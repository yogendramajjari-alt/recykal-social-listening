"""
Turn a raw LinkedIn notification into a clean 'mention' record, and render the
'complete information summary' the team wants: who, what they posted, the kind
of mention, why it matters, and a direct link.

Optional Gemini pass adds a one-line 'why they tagged us' interpretation and a
sentiment label when ai.enabled is true.
"""
import hashlib

from common import log

KIND_LABELS = {
    "post_mention": "📣 Mentioned Recykal in a post",
    "comment_mention": "💬 Mentioned Recykal in a comment",
    "comment": "💬 Commented on a Recykal post",
    "share": "🔁 Reshared a Recykal post",
    "like": "👍 Reacted to a Recykal post",
    "other": "🔔 LinkedIn activity",
}

# Map raw action types (across platforms) to our internal kind.
ACTION_TO_KIND = {
    "SHARE_MENTION": "post_mention",
    "COMMENT_MENTION": "comment_mention",
    "COMMENT": "comment",
    "ADMIN_COMMENT": "comment",
    "ADMINISTRATOR_COMMENT_CREATED_ON_UGC_POST": "comment",
    "SHARE": "share",
    "LIKE": "like",
    # Meta / YouTube / X
    "TAG": "post_mention",
    "HASHTAG_MENTION": "post_mention",
    "VIDEO_MENTION": "post_mention",
    "TWEET_MENTION": "post_mention",
}


def _hash(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def normalize(raw, client=None):
    """Convert one raw notification dict into our mention record.

    The exact shape of LinkedIn's notification objects varies by action type;
    we read defensively and fall back to the raw URN/text where fields are
    missing, so an unexpected shape still produces a usable summary.
    """
    action = raw.get("action") or raw.get("notificationType") or "other"
    kind = ACTION_TO_KIND.get(action, "other")

    actor_urn = (raw.get("actor")
                 or raw.get("generatedActivity")
                 or raw.get("from")
                 or "")
    actor = {"name": "Someone on LinkedIn", "headline": "", "profile_url": ""}
    if client and actor_urn:
        try:
            actor = client.resolve_actor(actor_urn)
        except Exception as e:  # noqa: BLE001
            log(f"resolve_actor failed: {e}", "WARN")

    # mock data carries friendly fields directly
    actor_name = raw.get("actor_name") or actor.get("name") or "Someone on LinkedIn"
    actor_headline = raw.get("actor_headline") or actor.get("headline", "")
    actor_url = raw.get("actor_url") or actor.get("profile_url", "")

    text = raw.get("text") or raw.get("commentary") or raw.get("message") or ""
    permalink = raw.get("permalink") or raw.get("activityUrl") or ""
    occurred_at = raw.get("occurred_at") or raw.get("createdAt") or ""

    mention_id = raw.get("id") or _hash(action, actor_urn, text[:80], occurred_at, permalink)

    return {
        "id": mention_id,
        "source": raw.get("source", "linkedin"),
        "kind": kind,
        "action": action,
        "actor_name": actor_name,
        "actor_headline": actor_headline,
        "actor_url": actor_url,
        "text": text.strip(),
        "permalink": permalink,
        "occurred_at": occurred_at,
        "raw": raw,
    }


def gemini_text(cfg, prompt, timeout=40):
    """Shared Gemini text call. Returns '' if AI disabled or the call fails."""
    ai = cfg.get("ai", {})
    if not ai.get("enabled") or not ai.get("gemini_api_key"):
        return ""
    try:
        import requests
        model = ai.get("model", "gemini-2.0-flash")
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={ai['gemini_api_key']}")
        resp = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=timeout)
        if resp.status_code == 200:
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        log(f"Gemini {resp.status_code}: {resp.text[:160]}", "WARN")
    except Exception as e:  # noqa: BLE001
        log(f"Gemini call failed: {e}", "WARN")
    return ""


def enrich_with_ai(mention, cfg):
    """Optional: ask Gemini for a one-line interpretation + sentiment.
    No-op (returns mention unchanged) if AI is disabled or the call fails."""
    ai = cfg.get("ai", {})
    if not ai.get("enabled") or not ai.get("gemini_api_key"):
        return mention
    try:
        import requests
        prompt = (
            f"A user on {mention.get('source','social media')} referenced the word "
            "'Recykal'. Recykal is a recycling / circular-economy B2B platform in India "
            "(EPR, plastic/e-waste recycling, scrap marketplace). Decide if this is "
            "genuinely about THAT company (relevant) or an unrelated use of the word "
            "(e.g. a cricket tournament called 'Recykal Premier League', a person's "
            "name, spam).\n"
            "Also triage it per this support policy:\n"
            "- P1 = safety, exposed personal data, credible fraud, or a rapidly spreading reputational attack.\n"
            "- P2 = a public complaint, payment/transaction concern, repeated complaint, or significant service failure.\n"
            "- P3 = a DM, product query, onboarding help, or business/partnership enquiry.\n"
            "- P4 = appreciation, general feedback, or non-urgent engagement.\n"
            "CATEGORY is one of: appreciation, general, business, product, onboarding, "
            "campaign, careers, media, complaint, payment, technical, other.\n"
            "Reply with exactly five lines:\n"
            "RELEVANT: <yes|no>\n"
            "PRIORITY: <P1|P2|P3|P4>\n"
            "CATEGORY: <one word from the list>\n"
            "SENTIMENT: <positive|neutral|negative>\n"
            "WHY: <one short sentence on why they mentioned Recykal, or why it's unrelated>\n\n"
            f"Kind: {mention['kind']}\nActor: {mention['actor_name']}\n"
            f"Text: {mention['text'][:1500]}"
        )
        model = ai.get("model", "gemini-2.0-flash")
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{model}:generateContent?key={ai['gemini_api_key']}")
        resp = requests.post(url, json={
            "contents": [{"parts": [{"text": prompt}]}]
        }, timeout=30)
        if resp.status_code == 200:
            out = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            for line in out.splitlines():
                u = line.upper()
                if u.startswith("RELEVANT:"):
                    mention["relevant"] = line.split(":", 1)[1].strip().lower().startswith("y")
                if u.startswith("PRIORITY:"):
                    p = line.split(":", 1)[1].strip().upper()
                    mention["priority"] = p if p in ("P1", "P2", "P3", "P4") else "P4"
                if u.startswith("CATEGORY:"):
                    mention["category"] = line.split(":", 1)[1].strip().lower().split()[0] if line.split(":", 1)[1].strip() else "other"
                if u.startswith("SENTIMENT:"):
                    mention["sentiment"] = line.split(":", 1)[1].strip().lower()
                if u.startswith("WHY:"):
                    mention["why"] = line.split(":", 1)[1].strip()
    except Exception as e:  # noqa: BLE001
        log(f"AI enrich failed: {e}", "WARN")
    return mention


def kind_label(kind):
    return KIND_LABELS.get(kind, KIND_LABELS["other"])


def plain_text_summary(m):
    """A complete plain-text summary used for logs and as email fallback."""
    lines = [
        kind_label(m["kind"]),
        "",
        f"Who:   {m['actor_name']}" + (f" — {m['actor_headline']}" if m.get("actor_headline") else ""),
        f"When:  {m.get('occurred_at') or 'just now'}",
    ]
    if m.get("sentiment"):
        lines.append(f"Tone:  {m['sentiment']}")
    if m.get("why"):
        lines.append(f"Why:   {m['why']}")
    lines += [
        "",
        "What they posted:",
        (m.get("text") or "(no text content — e.g. a reaction/share)"),
        "",
        f"Open original: {m.get('permalink') or '(link unavailable)'}",
        f"Profile: {m.get('actor_url') or '(unavailable)'}",
    ]
    return "\n".join(lines)
