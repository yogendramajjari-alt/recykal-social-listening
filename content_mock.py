"""Sample own-content performance data so the Content Performance view renders
before the Meta/LinkedIn apps are live. Clearly placeholder."""
from datetime import datetime, timedelta, timezone


def _ts(days_ago, hour):
    d = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return d.replace(hour=hour, minute=0, second=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def mock_posts():
    return [
        {"id": "instagram:ig1", "platform": "instagram",
         "text": "♻️ 1,000,000 kg of plastic recycled this month with our brand partners! #CircularEconomy",
         "posted_at": _ts(1, 11), "permalink": "https://www.instagram.com/p/MockA/",
         "impressions": 48230, "reach": 41200, "likes": 2140, "comments": 86, "shares": 312, "saves": 540},
        {"id": "instagram:ig2", "platform": "instagram",
         "text": "Behind the scenes at a Recykal MRF ♻️ Swipe to see how waste becomes resource.",
         "posted_at": _ts(3, 17), "permalink": "https://www.instagram.com/p/MockB/",
         "impressions": 31770, "reach": 28900, "likes": 1510, "comments": 44, "shares": 190, "saves": 288},
        {"id": "instagram:ig3", "platform": "instagram",
         "text": "EPR made simple — our new explainer is live. Link in bio.",
         "posted_at": _ts(6, 10), "permalink": "https://www.instagram.com/p/MockC/",
         "impressions": 22450, "reach": 20100, "likes": 980, "comments": 31, "shares": 120, "saves": 175},
        {"id": "linkedin:li1", "platform": "linkedin",
         "text": "Recykal crosses a major milestone in plastic EPR fulfilment across 20+ states. Here's what it means for brands.",
         "posted_at": _ts(1, 9), "permalink": "https://www.linkedin.com/feed/update/urn:li:activity:MockL1/",
         "impressions": 67120, "reach": 0, "likes": 1340, "comments": 112, "shares": 240, "saves": 0},
        {"id": "linkedin:li2", "platform": "linkedin",
         "text": "We're hiring across sustainability, tech and operations. Join the circular-economy movement.",
         "posted_at": _ts(4, 14), "permalink": "https://www.linkedin.com/feed/update/urn:li:activity:MockL2/",
         "impressions": 38940, "reach": 0, "likes": 720, "comments": 58, "shares": 96, "saves": 0},
        {"id": "facebook:fb1", "platform": "facebook",
         "text": "Another brand goes 100% EPR-compliant with Recykal. Proud to power India's circular economy.",
         "posted_at": _ts(2, 13), "permalink": "https://www.facebook.com/recykal/posts/MockF1",
         "impressions": 19860, "reach": 17500, "likes": 430, "comments": 22, "shares": 61, "saves": 0},
    ]


def channel_followers():
    # Sample follower counts (LinkedIn 128,675 is the real Recykal Page figure).
    return {"linkedin": 128675, "instagram": 86400, "facebook": 54200}


def mock_audience():
    return {
        ("instagram", "age"): {"18-24": 18, "25-34": 41, "35-44": 24, "45-54": 11, "55-64": 4, "65+": 2},
        ("instagram", "city"): {"Mumbai": 22, "Delhi": 18, "Bengaluru": 14, "Hyderabad": 11,
                                 "Pune": 8, "Chennai": 7, "Kolkata": 5, "Other": 15},
    }
