# LinkedIn Community Management API — how to enable it

Hand this to whoever controls the LinkedIn **developer app** / **Recykal Page admin**.
Goal: enable the **Community Management API** so our Social Listening tool can read
mentions of the Recykal company Page.

**Already done on our side:** developer app created, Client ID + Secret, and the app
is tied to the Recykal Page (org ID **13741809**). We only need the product enabled,
then one OAuth approval.

---

## If "Community Management API" shows DISABLED / greyed out — do these in order

### 1. Verify the app against the Recykal Page  ← usually the real fix
Org products stay **disabled until the app is verified** by a Page admin.
1. Go to <https://www.linkedin.com/developers/apps> → open the app (**Recykal Mention Monitor**)
2. **Settings** tab → find **"Verify"** (under the associated LinkedIn Page)
3. Click **Generate URL** → open that URL as a **Super admin of the Recykal Page** → **Verify**
4. Back on the app, the Page should now show **Verified** ✅

### 2. Request the Community Management API product
1. App → **Products** tab
2. On **Community Management API**, click **Request access** (it usually un-greys after step 1)
3. Also add **Sign In with LinkedIn using OpenID Connect** (needed for the login step)
4. Fill the use-case: *"Internal tool to monitor mentions of our own company Page
   (Recykal) and notify our social team. Reads only our own organization's data."*

### 3. If it's STILL unavailable after verifying
Then LinkedIn is gating it at the account level. Options:
- **Apply to the LinkedIn Developer Program / Marketing Developer Platform**
  (the formal route for Community Management access) — reviewed by LinkedIn.
- **Contact LinkedIn Developer Support** from the app page and request the
  Community Management API for first-party (own-Page) brand monitoring.
- Confirm the **Business is verified** and an **ad account** is associated if asked.

---

## The permission (scope) we need
Once the product is enabled, the app needs this OAuth scope (granted at the approval step):
- **`r_organization_social`**  — read the organization's posts, comments and mention notifications

(We request it automatically; the Page admin just clicks **Allow** once.)

## What happens after it's enabled — our side (2 minutes)
1. You tell us it shows **Approved/Added** on the Products tab.
2. We add the redirect URL `http://localhost:8000/callback` (app → Auth tab).
3. We run our `get_token.py`, you click **Allow** as the Page admin → token saved.
4. We flip LinkedIn to live — mentions flow to Slack + the dashboard, same as
   Instagram/YouTube/Facebook. (One config flag; no rebuild.)

## Tiers (FYI)
- **Development tier** of the Community Management API is usually enough to read our
  **own** organization's data — that's all we need. Standard/Advanced tier (higher
  limits) needs more review but isn't required for this use case.

---

### Summary for the admin
> Please (1) **verify our developer app against the Recykal Page** (Settings → Verify,
> click the URL as Page Super admin), then (2) **request the Community Management API**
> product on the Products tab. That enables it for our own Page. We handle the rest.
