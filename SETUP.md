# Recykal LinkedIn Mention Monitor — Setup

Live alerts to **Slack + Email + a local dashboard** whenever someone mentions
Recykal on LinkedIn (in a post or a comment), reshares, or comments on a
Recykal post — with a full summary: who, their headline, what they wrote, why
it likely matters, and a direct link.

The engine is fully built and runs **today in MOCK mode** so you can see the
whole pipeline. Going live is three things: (1) a LinkedIn developer app, (2)
a Slack webhook, (3) a Resend email key. Only step 1 needs LinkedIn approval.

---

## 0. One-time: run it in mock mode (no secrets needed)

```powershell
cd C:\Users\yogendra.majjari\recykal-linkedin-mentions
python poller.py --once        # pulls 4 sample mentions into the database
python dashboard.py            # open http://127.0.0.1:8660
```

You'll see sample mentions rendered exactly as the real ones will appear.
Everything below just swaps the mock feed for the live one.

---

## 1. Slack delivery (5 minutes)

1. Go to <https://api.slack.com/apps> → **Create New App** → *From scratch*.
2. Name it "Recykal Mentions", pick your workspace.
3. Left menu → **Incoming Webhooks** → toggle **On**.
4. **Add New Webhook to Workspace** → choose the channel (e.g. `#recykal-mentions`) → **Allow**.
5. Copy the webhook URL (`https://hooks.slack.com/services/…`).
6. Paste it into `config.json` → `slack.webhook_url`.

Test: `python poller.py --test-delivery` — a formatted card should land in Slack.

---

## 2. Email delivery (Resend — you already use it elsewhere)

1. In your Resend account, create an API key.
2. `config.json` → `email.resend_api_key` = the key, and set `email.to` to the
   list of team addresses that should receive alerts.
3. `email.from` must be on a Resend-verified domain (recykal.com if verified).

Test: `python poller.py --test-delivery`.

> Prefer Gmail API instead of Resend? Say so and I'll wire the Gmail sender you
> already use in the webinar-reminder / email projects.

---

## 3. LinkedIn live feed (the real work — needs Page-admin + approval)

This is the only ToS-safe way to get brand mentions as a feed. You admin the
Recykal Page, so you can do all of this.

### 3a. Create the developer app
1. Go to <https://www.linkedin.com/developers/apps> → **Create app**.
2. **App name:** Recykal Mention Monitor.
3. **LinkedIn Page:** select the **Recykal** company Page (this is why Page-admin
   matters — it ties the app to the Page and lets you request org permissions).
4. Upload a logo, accept terms, create.

### 3b. Request the Community Management API product
1. Open your app → **Products** tab.
2. Request **Community Management API** (this is the product that grants the
   `organizationalEntityNotifications` endpoint and `r_organization_social`).
   - Also add **Sign In with LinkedIn using OpenID Connect** (needed for OAuth).
3. Submit. LinkedIn reviews this — **approval can take a few days to ~2 weeks.**
   You may be asked to describe the use case: *"Internal tool to notify our
   social/marketing team when our own company Page is mentioned on LinkedIn."*

> ⚠️ This approval is the one external gate I can't do for you. Everything else
> is ready and waiting. If approval stalls, ping LinkedIn developer support from
> the app page, or tell me and we'll fall back to a social-listening SaaS.

### 3c. Get the numeric Page ID
- Open the Recykal Page admin view; the URL contains the numeric id, or go to
  **Admin tools → Page info**. Put it in `config.json`:
  - `linkedin.organization_id` = `1234567`
  - `linkedin.organization_urn` = `urn:li:organization:1234567`

### 3d. Authorize and get tokens (once the product is approved)
1. App → **Auth** tab. Copy **Client ID** and **Client secret** into `config.json`.
2. Add an **Authorized redirect URL**: `http://localhost:8000/callback`.
3. Run the helper (built for you):
   ```powershell
   python get_token.py
   ```
   It opens LinkedIn's consent page, you approve as a Page admin, and it writes
   `access_token` + `refresh_token` into `config.json` automatically.
   - Access tokens last ~60 days; the poller auto-refreshes using the refresh
     token (valid ~1 year), so you won't have to repeat this often.

### 3e. Go live
In `config.json` set `poller.mock_mode` = **false**, then:
```powershell
python poller.py            # runs forever, polls every 3 min
```

---

## 4. Keep it running

