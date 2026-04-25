import os
import json
import requests
from datetime import datetime, timezone, timedelta

APIFY_TOKEN = os.environ["APIFY_API_TOKEN"]
ACTOR_ID = "harshmaur~reddit-scraper"

SUBREDDITS = [
    "netsec", "cybersecurity", "sysadmin", "devops", "IAM",
    "aws", "azure", "googlecloud", "softwarearchitecture",
    "programming", "MachineLearning", "artificial",
    "cybersec", "netsecstudents"
]

SEARCH_TERMS = [
    "IAM identity access", "CIAM customer identity", "SSO single sign-on",
    "MFA passwordless passkeys", "ITDR identity threat", "zero trust identity",
    "SailPoint Okta Entra", "CyberArk ForgeRock"
]

DAYS_WINDOW = 4

def within_window(created_at):
    if not created_at:
        return True
    try:
        t = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        return t >= datetime.now(timezone.utc) - timedelta(days=DAYS_WINDOW)
    except:
        return True

def run_actor(payload):
    resp = requests.post(
        f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items",
        json=payload,
        params={"token": APIFY_TOKEN},
        timeout=300
    )
    resp.raise_for_status()
    return resp.json()

def scrape():
    results = []
    for sub in SUBREDDITS:
        try:
            posts = run_actor({
                "startUrls": [{"url": f"https://www.reddit.com/r/{sub}/new/"}],
                "maxPostCount": 25,
                "maxCommentsPerPost": 0,
                "searchComments": False,
                "includeNSFW": False,
                "proxy": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]}
            })
            count = 0
            for post in posts:
                if post.get("dataType") != "post":
                    continue
                if not within_window(post.get("createdAt", "")):
                    continue
                results.append({
                    "subreddit": sub,
                    "source": "subreddit_feed",
                    "title": post.get("title", ""),
                    "url": post.get("postUrl", ""),
                    "score": post.get("upVotes", 0),
                    "created_at": post.get("createdAt", ""),
                    "body": post.get("body", "")[:500],
                    "num_comments": post.get("commentsCount", 0),
                })
                count += 1
            print(f"✅ r/{sub}: {count} posts")
        except Exception as e:
            print(f"❌ r/{sub}: {e}")
    for term in SEARCH_TERMS:
        try:
            posts = run_actor({
                "searchTerms": [term],
                "searchSort": "new",
                "searchTime": "week",
                "maxPostCount": 15,
                "maxCommentsPerPost": 0,
                "searchComments": False,
                "includeNSFW": False,
                "proxy": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]}
            })
            count = 0
            for post in posts:
                if post.get("dataType") != "post":
                    continue
                results.append({
                    "subreddit": post.get("parsedCommunityName", "unknown"),
                    "source": f"keyword:{term}",
                    "title": post.get("title", ""),
                    "url": post.get("postUrl", ""),
                    "score": post.get("upVotes", 0),
                    "created_at": post.get("createdAt", ""),
                    "body": post.get("body", "")[:500],
                    "num_comments": post.get("commentsCount", 0),
                })
                count += 1
            print(f"✅ keyword '{term}': {count} posts")
        except Exception as e:
            print(f"❌ keyword '{term}': {e}")
    out_path = os.path.expanduser("~/my_marketing_team/workspace/steve/reddit_raw.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\n📦 Total posts collected: {len(results)}")
    print(f"📁 Saved to: {out_path}")

if __name__ == "__main__":
    scrape()
