"""Turn an approved URL into a note: fork + reference note, video note, or post/paper note."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from typing import Literal

from pydantic import BaseModel, Field

from . import gh, llm, store
from .config import PERSPECTIVES, ROOT
from .sources import guess_type

UA = {"User-Agent": "Mozilla/5.0 (knowledge-collections-bot)"}
# Very long sources are sent in full up to this size; beyond it the note says what was left out.
MAX_SOURCE_CHARS = 300_000


@dataclass
class Item:
    url: str
    type: str = ""
    title: str = ""
    why: str = ""  # reason from the daily pick, or from /add
    tags: list[str] = field(default_factory=list)
    source: str = "manual"
    perspectives: list[str] = field(default_factory=list)  # from the topic; Claude adds more if they fit
    snippet: str = ""  # text known from discovery (e.g. an X post); used when the page can't be fetched


# ---------- schemas Claude fills in ----------

class RepoNote(BaseModel):
    summary_line: str = Field(description="One line (<= 120 chars) for INDEX.md")
    what_it_does: str = Field(description="2-4 sentences")
    why_saved: str = Field(description="Why this is worth keeping for the reader, 1-3 sentences")
    useful_parts: list[str] = Field(description="Specific files/dirs/modules worth reading or reusing, each as 'path: why'")
    how_to_use: str = Field(description="Short install/usage pointers grounded in the README, markdown allowed")
    caveats: list[str] = Field(description="License, maturity, maintenance or quality caveats")
    tags: list[str] = Field(description="3-6 short lowercase kebab-case tags")
    perspectives: list[Literal["eating", "sleeping", "exercise", "social", "learning"]] = Field(
        description="Which of the five life perspectives this item helps with (one or more)")


class ContentNote(BaseModel):
    summary_line: str = Field(description="One line (<= 120 chars) for INDEX.md")
    summary: str = Field(description="One paragraph summary")
    key_takeaways: list[str] = Field(description="5-10 concrete takeaways")
    for_claude_code: str = Field(
        description="Markdown guidance a coding agent can apply directly: patterns, recipes, commands, "
                    "code snippets, pitfalls, and when to use them. Empty string if nothing is actionable."
    )
    tags: list[str] = Field(description="3-6 short lowercase kebab-case tags")
    perspectives: list[Literal["eating", "sleeping", "exercise", "social", "learning"]] = Field(
        description="Which of the five life perspectives this item helps with (one or more)")


SYSTEM = (
    "You write concise, accurate notes for Better Human Knowledge, a community knowledge base about living "
    "better across five perspectives: eating, sleeping, exercise, social life and learning (learning includes "
    "AI and technical research). "
    "Only state what the source supports. Prefer specifics (numbers, file paths, API names) over generalities."
)


# ---------- helpers ----------

def _merge_tags(*groups: list[str]) -> list[str]:
    out: list[str] = []
    for g in groups:
        for t in g or []:
            t = re.sub(r"[^a-z0-9-]+", "-", t.lower()).strip("-")
            if t and t not in out:
                out.append(t)
    return out[:8]


def _perspectives(item: Item, n) -> list[str]:
    out = [p for p in [*item.perspectives, *getattr(n, "perspectives", [])] if p in PERSPECTIVES]
    return list(dict.fromkeys(out)) or ["learning"]


def _clip(text: str) -> tuple[str, bool]:
    return (text, False) if len(text) <= MAX_SOURCE_CHARS else (text[:MAX_SOURCE_CHARS], True)


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {x}" for x in items) or "- (none)"


# ---------- repos ----------

def process_repo(item: Item) -> Path:
    owner, name = urlsplit(item.url).path.strip("/").split("/")[:2]
    info = gh.repo_info(owner, name)
    readme = gh.readme(owner, name)
    files = gh.tree(owner, name, info.get("default_branch", "main"))
    try:
        fork_url = gh.fork(owner, name)
    except httpx.HTTPError as e:
        print(f"[warn] fork failed for {owner}/{name}: {e}", file=sys.stderr)
        fork_url = ""
    readme_text, clipped = _clip(readme)
    prompt = (
        f"Repository: {info['full_name']} ({info['html_url']})\n"
        f"Description: {info.get('description')}\nStars: {info.get('stargazers_count')} | "
        f"Language: {info.get('language')} | License: {(info.get('license') or {}).get('spdx_id')} | "
        f"Last push: {info.get('pushed_at')}\n"
        f"Reader's reason for saving (may be empty): {item.why}\n\n"
        f"File tree (truncated):\n" + "\n".join(files) + f"\n\nREADME{' (truncated)' if clipped else ''}:\n{readme_text}"
        "\n\nWrite a reference note. Do not copy the code; point to the parts worth reading or reusing."
    )
    n = llm.structured(SYSTEM, prompt, RepoNote)
    date = store.today()
    fm = {
        "title": info["full_name"],
        "url": info["html_url"],
        "type": "repo",
        "tags": _merge_tags(item.tags, n.tags),
        "perspectives": _perspectives(item, n),
        "date": date,
        "source": item.source,
        "fork": fork_url,
        "stars": info.get("stargazers_count"),
        "language": info.get("language"),
        "license": (info.get("license") or {}).get("spdx_id"),
        "summary_line": n.summary_line,
    }
    body = f"""# {info['full_name']}

