"""Paper sources and the institution filter."""
from __future__ import annotations

import datetime as dt
import html as htmllib
import re
import sys

import httpx

UA = {"User-Agent": "knowledge-collections-bot"}


def hf_daily_papers(query: str, topic: str, days: int, limit: int = 100):
    """Hugging Face Daily Papers: papers the community is upvoting ("hot" papers).

    `query` filters titles/abstracts by keyword (case-insensitive, any word of it).
    Upvotes are exposed as the `likes` metric so topic criteria like min_likes apply.
    """
    from .sources import Candidate

    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
    out, seen = [], set()
    today = dt.datetime.now(dt.timezone.utc).date()
    for back in range(max(1, days)):
        day = (today - dt.timedelta(days=back)).isoformat()
        try:
            r = httpx.get("https://huggingface.co/api/daily_papers", params={"date": day, "limit": limit},
                          headers=UA, timeout=30)
            r.raise_for_status()
        except httpx.HTTPError as e:
            print(f"[warn] hf_papers {day}: {e}", file=sys.stderr)
            continue
        for entry in r.json():
            p = entry.get("paper") or {}
            pid = p.get("id")
            if not pid or pid in seen:
                continue
            text = f"{p.get('title', '')} {p.get('summary', '')}".lower()
            if words and not any(w in text for w in words):
                continue
            seen.add(pid)
            org = (p.get("organization") or entry.get("organization") or {})
            org_name = org.get("fullname") or org.get("name") or "" if isinstance(org, dict) else str(org)
            out.append(Candidate(
                title=" ".join((p.get("title") or entry.get("title") or pid).split()),
                url=f"https://arxiv.org/abs/{pid}", type="paper", source="hf_papers",
                snippet=" ".join((p.get("summary") or "").split())[:600], topic=topic,
                meta={"organization": org_name} if org_name else {},
                metrics={"likes": p.get("upvotes")},
                published=p.get("publishedAt") or entry.get("publishedAt") or ""))
    return out


def arxiv_id(url: str) -> str | None:
    m = re.search(r"arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5})", url)
    return m.group(1) if m else None


def affiliations(url: str) -> str:
    """Author/affiliation text from the arXiv HTML version of a paper ('' when unavailable)."""
    aid = arxiv_id(url)
    if not aid:
        return ""
    try:
        r = httpx.get(f"https://arxiv.org/html/{aid}", headers=UA, timeout=30, follow_redirects=True)
        if not r.is_success:
            return ""
    except httpx.HTTPError:
        return ""
    page = r.text
    start = page.find("ltx_authors")
    if start < 0:
        return ""
    end = page.find("ltx_abstract", start)
    block = page[start: end if end > 0 else start + 20000]
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", block)).split())


def match_institution(text: str, institutions: list[str]) -> str | None:
    low = text.lower()
    for inst in institutions:
        if re.search(rf"(?<![a-z0-9]){re.escape(inst.lower())}(?![a-z0-9])", low):
            return inst
    return None


def filter_by_institution(cands: list, institutions: list[str]) -> list:
    """Keep paper candidates with an author from an allowed institution. Non-papers pass through."""
    if not institutions:
        return cands
    kept = []
    for c in cands:
        if c.type != "paper":
            kept.append(c)
            continue
        hit = match_institution(c.meta.get("organization", ""), institutions) or \
            match_institution(affiliations(c.url), institutions)
        if hit:
            c.meta["institution"] = hit
            kept.append(c)
    return kept
