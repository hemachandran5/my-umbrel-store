#!/usr/bin/env python3
"""Zero-LLM-token daily topic scraper for GitHub Trending + Hacker News."""

import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/app/data"))
TOPICS_FILE = DATA_DIR / "topics" / "today.json"
USER_AGENT = "Mozilla/5.0 (compatible; ShortsStudioBot/1.0)"


def fetch_url(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def scrape_github_trending(limit: int = 7) -> list[dict]:
    topics = []
    try:
        html = fetch_url("https://github.com/trending?since=daily")
        articles = re.findall(r'<article class="Box-row">(.*?)</article>', html, re.S)
        for art in articles:
            repo_match = re.search(r'<h2[^>]*>.*?href="(/[^"]+)"', art, re.S)
            if not repo_match:
                continue
            repo_path = repo_match.group(1).strip()
            name = repo_path.lstrip("/")
            desc_match = re.search(r'<p class="col-9[^"]*">(.*?)</p>', art, re.S)
            desc = unescape(re.sub(r"<[^>]+>", "", desc_match.group(1))).strip() if desc_match else "Trending GitHub repository"
            stars_match = re.search(r"([\d,]+)\s+stars today", art)
            stars_today = stars_match.group(1) if stars_match else "Trending"
            lang_match = re.search(r'itemprop="programmingLanguage">([^<]+)<', art)
            lang = lang_match.group(1).strip() if lang_match else "Code"

            topics.append({
                "id": re.sub(r"[^a-zA-Z0-9_-]", "-", name.lower()),
                "source": "GitHub Trending",
                "title": name,
                "url": f"https://github.com{repo_path}",
                "description": desc,
                "meta": f"{lang} • {stars_today} stars today",
            })
            if len(topics) >= limit:
                break
    except Exception as exc:
        print(f"[fetch_topics] GitHub Trending error: {exc}")
    return topics


def scrape_hacker_news(limit: int = 5) -> list[dict]:
    topics = []
    keywords = ("ai", "agent", "llm", "rust", "open source", "github", "cli", "mcp", "model", "show hn")
    try:
        ids = json.loads(fetch_url("https://hacker-news.firebaseio.com/v0/topstories.json"))[:45]
        for item_id in ids:
            item = json.loads(fetch_url(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json"))
            title = item.get("title", "")
            url = item.get("url", f"https://news.ycombinator.com/item?id={item_id}")
            if not any(k in title.lower() for k in keywords):
                continue
            topics.append({
                "id": f"hn-{item_id}",
                "source": "Hacker News",
                "title": title,
                "url": url,
                "description": f"Score {item.get('score', 0)} • {item.get('descendants', 0)} comments on HN",
                "meta": f"HN Top • {item.get('score', 0)} pts",
            })
            if len(topics) >= limit:
                break
    except Exception as exc:
        print(f"[fetch_topics] Hacker News error: {exc}")
    return topics


def main() -> None:
    TOPICS_FILE.parent.mkdir(parents=True, exist_ok=True)
    combined = (scrape_github_trending(7) + scrape_hacker_news(5))[:10]
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(combined),
        "topics": combined,
    }
    TOPICS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[fetch_topics] Saved {len(combined)} topics to {TOPICS_FILE}")


if __name__ == "__main__":
    main()
