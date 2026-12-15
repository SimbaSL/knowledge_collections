"""Candidate collectors. Each returns a list of Candidate; failures never stop the run."""
from __future__ import annotations

import datetime as dt
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field

import httpx

from . import llm, papers
from .config import CRITERIA_KEYS, Config, Criteria, Topic

UA = {"User-Agent": "knowledge-collections-bot"}


@dataclass
class Candidate:
    title: str
    url: str
    type: str  # repo | video | post | paper
    source: str
    snippet: str = ""
    topic: str = ""
    meta: dict = field(default_factory=dict)
    # Engagement numbers used by topic criteria: views, likes, comments, stars, points.
    metrics: dict = field(default_factory=dict)
    published: str = ""  # ISO 8601, when known

    def to_dict(self) -> dict:
        return asdict(self)


def passes(c: Candidate, crit: Criteria, now: dt.datetime | None = None) -> bool:
    """Apply a topic's numeric criteria. Metrics a candidate doesn't have are not checked."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if crit.window_hours and c.published:
        try:
            ts = dt.datetime.fromisoformat(c.published.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=dt.timezone.utc)
            if now - ts > dt.timedelta(hours=crit.window_hours):
                return False
        except ValueError:
            pass
    checks = []
    for key in CRITERIA_KEYS:
        threshold = getattr(crit, key)
        metric = key.removeprefix("min_")
        if threshold and c.metrics.get(metric) is not None:
            checks.append(c.metrics[metric] >= threshold)
    if not checks:
        return True
    return any(checks) if crit.match == "any" else all(checks)


def _since(days: float) -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)


def github_repos(query: str, topic: str, days: int, limit: int = 8) -> list[Candidate]:
    headers = dict(UA, Accept="application/vnd.github+json")
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    since = _since(days).date().isoformat()
    out: list[Candidate] = []
    # New repos gaining stars, plus established repos with recent activity.
    for q in (f"{query} created:>{since} stars:>20", f"{query} pushed:>{since} stars:>300"):
        r = httpx.get(
            "https://api.github.com/search/repositories",
            params={"q": q, "sort": "stars", "order": "desc", "per_page": limit},
            headers=headers,
            timeout=30,
        )
        r.raise_for_status()
        for it in r.json().get("items", []):
            out.append(
                Candidate(
                    title=it["full_name"],
                    url=it["html_url"],
                    type="repo",
                    source="github",
                    snippet=(it.get("description") or "")[:400],
                    topic=topic,
                    meta={"stars": it.get("stargazers_count"), "language": it.get("language")},
                    metrics={"stars": it.get("stargazers_count")},
                    published=it.get("pushed_at") or "",
                )
            )
    return out


def hackernews(query: str, topic: str, days: int, limit: int = 8) -> list[Candidate]:
    r = httpx.get(
        "https://hn.algolia.com/api/v1/search",
        params={"query": query, "tags": "story", "hitsPerPage": limit,
                "numericFilters": f"created_at_i>{int(_since(days).timestamp())},points>30"},
        headers=UA,
        timeout=30,
    )
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        url = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
        out.append(Candidate(title=h.get("title") or url, url=url, type=guess_type(url), source="hackernews",
                             topic=topic, meta={"points": h.get("points"),
                                                "hn": f"https://news.ycombinator.com/item?id={h['objectID']}"},
                             metrics={"points": h.get("points"), "comments": h.get("num_comments")},
                             published=h.get("created_at") or ""))
    return out


def arxiv(query: str, topic: str, days: int, limit: int = 8) -> list[Candidate]:
    r = httpx.get(
        "https://export.arxiv.org/api/query",
        params={"search_query": f'all:"{query}"', "sortBy": "submittedDate", "sortOrder": "descending",
                "max_results": limit},
        headers=UA,
        timeout=60,
    )
    r.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    since = _since(days)
    out = []
    for e in ET.fromstring(r.text).findall("a:entry", ns):
        published = dt.datetime.fromisoformat(e.findtext("a:published", "", ns).replace("Z", "+00:00"))
        if published < since:
            continue
        url = e.findtext("a:id", "", ns).replace("http://", "https://")
        out.append(Candidate(title=" ".join(e.findtext("a:title", "", ns).split()), url=url, type="paper",
                             source="arxiv", snippet=" ".join(e.findtext("a:summary", "", ns).split())[:600],
                             topic=topic, published=published.isoformat()))
    return out


def youtube(query: str, topic: str, days: int, limit: int = 6) -> list[Candidate]:
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        return []
    r = httpx.get(
        "https://www.googleapis.com/youtube/v3/search",
        params={"part": "snippet", "q": query, "type": "video", "order": "viewCount", "maxResults": limit,
                "publishedAfter": _since(days).isoformat().replace("+00:00", "Z"), "key": key,
                "relevanceLanguage": "en", "videoDuration": "medium"},
        timeout=30,
    )
    r.raise_for_status()
    items = r.json().get("items", [])
    stats = {}
    if items:
        sr = httpx.get("https://www.googleapis.com/youtube/v3/videos", timeout=30, params={
            "part": "statistics", "id": ",".join(i["id"]["videoId"] for i in items), "key": key})
        if sr.is_success:
            stats = {v["id"]: v.get("statistics", {}) for v in sr.json().get("items", [])}
    out = []
    for it in items:
        vid, sn = it["id"]["videoId"], it["snippet"]
        st = stats.get(vid, {})
        out.append(Candidate(title=sn["title"], url=f"https://www.youtube.com/watch?v={vid}", type="video",
                             source="youtube", snippet=sn.get("description", "")[:400], topic=topic,
                             meta={"channel": sn.get("channelTitle")},
                             metrics={k: int(st[f"{k[:-1]}Count"]) for k in ("views", "likes", "comments")
                                      if st.get(f"{k[:-1]}Count") is not None},
                             published=sn.get("publishedAt", "")))
    return out


def instagram(query: str, topic: str, days: int, limit: int = 50) -> list[Candidate]:
    """Official Instagram Graph API hashtag search (needs a Business/Creator account).

    Returns likes and comments (no views). Limited by Instagram to 30 unique hashtags per 7 days.
    """
    token, user = os.environ.get("IG_ACCESS_TOKEN"), os.environ.get("IG_USER_ID")
    if not (token and user):
        return []
    base = f"https://graph.facebook.com/{os.environ.get('IG_GRAPH_VERSION', 'v23.0')}"
    tag = "".join(ch for ch in query.lower() if ch.isalnum())
    r = httpx.get(f"{base}/ig_hashtag_search", params={"user_id": user, "q": tag, "access_token": token}, timeout=30)
    r.raise_for_status()
    data = r.json().get("data") or []
    if not data:
        return []
    hid = data[0]["id"]
    fields = "id,caption,media_type,permalink,like_count,comments_count,timestamp"
    out, seen = [], set()
    for edge in ("top_media", "recent_media"):
        rr = httpx.get(f"{base}/{hid}/{edge}", timeout=30,
                       params={"user_id": user, "fields": fields, "limit": limit, "access_token": token})
        if not rr.is_success:
            continue
        for m in rr.json().get("data", []):
            if not m.get("permalink") or m["id"] in seen:
                continue
            seen.add(m["id"])
            caption = (m.get("caption") or "").strip()
            out.append(Candidate(
                title=(caption.splitlines()[0][:90] if caption else f"Instagram #{tag} post"),
                url=m["permalink"], type="video" if m.get("media_type") == "VIDEO" else "post",
                source="instagram", snippet=caption[:400], topic=topic,
                metrics={"likes": m.get("like_count"), "comments": m.get("comments_count")},
                published=m.get("timestamp", "")))
    return out


def _feed_time(entry) -> str:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return dt.datetime(*t[:6], tzinfo=dt.timezone.utc).isoformat()
    return ""


def _keyword_hit(text: str, queries: list[str]) -> bool:
    low = text.lower()
    return any(q.lower() in low for q in queries)


def rss(t: Topic, days: int) -> list[Candidate]:
    """Posts from the topic's own RSS/Atom feeds (blogs, lab blogs, news sites, Substack, YouTube channels).

    With `keywords` set, only entries mentioning one of them are kept; a topic made only of feeds
    can leave keywords empty to take everything.
    """
    import feedparser

    since = _since(days)
    out = []
    for url in t.feeds:
        try:
            r = httpx.get(url, headers=UA, timeout=30, follow_redirects=True)
            r.raise_for_status()
        except httpx.HTTPError as e:
            print(f"[warn] feed {url}: {e}", file=sys.stderr)
            continue
        feed = feedparser.parse(r.content)
        site = feed.feed.get("title", "")
        for e in feed.entries[:50]:
            link, published = e.get("link"), _feed_time(e)
            if not link:
                continue
            if published and dt.datetime.fromisoformat(published) < since:
                continue
            summary = re.sub(r"<[^>]+>", " ", e.get("summary", ""))
            if t.keywords and not _keyword_hit(f"{e.get('title', '')} {summary}", t.keywords):
                continue
            out.append(Candidate(title=e.get("title") or link, url=link, type=guess_type(link), source="rss",
                                 snippet=" ".join(summary.split())[:400], topic=t.name,
                                 meta={"site": site} if site else {}, published=published))
    return out


def news(query: str, topic: str, days: int, limit: int = 20) -> list[Candidate]:
    """Industry news via Google News RSS search."""
    import feedparser

    r = httpx.get("https://news.google.com/rss/search", headers=UA, timeout=30, params={
        "q": f"{query} when:{max(1, days)}d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    r.raise_for_status()
    out = []
    for e in feedparser.parse(r.content).entries[:limit]:
        src = (e.get("source") or {}).get("title", "")
        out.append(Candidate(title=e.get("title", ""), url=e.get("link", ""), type="post", source="news",
                             topic=topic, meta={"site": src} if src else {}, published=_feed_time(e)))
    return [c for c in out if c.url]


def x_posts(t: Topic, days: int, limit: int = 50) -> list[Candidate]:
    """X (Twitter) recent search, API v2. Pay-per-use: needs X_BEARER_TOKEN, costs per post read.

    If a post links to an article, the article becomes the candidate (the post is kept in meta).
    """
    token = os.environ.get("X_BEARER_TOKEN")
    if not token:
        return []
    terms = " OR ".join(f'"{k}"' if " " in k else k for k in t.queries)
    query = f"({terms})" + (" (" + " OR ".join(f"from:{a}" for a in t.accounts) + ")" if t.accounts else "")
    query += " -is:retweet -is:reply lang:en"
    r = httpx.get("https://api.x.com/2/tweets/search/recent", timeout=30,
                  headers={"Authorization": f"Bearer {token}"},
                  params={"query": query, "max_results": min(100, max(10, limit)),
                          "start_time": max(_since(days), _since(6.9)).isoformat().replace("+00:00", "Z"),
                          "tweet.fields": "public_metrics,created_at,entities", "expansions": "author_id",
                          "user.fields": "username"})
    r.raise_for_status()
    js = r.json()
    users = {u["id"]: u["username"] for u in (js.get("includes") or {}).get("users", [])}
    out = []
    for tw in js.get("data", []):
        handle = users.get(tw.get("author_id"), "i")
        post_url = f"https://x.com/{handle}/status/{tw['id']}"
        links = [u.get("expanded_url", "") for u in (tw.get("entities") or {}).get("urls", [])]
        links = [u for u in links if u and "x.com/" not in u and "twitter.com/" not in u]
        m = tw.get("public_metrics") or {}
        out.append(Candidate(
            title=f"@{handle}: {tw.get('text', '')[:80]}", url=links[0] if links else post_url,
            type=guess_type(links[0]) if links else "post", source="x", snippet=tw.get("text", "")[:400],
            topic=t.name, meta={"post": post_url, "author": f"@{handle}"},
            metrics={"likes": m.get("like_count"), "reposts": m.get("retweet_count"),
                     "comments": m.get("reply_count"), "views": m.get("impression_count")},
            published=tw.get("created_at", "")))
    return out


def tiktok(query: str, topic: str, days: int, limit: int = 30) -> list[Candidate]:
    """Placeholder until a TikTok data provider is chosen; returns nothing."""
    return []


def web_search(topic: str, queries: list[str], days: int, profile: str, sites: list[str] | None = None
               ) -> list[Candidate]:
    system = "You find high-signal technical resources for a researcher. Answer with a JSON array only, at the end."
    prompt = (
        f"Topic: {topic}\nSearch terms: {', '.join(queries)}\nReader: {profile}\n\n"
        f"Search the web for the most useful blog posts, technical write-ups, talks/videos and websites on this "
        f"topic published in the last {days} days. Prefer primary sources (author blogs, lab blogs, official docs, "
        f"conference talks) over aggregators. Return up to 8 items as a JSON array of objects with keys "
        f'"title", "url", "type" (one of "post", "video", "repo", "paper"), "snippet" (one sentence on why it is useful).'
    )
    out = []
    for d in llm.web_search_json(system, prompt, allowed_domains=sites or None):
        url = str(d.get("url", "")).strip()
        if not url.startswith("http"):
            continue
        typ = d.get("type") if d.get("type") in {"post", "video", "repo", "paper"} else guess_type(url)
        out.append(Candidate(title=str(d.get("title") or url), url=url, type=typ, source="web_search",
                             snippet=str(d.get("snippet", ""))[:400], topic=topic))
    return out


def guess_type(url: str) -> str:
    u = url.lower()
    if "github.com/" in u and len([p for p in u.split("github.com/")[1].split("/") if p]) >= 2:
        return "repo"
    if any(h in u for h in ("youtube.com/watch", "youtu.be/", "youtube.com/shorts", "vimeo.com/", "youtube.com/live")):
        return "video"
    if any(h in u for h in ("arxiv.org/abs", "arxiv.org/pdf", "openreview.net/forum", "aclanthology.org")):
        return "paper"
    return "post"


# Sources searched once per keyword.
FETCHERS = {"github": github_repos, "hackernews": hackernews, "arxiv": arxiv, "hf_papers": papers.hf_daily_papers,
            "youtube": youtube, "news": news, "instagram": instagram, "tiktok": tiktok}
# Sources that read the topic's own settings (feeds, accounts).
TOPIC_FETCHERS = {"rss": rss, "x": x_posts}


def window_days(cfg: Config, t: Topic) -> int:
    if t.criteria.window_hours:
        return max(1, -(-t.criteria.window_hours // 24))
    return cfg.lookback_days


def collect_topic(cfg: Config, t: Topic) -> list[Candidate]:
    """Candidates for one topic from the topic's own sources, filtered by its criteria."""
    days = window_days(cfg, t)
    out: list[Candidate] = []
    for name in t.sources:
        if name in TOPIC_FETCHERS:
            try:
                out.extend(TOPIC_FETCHERS[name](t, days))
            except Exception as e:
                print(f"[warn] {name} failed for {t.name!r}: {e}", file=sys.stderr)
            continue
        fn = FETCHERS.get(name)
        if fn is None:
            continue
        for q in t.queries:
            try:
                out.extend(fn(q, t.name, days))
            except Exception as e:  # one broken source should not kill the run
                print(f"[warn] {name} failed for {q!r}: {e}", file=sys.stderr)
    if "web_search" in t.sources:
        try:
            out.extend(web_search(t.name, t.queries, days, cfg.profile + "\n" + t.ranking, t.sites))
        except Exception as e:
            print(f"[warn] web_search failed for {t.name!r}: {e}", file=sys.stderr)
    kept = [c for c in out if passes(c, t.criteria)]
    kept = papers.filter_by_institution(kept, t.institutions)
    print(f"[{t.name}] {len(out)} candidates, {len(kept)} pass criteria ({t.criteria.describe()})")
    return kept
