# Free hosting — GitHub Actions + GitHub Pages

This publishes a **public, auto-updating numbers dashboard** (followers, mentions,
sentiment) for free. No server, no credit card, no keep-alive pinger.

- **GitHub Actions** runs `build_static.py` on a schedule → fetches the live numbers.
- It writes `docs/index.html` + `docs/data.json` and keeps a daily follower trend in `docs/history.json`.
- **GitHub Pages** serves `docs/` at a public link.

> Read-only by design. The interactive case tools (AI draft replies, assign/accept,
> SLA, response bank, lead routing) need the running app — keep those on the laptop
> version (or deploy the full app to Fly.io / Render later). This page is the shareable
> **numbers** view.

---

## One-time setup (≈10 minutes)

### 1. Push the repo to GitHub
The remote is already set to `yogendramajjari-alt/recykal-social-listening`.
```powershell
git add .
git commit -m "Add GitHub Pages snapshot (Actions + build_static.py)"
git push -u origin main
```

### 2. Add the API keys as repo Secrets
GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**.
Add each (names must match exactly):

| Secret name | Value |
|---|---|
| `YOUTUBE_API_KEY` | your YouTube Data API key |
| `IG_ACCESS_TOKEN` | Instagram Graph token |
| `FB_PAGE_TOKEN` | Facebook Page token |
| `GEMINI_API_KEY` | Gemini key (for sentiment on the feed) |
| `LINKEDIN_ACCESS_TOKEN` | optional, once connected |

Secrets are encrypted and never appear in the repo or the page.

### 3. Turn on Pages
GitHub repo → **Settings → Pages → Build and deployment → Source: “GitHub Actions”**.

### 4. Run it once
**Actions** tab → **Build social-listening snapshot** → **Run workflow**.
After it finishes, your dashboard is live at:

```
https://yogendramajjari-alt.github.io/recykal-social-listening/
```

---

## After setup
- It refreshes automatically **twice a day** (≈09:00 and 15:00 IST) — edit the `cron`
  lines in `.github/workflows/snapshot.yml` to change the cadence.
- Run **Run workflow** anytime for an instant refresh.
- The follower trend sparkline grows one point per day (`docs/history.json`).

## Notes / limits
- Public repo → unlimited Actions minutes. Private repo → 2,000 min/month free
  (each run ≈2–3 min, so twice-daily ≈180 min/month — well within).
- If a platform token expires, that number shows `—` until refreshed; the page still builds.
- To preview locally: `python build_static.py` then open `docs/index.html`.
