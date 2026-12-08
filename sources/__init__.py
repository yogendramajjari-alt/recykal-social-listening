"""
Source adapters. Each module exposes:
    is_enabled(cfg) -> bool
    fetch(cfg)      -> list[dict]   (raw mention dicts; 'source' is set for you)
    LABEL, ICON                     (display metadata)

The poller iterates REGISTRY and merges everything into one stream that lands in
the same SQLite store -> same Slack + dashboard, regardless of platform.
"""
from . import linkedin, instagram, facebook, youtube, twitter

REGISTRY = [
    ("linkedin", linkedin),
    ("instagram", instagram),
    ("facebook", facebook),
    ("youtube", youtube),
    ("twitter", twitter),
]

META = {
    "linkedin": {"label": "LinkedIn", "icon": "in"},
    "instagram": {"label": "Instagram", "icon": "IG"},
    "facebook": {"label": "Facebook", "icon": "f"},
    "youtube": {"label": "YouTube", "icon": "YT"},
    "twitter": {"label": "X / Twitter", "icon": "X"},
}