- **Dashboard:** `start_dashboard.bat` → http://127.0.0.1:8660
- **Poller:** `start_poller.bat` (keep the window open), or add it to your
  existing FRIDAY autostart so it launches with your other agents.
- Single pass on a schedule instead of a long-running loop:
  `python poller.py --once` (good for a repeating task).

---

## 5. Instagram + Facebook (one Meta app)

Meta's Graph API handles **both** Instagram and Facebook from a single app.

### 5a. Prerequisites
- The Recykal **Instagram** account must be a **Business or Creator** account.
- It must be **linked to the Recykal Facebook Page** (Instagram → Settings → Account type / linked Page).
- You must be an **admin** of the Recykal Facebook Page (you are of LinkedIn; confirm for FB too).

### 5b. Create the Meta app
1. Go to <https://developers.facebook.com/apps> → **Create app**.
2. Use case: **Other** → type **Business**.
3. Add products: **Instagram Graph API** and **Facebook Login** (and **Pages API**).
4. In **App settings → Basic**, note the App ID / App Secret.

### 5c. Permissions (these need Meta App Review)
- `instagram_basic`, `instagram_manage_comments` — for IG @-mentions/tags
- `pages_read_user_content`, `pages_show_list` — for Facebook Page tags
- Submit for **App Review** with the use case: *"Monitor mentions of our own brand's
  Page/account and notify our internal team."* (Free; review takes days.)

### 5d. Get IDs + a long-lived token
1. Use the **Graph API Explorer** (in the app) to grant the permissions and generate a
   user token, then exchange it for a **long-lived** token (~60 days).
2. Get the **IG Business Account ID**: Graph Explorer → `me/accounts` → your Page →
   `?fields=instagram_business_account`.
3. Get the **Page ID** and a **Page access token**: `me/accounts`.
4. Put them in `config.json`:
   - `instagram.ig_user_id`, `instagram.access_token`
   - `facebook.page_id`, `facebook.page_access_token`
5. These are already `enabled: true`; the poller uses them the moment they're filled.

> Note: like LinkedIn, these only catch posts/media that **@-tag** the Recykal
> account/Page. Plain-text "Recykal" with no tag won't appear via the official API.

---

## 6. YouTube (free, just an API key)

1. Go to <https://console.cloud.google.com/> → create a project.
2. **APIs & Services → Library** → enable **YouTube Data API v3**.
3. **Credentials → Create credentials → API key**. Copy it.
4. `config.json` → `youtube.api_key` = the key. Already `enabled: true`.
5. Tune `youtube.keywords` (default `["Recykal"]`) and `youtube.lookback_days`.

YouTube has no `@mention`, so this does a **keyword search** of recent public videos
(title + description) for "Recykal". Free within the 10,000-unit/day quota — polling a
couple of keywords every few minutes stays well inside it.

---

## 6b. Content Performance (our own posts) — extra Instagram permission

The **Content Performance** view (`/content`) tracks OUR OWN posts' impressions,
likes, comments, shares + Instagram audience **age** and **location** breakdowns
and **LinkedIn impressions**, refreshed every 24h.

For Instagram post + audience insights, add this permission to the Meta app's
App Review (on top of §5's list):
- **`instagram_manage_insights`**

LinkedIn post impressions/engagement come from the same Community Management API
(share statistics) once the LinkedIn app is live — no extra product needed.

Until those apps are live the view shows sample data. Refresh manually with
`python content.py`, or let the poller refresh it once every 24h.

## 7. X / Twitter (off — paid only)

Left **disabled by choice**. X removed free mention tracking. To turn it on later:
set `twitter.enabled: true`, add a `bearer_token` from an **X API Basic** plan
(~$200/mo), and the adapter uses the v2 recent-search endpoint. No rebuild needed.

---

## What each mention summary contains
- **Kind** — post mention / comment mention / comment on our post / reshare / reaction
- **Who** — name + headline (where the API exposes it) + profile link
- **What** — the full post or comment text
- **Why** — a one-line interpretation + sentiment (when the optional Gemini key is set)
- **When** — timestamp
- **Link** — straight to the post/comment on LinkedIn

## Notes & honest limits
- LinkedIn only exposes activity tied to the **Recykal Page**. A post that names
  "Recykal" as plain text but does **not** @-tag the Page may not appear in the
  notifications feed — that's a LinkedIn limitation, not a bug here. For plain-text
  (untagged) catches you'd need a social-listening SaaS layered on top.
- Member names/headlines sometimes come back as URNs if LinkedIn restricts
  profile access for your token; the summary still links to the profile and post.