**Link:** {info['html_url']}{f"  ·  **Fork:** {fork_url}" if fork_url else ""}

## What it does
{n.what_it_does}

## Why I saved it
{item.why or n.why_saved}

## Useful parts
{_bullets(n.useful_parts)}

## How to use
{n.how_to_use}

## Caveats
{_bullets(n.caveats)}
"""
    return store.write_note(fm, body, store.note_path("repo", name, date))


# ---------- videos ----------

def youtube_id(url: str) -> str | None:
    u = urlsplit(url)
    host = u.netloc.lower()
    if "youtu.be" in host:
        return u.path.strip("/").split("/")[0] or None
    if "youtube.com" in host:
        if u.path == "/watch":
            return (parse_qs(u.query).get("v") or [None])[0]
        m = re.match(r"^/(shorts|live|embed)/([^/?#]+)", u.path)
        return m.group(2) if m else None
    return None


def youtube_transcript(video_id: str) -> str:
    from youtube_transcript_api import YouTubeTranscriptApi

    api = YouTubeTranscriptApi()
    try:
        fetched = api.fetch(video_id, languages=("en", "en-US", "en-GB"))
    except Exception:
        # Fall back to whatever language exists (auto-generated included).
        tl = api.list(video_id)
        fetched = next(iter(tl)).fetch()
    lines = []
    for s in fetched:
        mm, ss = divmod(int(s.start), 60)
        lines.append(f"[{mm:02d}:{ss:02d}] {s.text.strip()}")
    return "\n".join(lines)


def video_meta(url: str) -> dict:
    try:
        r = httpx.get("https://www.youtube.com/oembed", params={"url": url, "format": "json"}, headers=UA, timeout=30)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError:
        return {}


def process_video(item: Item) -> Path:
    vid = youtube_id(item.url)
    meta = video_meta(item.url) if vid else {}
    title = meta.get("title") or item.title or item.url
    transcript, err = "", ""
    if vid:
        try:
            transcript = youtube_transcript(vid)
        except Exception as e:  # blocked IPs, disabled captions, etc.
            err = f"{type(e).__name__}"
            print(f"[warn] no transcript for {item.url}: {e}", file=sys.stderr)
    page_text = "" if transcript else fetch_text(item.url)[1]
    material, clipped = _clip(transcript or page_text)
    prompt = (
        f"Video: {title}\nChannel: {meta.get('author_name', '')}\nURL: {item.url}\n"
        f"Reader's reason for saving (may be empty): {item.why}\n\n"
        + (f"Transcript{' (truncated)' if clipped else ''}:\n{material}" if transcript
           else f"No transcript was available. Page text:\n{material}\n\nOnly summarise what this text supports.")
    )
    n = llm.structured(SYSTEM, prompt, ContentNote)
    date = store.today()
    fm = {
        "title": title,
        "url": item.url,
        "type": "video",
        "tags": _merge_tags(item.tags, n.tags),
        "perspectives": _perspectives(item, n),
        "date": date,
        "source": item.source,
        "channel": meta.get("author_name", ""),
        "transcript": bool(transcript),
        "summary_line": n.summary_line,
    }
    transcript_md = (
        f"<details><summary>Full transcript</summary>\n\n```text\n{transcript}\n```\n\n</details>"
        if transcript else f"_Transcript not available ({err or 'not a YouTube link'}). "
                           "Run `python -m kcbot add <url>` locally to retry._"
    )
    body = f"""# {title}

