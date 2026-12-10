"""Shared helpers: config loading, paths, logging."""
import json
import os
import sys
from datetime import datetime, timezone

# Windows consoles default to cp1252 and choke on emoji in summaries. Force
# UTF-8 output and never let an un-encodable char crash the poller.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
# Committed, secret-free config used in hosted/CI builds (GitHub Actions): real
# channel IDs + live mode, with every token blank so secrets come from env vars.
CI_CONFIG_PATH = os.path.join(BASE_DIR, "config.ci.json")
EXAMPLE_CONFIG_PATH = os.path.join(BASE_DIR, "config.example.json")
# DB lives next to the code locally; on a host (Render) point DATA_DIR at a
# persistent disk so mentions.db survives restarts/redeploys.
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
DB_PATH = os.path.join(DATA_DIR, "mentions.db")

# Secrets are overlaid from environment variables when present, so real tokens
# never need to be committed. ENV name -> (section, key) in the config.
_ENV_SECRETS = {
    "SLACK_WEBHOOK_URL":    ("slack", "webhook_url"),
    "SLACK_URGENT_WEBHOOK": ("slack", "urgent_webhook"),
    "SLACK_LEADS_WEBHOOK":  ("slack", "leads_webhook"),
    "IG_ACCESS_TOKEN":      ("instagram", "access_token"),
    "FB_PAGE_TOKEN":        ("facebook", "page_access_token"),
    "YOUTUBE_API_KEY":      ("youtube", "api_key"),
    "GEMINI_API_KEY":       ("ai", "gemini_api_key"),
    "LINKEDIN_ACCESS_TOKEN": ("linkedin", "access_token"),
    "RESEND_API_KEY":       ("email", "resend_api_key"),
}


def _overlay_env(cfg):
    for env_name, (section, key) in _ENV_SECRETS.items():
        val = os.environ.get(env_name)
        if val:
            cfg.setdefault(section, {})[key] = val
    return cfg


def load_config():
    """Load config.json (falling back to config.example.json), then overlay any
    secret values provided via environment variables (used in hosted deploys)."""
    path = next((p for p in (CONFIG_PATH, CI_CONFIG_PATH, EXAMPLE_CONFIG_PATH)
                 if os.path.exists(p)), EXAMPLE_CONFIG_PATH)
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = _overlay_env(cfg)
    cfg["_source"] = path
    return cfg


def save_config(cfg):
    """Persist config back to config.json (used to store refreshed tokens)."""
    to_save = {k: v for k, v in cfg.items() if not k.startswith("_")}
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(to_save, f, indent=2)


def now_utc():
    return datetime.now(timezone.utc)


def log(msg, level="INFO"):
    stamp = now_utc().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{stamp}] [{level}] {msg}", flush=True)
    sys.stdout.flush()
