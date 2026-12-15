"""Candidate collectors. Each returns a list of Candidate; failures never stop the run."""
from __future__ import annotations

import datetime as dt
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field

import httpx

from . import llm
from .config import Config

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

    def to_dict(self) -> dict:
        return asdict(self)


def _since(days: int) -> dt.datetime:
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
                    meta={"stars": it.get("stargazers_count"), "language": it.get("language"),
                          "pushed_at": it.get("pushed_at")},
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
                                                "hn": f"https://news.ycombinator.com/item?id={h['objectID']}"}))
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
                             topic=topic))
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
    out = []
    for it in r.json().get("items", []):
        vid, sn = it["id"]["videoId"], it["snippet"]
        out.append(Candidate(title=sn["title"], url=f"https://www.youtube.com/watch?v={vid}", type="video",
                             source="youtube", snippet=sn.get("description", "")[:400], topic=topic,
                             meta={"channel": sn.get("channelTitle")}))
    return out


def web_search(topic: str, queries: list[str], days: int, profile: str) -> list[Candidate]:
    system = "You find high-signal technical resources for a researcher. Answer with a JSON array only, at the end."
    prompt = (
        f"Topic: {topic}\nSearch terms: {', '.join(queries)}\nReader: {profile}\n\n"
        f"Search the web for the most useful blog posts, technical write-ups, talks/videos and websites on this "
        f"topic published in the last {days} days. Prefer primary sources (author blogs, lab blogs, official docs, "
        f"conference talks) over aggregators. Return up to 8 items as a JSON array of objects with keys "
        f'"title", "url", "type" (one of "post", "video", "repo", "paper"), "snippet" (one sentence on why it is useful).'
    )
    out = []
    for d in llm.web_search_json(system, prompt):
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


def collect(cfg: Config) -> list[Candidate]:
    days = cfg.lookback_days
    fetchers = {"github": github_repos, "hackernews": hackernews, "arxiv": arxiv, "youtube": youtube}
    out: list[Candidate] = []
    for t in cfg.topics:
        for name, fn in fetchers.items():
            if not cfg.sources.get(name, True):
                continue
            for q in t.queries:
                try:
                    out.extend(fn(q, t.name, days))
                except Exception as e:  # one broken source should not kill the run
                    print(f"[warn] {name} failed for {q!r}: {e}", file=sys.stderr)
        if cfg.sources.get("web_search", True):
            try:
                out.extend(web_search(t.name, t.queries, days, cfg.profile))
            except Exception as e:
                print(f"[warn] web_search failed for {t.name!r}: {e}", file=sys.stderr)
    return out
