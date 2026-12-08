"""Per-source sample mentions so the whole pipeline (dashboard + Slack) works
before any live API tokens exist. Shapes mirror what each source adapter returns.
Clearly fake — names, handles and links are placeholders."""
from datetime import datetime, timedelta, timezone


def _ts(mins_ago):
    return (datetime.now(timezone.utc) - timedelta(minutes=mins_ago)).strftime("%Y-%m-%d %H:%M UTC")


_SAMPLES = {
    "linkedin": [
        {
            "id": "mock-li-001", "source": "linkedin", "action": "SHARE_MENTION",
            "actor_name": "Ananya Rao",
            "actor_headline": "Sustainability Lead at GreenLeaf FMCG",
            "actor_url": "https://www.linkedin.com/in/example-ananya/",
            "text": ("Huge shoutout to @Recykal for helping us close the loop on our "
                     "multilayer plastic waste. Hit 100% EPR compliance this quarter "
                     "thanks to their marketplace. #EPR #Sustainability"),
            "permalink": "https://www.linkedin.com/feed/update/urn:li:activity:mockli001/",
            "occurred_at": _ts(4),
        },
        {
            "id": "mock-li-002", "source": "linkedin", "action": "COMMENT_MENTION",
            "actor_name": "Vikram Shetty",
            "actor_headline": "Procurement Head, Steel & Metals",
            "actor_url": "https://www.linkedin.com/in/example-vikram/",
            "text": ("For scrap aggregation at scale you should talk to the @Recykal team "
                     "— we moved 400 tonnes through their Open Marketplace last month."),
            "permalink": "https://www.linkedin.com/feed/update/urn:li:activity:mockli002/",
            "occurred_at": _ts(22),
        },
    ],
    "instagram": [
        {
            "id": "mock-ig-001", "source": "instagram", "action": "TAG",
            "actor_name": "greenearth.collective",
            "actor_url": "https://www.instagram.com/greenearth.collective/",
            "text": ("Proud to partner with @recykal on our zero-waste campaign ♻️ "
                     "Swipe to see how much plastic we diverted this month!"),
            "permalink": "https://www.instagram.com/p/MockIG001/",
            "occurred_at": _ts(11),
        },
    ],
    "facebook": [
        {
            "id": "mock-fb-001", "source": "facebook", "action": "TAG",
            "actor_name": "Hyderabad Climate Forum",
            "actor_url": "https://www.facebook.com/example-hcf",
            "text": ("Great session today featuring Recykal on building circular supply "
                     "chains for India's recycling sector. Thanks for presenting!"),
            "permalink": "https://www.facebook.com/example-hcf/posts/mockfb001",
            "occurred_at": _ts(40),
        },
    ],
    "youtube": [
        {
            "id": "mock-yt-001", "source": "youtube", "action": "VIDEO_MENTION",
            "actor_name": "Startup India Stories",
            "actor_url": "https://www.youtube.com/channel/MockChannel01",
            "text": ("How Recykal is digitising India's waste economy | Founder interview\n\n"
                     "In this episode we sit down to discuss EPR, the circular economy, and "
                     "how Recykal connects recyclers, brands and aggregators at scale."),
            "permalink": "https://www.youtube.com/watch?v=MockYT001",
            "occurred_at": _ts(75),
        },
    ],
    # X/Twitter is disabled by default; a sample is kept so you can preview the
    # format if you ever enable it.
    "twitter": [
        {
            "id": "mock-tw-001", "source": "twitter", "action": "TWEET_MENTION",
            "actor_name": "Circular Economy India",
            "actor_url": "https://x.com/example_cei",
            "text": ("Impressed by what @recykal is doing for plastic EPR compliance in "
                     "India. The marketplace model just works. 👏 #CircularEconomy"),
            "permalink": "https://x.com/example_cei/status/mocktw001",
            "occurred_at": _ts(130),
        },
    ],
}


def sample_for(source):
    """Return sample raw mentions for one source (used when mock_mode is on)."""
    return list(_SAMPLES.get(source, []))


def sample_notifications():
    """Flat list across sources — used by --test-delivery."""
    out = []
    for items in _SAMPLES.values():
        out.extend(items)
    return out