**Link:** {item.url}{f"  ·  **Channel:** {meta['author_name']}" if meta.get('author_name') else ""}

## Summary
{n.summary}

## Key takeaways
{_bullets(n.key_takeaways)}

## For Claude Code
{n.for_claude_code or "_Nothing directly actionable._"}

{f"## Why I saved it{chr(10)}{item.why}{chr(10)}" if item.why else ""}
## Transcript
{transcript_md}
"""
    return store.write_note(fm, body, store.note_path("video", title, date))


# ---------- posts and papers ----------

def fetch_text(url: str) -> tuple[str, str]:
    """Return (title, main text as markdown) for a web page."""
    import trafilatura

    if "arxiv.org/pdf/" in url:
        url = url.replace("/pdf/", "/abs/").removesuffix(".pdf")
    if re.match(r"https?://(www\.)?(x|twitter)\.com/[^/]+/status/", url):
        return x_post_text(url)
    try:
        r = httpx.get(url, headers=UA, timeout=60, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as e:
        print(f"[warn] fetch failed for {url}: {e}", file=sys.stderr)
        return "", ""
    html = r.text
    text = trafilatura.extract(html, output_format="markdown", include_links=True, include_tables=True,
                               favor_recall=True) or ""
    meta = trafilatura.extract_metadata(html)
    return (meta.title if meta and meta.title else ""), text


def x_post_text(url: str) -> tuple[str, str]:
    """Text of a public X post via the free oEmbed endpoint (x.com pages need JavaScript)."""
    try:
        r = httpx.get("https://publish.twitter.com/oembed", params={"url": url, "omit_script": "1"},
                      headers=UA, timeout=30)
        r.raise_for_status()
        js = r.json()
    except (httpx.HTTPError, ValueError):
        return "", ""
    text = " ".join(re.sub(r"<[^>]+>", " ", js.get("html", "")).split())
    return f"{js.get('author_name', 'X')} on X", text


def process_post(item: Item) -> Path:
    title, text = fetch_text(item.url)
    text = text or item.snippet
    title = title or item.title or item.url
    material, clipped = _clip(text)
    prompt = (
        f"{'Paper' if item.type == 'paper' else 'Article'}: {title}\nURL: {item.url}\n"
        f"Reader's reason for saving (may be empty): {item.why}\n\n"
        f"Text{' (truncated)' if clipped else ''}:\n{material or '(could not fetch the page text)'}\n\n"
        "In for_claude_code, write what a coding agent should do differently after reading this: "
        "concrete patterns, recipes, code, configs, eval setups, or pitfalls."
    )
    n = llm.structured(SYSTEM, prompt, ContentNote)
    date = store.today()
    typ = item.type if item.type in ("post", "paper") else "post"
    fm = {
        "title": title,
        "url": item.url,
        "type": typ,
        "tags": _merge_tags(item.tags, n.tags),
        "perspectives": _perspectives(item, n),
        "date": date,
        "source": item.source,
        "summary_line": n.summary_line,
    }
    body = f"""# {title}

**Link:** {item.url}

## Summary
{n.summary}

## Key takeaways
{_bullets(n.key_takeaways)}

## For Claude Code
{n.for_claude_code or "_Nothing directly actionable._"}

{f"## Why I saved it{chr(10)}{item.why}{chr(10)}" if item.why else ""}
## Full text
<details><summary>Extracted text</summary>

{text or "_Could not extract text from this page._"}

</details>
"""
    return store.write_note(fm, body, store.note_path(typ, title, date))


# ---------- dispatch ----------

def process(item: Item) -> Path | None:
    """Write the note for one item. Returns None when the URL is already in the collection."""
    if store.normalize_url(item.url) in store.existing_urls():
        print(f"[skip] already saved: {item.url}")
        return None
    item.type = item.type or guess_type(item.url)
    handler = {"repo": process_repo, "video": process_video}.get(item.type, process_post)
    path = handler(item)
    print(f"[ok] {item.url} -> {path.relative_to(ROOT)}")
    return path
