"""
data/news.py — Financial news from RSS feeds and NewsAPI.
"""
from __future__ import annotations
import logging
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from typing import Optional

import feedparser

logger = logging.getLogger(__name__)


def _parse_published(entry) -> Optional[datetime]:
    """Parse published date from a feedparser entry."""
    for attr in ("published", "updated"):
        val = getattr(entry, attr, None)
        if val:
            try:
                dt = parsedate_to_datetime(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except Exception:
                pass
    return None


def fetch_rss_headlines(feeds: list[dict], hours: int = 24) -> list[dict]:
    """
    Fetches articles from RSS feed list within the last `hours`.
    Returns list of: {title, summary, url, source, published_at}
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    articles = []

    for feed_cfg in feeds:
        url = feed_cfg.get("url", "")
        source = feed_cfg.get("name", url)
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries:
                pub = _parse_published(entry)
                if pub is not None and pub < cutoff:
                    continue  # Too old
                articles.append({
                    "title": getattr(entry, "title", ""),
                    "summary": getattr(entry, "summary", "")[:500],
                    "url": getattr(entry, "link", ""),
                    "source": source,
                    "published_at": pub.isoformat() if pub else None,
                })
        except Exception as e:
            logger.warning(f"RSS fetch failed for {source}: {e}")

    return articles


def fetch_newsapi_headlines(api_key: str, keywords: list[str], hours: int = 24) -> list[dict]:
    """
    Fetches top articles from NewsAPI for each keyword.
    Deduplicates by URL. Falls back gracefully if API unavailable.
    """
    if not api_key or api_key == "YOUR_NEWSAPI_KEY":
        logger.info("NewsAPI key not configured, skipping")
        return []

    try:
        from newsapi import NewsApiClient
    except ImportError:
        logger.warning("newsapi-python not installed")
        return []

    articles = []
    seen_urls: set = set()

    try:
        client = NewsApiClient(api_key=api_key)
        from_dt = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")

        for keyword in keywords[:5]:  # Limit to 5 keywords to stay within free tier
            try:
                response = client.get_everything(
                    q=keyword,
                    from_param=from_dt,
                    language="en",
                    sort_by="publishedAt",
                    page_size=5,
                )
                for art in response.get("articles", []):
                    url = art.get("url", "")
                    if url in seen_urls:
                        continue
                    seen_urls.add(url)
                    articles.append({
                        "title": art.get("title", ""),
                        "summary": (art.get("description") or "")[:500],
                        "url": url,
                        "source": art.get("source", {}).get("name", "NewsAPI"),
                        "published_at": art.get("publishedAt"),
                    })
            except Exception as e:
                logger.warning(f"NewsAPI keyword '{keyword}' failed: {e}")

    except Exception as e:
        logger.warning(f"NewsAPI client error: {e}")

    return articles


def get_all_headlines(config: dict) -> list[dict]:
    """
    Combines RSS + NewsAPI results. Deduplicates. Sorts by recency.
    Returns top N articles as defined in config.
    """
    news_cfg = config.get("news", {})
    hours = news_cfg.get("lookback_hours", 24)
    max_articles = news_cfg.get("max_articles_per_run", 20)
    api_key = config.get("api_keys", {}).get("news_api", "")

    rss_articles = fetch_rss_headlines(news_cfg.get("rss_feeds", []), hours=hours)
    api_articles = fetch_newsapi_headlines(api_key, news_cfg.get("newsapi_keywords", []), hours=hours)

    # Merge and deduplicate by URL
    seen_urls: set = set()
    all_articles = []
    for art in rss_articles + api_articles:
        url = art.get("url", "")
        if url and url in seen_urls:
            continue
        seen_urls.add(url)
        all_articles.append(art)

    # Sort by published_at descending
    def sort_key(a):
        pub = a.get("published_at")
        if pub:
            try:
                return datetime.fromisoformat(pub)
            except Exception:
                pass
        return datetime.min.replace(tzinfo=timezone.utc)

    all_articles.sort(key=sort_key, reverse=True)
    return all_articles[:max_articles]
