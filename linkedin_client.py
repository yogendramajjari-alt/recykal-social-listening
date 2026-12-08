"""
LinkedIn Community Management API client.

The one feed LinkedIn exposes for brand mentions is the organization
notifications endpoint. For a Page you administer it returns notification
objects that include mentions of the org in other people's posts and comments,
comments on your posts, shares, etc.

Docs: Community Management API > Organization Notifications
  GET https://api.linkedin.com/rest/organizationalEntityNotifications
  required scope: r_organization_social (+ the app approved for the
  Community Management API product, authorized by a Page admin)

Nothing here runs against the live API until config.poller.mock_mode is false
and a valid access_token is present. Until then the poller uses mock_data.py.
"""
import time
import requests

from common import log, save_config, now_utc

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
API_BASE = "https://api.linkedin.com/rest"

# Notification action types the endpoint can return. We care about the ones
# that mean "someone talked about Recykal". Kept as a set so new types the API
# adds don't break us — anything unknown is still captured and shown.
MENTION_ACTIONS = {
    "SHARE_MENTION",          # Recykal mentioned in someone's post/share
    "COMMENT_MENTION",        # Recykal mentioned in a comment
    "COMMENT",                # comment on a Recykal post
    "ADMIN_COMMENT",
    "SHARE",                  # someone reshared a Recykal post
    "LIKE",
    "ADMINISTRATOR_COMMENT_CREATED_ON_UGC_POST",
}


class LinkedInClient:
    def __init__(self, cfg):
        self.cfg = cfg
        self.li = cfg["linkedin"]

    # ---- auth -------------------------------------------------------------
    def _headers(self):
        return {
            "Authorization": f"Bearer {self.li['access_token']}",
            "X-Restli-Protocol-Version": "2.0.0",
            "LinkedIn-Version": self.li.get("api_version", "202410"),
        }

    def token_valid(self):
        tok = self.li.get("access_token")
        exp = self.li.get("token_expires_at", 0)
        # refresh a little early
        return bool(tok) and (exp == 0 or exp > time.time() + 300)

    def refresh_access_token(self):
        """Use the refresh_token to mint a new access_token (LinkedIn tokens
        last ~60 days; refresh tokens ~1 year). Returns True on success."""
        rt = self.li.get("refresh_token")
        if not rt:
            log("No refresh_token in config; cannot auto-refresh. Re-run the "
                "OAuth step in the setup guide.", "WARN")
            return False
        resp = requests.post(TOKEN_URL, data={
            "grant_type": "refresh_token",
            "refresh_token": rt,
            "client_id": self.li["client_id"],
            "client_secret": self.li["client_secret"],
        }, timeout=30)
        if resp.status_code != 200:
            log(f"Token refresh failed {resp.status_code}: {resp.text[:300]}", "ERROR")
            return False
        data = resp.json()
        self.li["access_token"] = data["access_token"]
        self.li["token_expires_at"] = int(time.time()) + int(data.get("expires_in", 5184000))
        if data.get("refresh_token"):
            self.li["refresh_token"] = data["refresh_token"]
        save_config(self.cfg)
        log("Access token refreshed.", "INFO")
        return True

    def ensure_token(self):
        if self.token_valid():
            return True
        return self.refresh_access_token()

    # ---- notifications ----------------------------------------------------
    def fetch_notifications(self, since_ms=None):
        """Fetch organization notifications. Returns a list of raw notification
        dicts (newest-ish first). `since_ms` optionally filters by epoch millis.

        Raises RuntimeError with a readable message on auth/permission errors so
        the poller can surface them instead of crashing silently."""
        if not self.ensure_token():
            raise RuntimeError("No valid LinkedIn access token — see SETUP guide.")

        org_urn = self.li["organization_urn"]
        params = {
            "q": "criteria",
            "organizationalEntity": org_urn,
            "count": 50,
        }
        if since_ms:
            # timeRange is passed as two query params in Restli 2.0 style
            params["timeRange.start"] = int(since_ms)
            params["timeRange.end"] = int(time.time() * 1000)

        url = f"{API_BASE}/organizationalEntityNotifications"
        resp = requests.get(url, headers=self._headers(), params=params, timeout=45)

        if resp.status_code == 401:
            # token expired mid-flight — try one refresh then retry once
            if self.refresh_access_token():
                resp = requests.get(url, headers=self._headers(), params=params, timeout=45)
        if resp.status_code == 403:
            raise RuntimeError(
                "403 from LinkedIn: the app is not approved for the Community "
                "Management API, or the token lacks r_organization_social, or "
                "you are not an admin of this Page. See SETUP guide section 3.")
        if resp.status_code != 200:
            raise RuntimeError(f"LinkedIn API {resp.status_code}: {resp.text[:400]}")

        return resp.json().get("elements", [])

    def fetch_post(self, share_urn):
        """Fetch the text/body of a post or UGC share by URN, best-effort.
        Used to enrich a mention with the actual post content. Returns dict or None."""
        if not share_urn:
            return None
        try:
            # ugcPosts / shares endpoints vary by URN type; this is best-effort
            encoded = requests.utils.quote(share_urn, safe="")
            url = f"{API_BASE}/posts/{encoded}"
            resp = requests.get(url, headers=self._headers(), timeout=30)
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:  # noqa: BLE001
            log(f"fetch_post failed for {share_urn}: {e}", "WARN")
        return None

    def resolve_actor(self, actor_urn):
        """Best-effort: turn a person/org URN into a display name + headline.
        Member profiles require additional scopes and are often restricted; we
        degrade gracefully to the URN if we can't resolve it."""
        if not actor_urn:
            return {"name": "Unknown", "headline": "", "urn": actor_urn}
        name = actor_urn.split(":")[-1]
        return {"name": name, "headline": "", "urn": actor_urn,
                "profile_url": _urn_to_url(actor_urn)}


def _urn_to_url(urn):
    if not urn:
        return ""
    if "organization" in urn:
        return f"https://www.linkedin.com/company/{urn.split(':')[-1]}/"
    if "person" in urn or "member" in urn:
        return f"https://www.linkedin.com/in/{urn.split(':')[-1]}/"
    return ""
