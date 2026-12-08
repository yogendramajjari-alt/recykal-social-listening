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
