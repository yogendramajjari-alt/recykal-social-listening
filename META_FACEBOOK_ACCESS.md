# Facebook (Meta) — making Page posts & mentions live

**Goal:** read the Recykal Facebook Page's own posts, impressions, and tagged
mentions into the Social Listening dashboard.

**Current state:** Page followers are live (2,660). Reading *posts* fails with
Meta error #10 because the app needs these at **Advanced Access**:
- `pages_read_engagement`  (read our Page's posts/engagement)
- `read_insights`          (post impressions / reach)
- `pages_read_user_content` (post content + comment mentions / tagged posts)

There are **two ways** to get this. Do Option A first — it's faster and better
for a 24/7 internal tool.

---

## ✅ Option A (recommended): System User token — no public App Review

A **System User** is a non-human account inside Meta Business that owns a
long-lived (non-expiring) token scoped to *your own* assets. This is the correct,
supported way for an internal dashboard to read the company's own Page, and it
usually does **not** require the weeks-long public App Review, because you're
only accessing assets your own Business owns.

**Prerequisite:** the Recykal **Business** must be verified in Meta Business
Settings (Business Settings → Security Center → Business verification). Most
established brand accounts already are.

### Steps (business.facebook.com/settings)
1. **Business Settings → Users → System Users → Add**
   - Name: `Recykal Social Listening`
   - Role: **Admin** (or Employee with the asset assigned below)
2. **Assign assets** to this system user:
   - **Add Assets → Pages →** select **Recykal** → enable **Full control** (or at
     least *Read content* + *Access Page Insights*).
   - **Add Assets → Apps →** select your app (`Recykal Mention Monitor`) → Full control.
   - (Instagram already works, but you can also add the linked IG account here.)
3. **Generate new token** (button on the system user):
   - Select the **app**.
   - Tick these permissions:
     `pages_show_list`, `pages_read_engagement`, `pages_read_user_content`,
     `read_insights`, `business_management`,
     `instagram_basic`, `instagram_manage_insights`, `instagram_manage_comments`
   - **Token expiration: Never** (this is the maintenance win — no 60-day re-auth).
4. **Copy the token** and paste it to me. I'll:
   - set it as both `instagram.access_token` and derive the `facebook.page_access_token`,
   - re-test, and Facebook posts + mentions go live like Instagram.

> If step 3 still blocks `pages_read_engagement`/`read_insights` for the Page,
> the business isn't verified or the asset wasn't assigned — fix those, or fall
> back to Option B.

---

## 🅱 Option B (fallback): public App Review submission

If the system-user route is blocked, submit the app for Advanced Access. I've
written everything the reviewer needs below — paste these into the App Review
form (App Dashboard → App Review → Permissions and Features → request each).

### Permissions to request + justification text (paste per permission)

**`pages_read_engagement`**
> Our internal brand-monitoring dashboard reads the posts and engagement of our
> own company Page (Recykal) to display post performance (likes, comments,
> shares) to our marketing team. We only access the Page we own and administer.
> No end-user data is stored or shared; data is shown only to internal Recykal
> staff on a private dashboard.

**`read_insights`**
> We read Page and post Insights (impressions, reach) for our own Recykal Page to
> show post-performance analytics to our internal social team. Access is limited
> to our own Page's insights; nothing is shared externally.

**`pages_read_user_content`**
> We read user-generated content on our own Page — comments and posts where
> Recykal is tagged/mentioned — so our social team gets real-time alerts when
> someone mentions our brand. Used only for our own Page; content is surfaced to
> internal staff for timely response, not stored or redistributed.

### Reviewer test instructions (paste into "How to test")
> 1. The app is an internal dashboard; it authenticates as an admin of the
>    Recykal Page and reads only that Page's data.
> 2. On the dashboard's Facebook view, the reviewer can see the Page's posts with
>    likes/comments/shares and impressions, and a feed of posts/comments that
>    mention the Page.
> 3. No public or third-party user data is accessed; all data belongs to the
>    Recykal Page the app administers.

### Screencast (required) — what to record (~1–2 min)
1. Show logging into the app/dashboard.
2. Open the Facebook view showing our Page's posts + their metrics.
3. Show the mentions feed updating when the Page is tagged.
4. Narrate that it only reads our own Page and is for internal use.

### Checklist before submitting
- [ ] App has: icon, Privacy Policy URL, category set
- [ ] Business verification complete
- [ ] App in **Live** mode (toggle top of App Dashboard)
- [ ] Screencast recorded and uploaded
- [ ] Each permission has the justification text above
- [ ] Submit → Meta review (typically a few days to ~2 weeks)

---

## What I do once you have access
Paste the system-user token (Option A) or tell me review is approved (Option B),
and I will: wire the token, re-run the Facebook fetch, and Facebook goes live —
real Page posts with likes/comments/shares + impressions, plus tagged mentions
to Slack and the dashboard, exactly like Instagram's 769-post history.
