"""
Response bank (Social Media Monitoring SOP §6-7).

Pre-approved reply templates grouped by scenario. Templates live in
responses.json (editable without touching code). The dashboard shows the full
bank at /responses and surfaces category-matched suggestions on each case card.
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_PATH = os.path.join(_HERE, "responses.json")

# Map an AI/case category (or sentiment) to the response-bank category key.
CASE_CATEGORY_MAP = {
    "appreciation": "appreciation",
    "positive": "appreciation",
    "query": "query",
    "question": "query",
    "information": "query",
    "business": "business",
    "lead": "business",
    "partnership": "business",
    "sales": "business",
    "complaint": "complaint",
    "payment": "payment",
    "billing": "payment",
    "technical": "technical",
    "bug": "technical",
    "negative": "negative",
    "crisis": "negative",
    "fraud": "negative",
    "safety": "negative",
    "offtopic": "offtopic",
    "irrelevant": "offtopic",
}


def load_bank():
    """Return the list of category dicts. Empty list if the file is missing/bad."""
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            return json.load(f).get("categories", [])
    except Exception:  # noqa: BLE001
        return []


def all_categories():
    return load_bank()


def _fill(text, name=None):
    handle = (name or "there").lstrip("@") or "there"
    return text.replace("{name}", handle)


BRAND_GUIDE = (
    "You are the social media manager for Recykal, India's leading circular-economy "
    "B2B platform (EPR compliance, plastic/e-waste recycling, scrap marketplace, DRS). "
    "Voice: warm, human, accountable, concise, professional. Never defensive. "
    "Rules: acknowledge the person by name if known; never invent facts, figures, "
    "offers, refunds or commitments; for complaints, apologise sincerely and move to "
    "DM/email (connect@recykal.com) rather than resolving publicly; for leads, express "
    "interest and route to the team; keep it 1-3 short sentences; at most one tasteful "
    "emoji; no hashtags unless it's pure appreciation. Output ONLY the reply text."
)


def draft_reply(case, cfg):
    """AI-draft a tailored public reply for a case/mention. Returns '' if AI off/fails.
    This is a DRAFT for human approval — it is never auto-sent."""
    from summarizer import gemini_text
    name = (case.get("handle") or case.get("actor_name") or "").lstrip("@")
    platform = case.get("platform") or case.get("source") or "social media"
    examples = for_case(category=case.get("category"), sentiment=case.get("sentiment"),
                        name=name or None, limit=2)
    style = "\n".join(f"- {e['text']}" for e in examples) if examples else ""
    prompt = (
        BRAND_GUIDE + "\n\n"
        f"Platform: {platform}\n"
        f"Person: {name or 'unknown'}\n"
        f"Priority: {case.get('priority') or '-'}  Category: {case.get('category') or '-'}  "
        f"Sentiment: {case.get('sentiment') or '-'}\n"
        f"Their post/comment:\n\"\"\"{(case.get('text') or '')[:1200]}\"\"\"\n\n"
        "Approved reply templates for this situation (match their tone, but tailor to "
        f"what this person actually said — do NOT copy verbatim):\n{style}\n\n"
        "Write the single best reply now."
    )
    draft = gemini_text(cfg, prompt, timeout=30)
    # strip accidental wrapping quotes/markdown
    return draft.strip().strip('"').strip()


def for_case(category=None, sentiment=None, name=None, limit=4):
    """Suggested templates for a case, matched by category then sentiment.
    Returns a flat list of {id, title, text} with {name} filled in."""
    bank = load_bank()
    by_key = {c["key"]: c for c in bank}

    key = None
    if category:
        key = CASE_CATEGORY_MAP.get(category.strip().lower())
    if not key and sentiment:
        key = CASE_CATEGORY_MAP.get(sentiment.strip().lower())
    if not key:
        key = "query"  # safe neutral default

    cat = by_key.get(key)
    out = []
    if cat:
        for t in cat["templates"]:
            out.append({"id": t["id"], "title": t["title"],
                        "label": cat["label"], "text": _fill(t["text"], name)})
    # for negatives, also offer the complaint acknowledgement as a softer option
    if key == "negative" and "complaint" in by_key:
        for t in by_key["complaint"]["templates"][:1]:
            out.append({"id": t["id"], "title": t["title"],
                        "label": by_key["complaint"]["label"], "text": _fill(t["text"], name)})
    return out[:limit]
