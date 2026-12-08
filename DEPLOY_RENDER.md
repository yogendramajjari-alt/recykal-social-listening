# Deploy Recykal Social Listening on Render

The code is **already deploy-ready and committed** (git repo initialised, secrets excluded via `.gitignore`, `render.yaml` + `Procfile` in place, app binds `$PORT`, secrets read from env vars, poller runs inside the web process). Two steps remain — both need **your** logins, so they can't be automated from here.

---

## Step 1 — Push to a PRIVATE GitHub repo

> Keep it **private** — this is internal Recykal code.

**Option A — with GitHub CLI** (if you install it: `winget install GitHub.cli`, then `gh auth login`):
```powershell
gh repo create recykal-social-listening --private --source . --remote origin --push
```

**Option B — manual:** create an empty **private** repo at github.com named `recykal-social-listening` (no README), then:
```powershell
git remote add origin https://github.com/<your-org-or-user>/recykal-social-listening.git
git branch -M main
git push -u origin main
```

---

## Step 2 — Create the Render service

1. Go to **dashboard.render.com → New → Blueprint**.
2. Connect the GitHub repo you just pushed. Render reads **`render.yaml`** automatically (web service + 1 GB persistent disk).
3. When prompted, **set these secret environment variables** (copy each value from your local `config.json` — I won't print tokens here):

   | Render env var | Copy from `config.json` → |
   |----------------|---------------------------|
   | `SLACK_WEBHOOK_URL` | `slack.webhook_url` |
   | `SLACK_URGENT_WEBHOOK` | `slack.urgent_webhook` (if set) |
   | `SLACK_LEADS_WEBHOOK` | `slack.leads_webhook` (if set) |
   | `IG_ACCESS_TOKEN` | `instagram.access_token` |
   | `FB_PAGE_TOKEN` | `facebook.page_access_token` |
   | `YOUTUBE_API_KEY` | `youtube.api_key` |
   | `GEMINI_API_KEY` | `ai.gemini_api_key` |
   | `LINKEDIN_ACCESS_TOKEN` | `linkedin.access_token` (optional — blank for now) |

   (`DATA_DIR=/var/data` and `RUN_POLLER=1` are already set in `render.yaml`.)
4. Click **Apply / Create**. First build takes ~3–5 min.
5. Your shareable link will be **`https://recykal-social-listening.onrender.com`** (or the name Render assigns). Share that with the team.

---

## What to expect on the hosted version

- **Starts empty, then fills in.** The hosted app has its own database on the persistent disk. On first run the poller + content refresh rebuild the data from the live APIs (needs the env tokens above). It won't carry over the laptop's existing `mentions.db` unless you copy it onto the disk.
- **Plan / cost:**
  - `render.yaml` uses the **Starter** plan (~\$7/mo) so it stays awake 24/7 — needed for continuous listening. The **1 GB disk** is ~\$0.25/mo.
  - To trial for free, change `plan: starter` → `plan: free` in `render.yaml` (it sleeps after 15 min idle, so the poller pauses when no one's using it).
- **Facebook & LinkedIn** stay limited exactly as locally until their tokens/permissions are sorted (see `TEAM_HANDOVER.md`).
- **Secrets are safe:** `config.json` is git-ignored and never leaves your machine; the hosted app uses the env vars only.

---

## If you want me to drive it further

I can take it the rest of the way **once auth exists on this machine**:
- Install + login GitHub CLI (`gh auth login`) → I'll create the repo and push for you.
- Then either connect the repo in the Render dashboard yourself (2 min), or give me a **Render API key** (as an env var) and I'll create the service via the Render API — you'd still paste the secret env values in Render's UI.
