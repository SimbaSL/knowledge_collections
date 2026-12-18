"""Contributor suggestions: links from anyone wait in a queue until the owner approves them."""
from __future__ import annotations

import hashlib
import json
import os
import re

from . import gh, store
from .config import PERSPECTIVES, STATE_DIR

# One file per suggestion, so suggestions arriving at the same time never conflict when pushed.
SUGGESTIONS_DIR = STATE_DIR / "suggestions"
MAX_PER_PERSON_PER_DAY = 10
URL_RE = re.compile(r"https?://[^\s<>\"']{4,2000}")


def _path(url: str):
    return SUGGESTIONS_DIR / f"{hashlib.sha1(store.normalize_url(url).encode()).hexdigest()[:16]}.json"


def load() -> list[dict]:
    if not SUGGESTIONS_DIR.exists():
        return []
    items = [json.loads(p.read_text()) for p in SUGGESTIONS_DIR.glob("*.json")]
    return sorted(items, key=lambda q: (q.get("date", ""), q.get("url", "")))


def put(item: dict) -> None:
    SUGGESTIONS_DIR.mkdir(parents=True, exist_ok=True)
    _path(item["url"]).write_text(json.dumps(item, indent=1) + "\n")


def parse_perspectives(body: str) -> list[str]:
    """Perspectives hinted with a `perspectives: eating, social` line (the website sends one)."""
    m = re.search(r"^\s*perspectives:\s*(.+)$", body or "", re.I | re.M)
    if not m:
        return []
    return [p for p in PERSPECTIVES if p in {x.strip().lower() for x in m.group(1).split(",")}]


def parse(body: str) -> tuple[list[str], str, str]:
    """Return (urls, by, note) from a `/suggest` or `/add` comment.

    Format: first line `/suggest URL [URL...]`, optional `from: Name` and `perspectives: a, b` lines,
    the rest is the note.
    """
    lines = (body or "").strip().splitlines()
    if not lines:
        return [], "", ""
    urls = [u.rstrip(").,>") for u in URL_RE.findall(lines[0])]
    by, note_lines = "", []
    for line in lines[1:]:
        m = re.match(r"^\s*from:\s*(.{1,60})$", line, re.I)
        if m and not by:
            by = m.group(1).strip()
        elif re.match(r"^\s*perspectives:", line, re.I):
            continue
        else:
            note_lines.append(line)
    return urls, by, "\n".join(note_lines).strip()[:1000]


def add(urls: list[str], by: str, note: str, perspectives: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Queue URLs. Returns (queued, skipped-with-reason)."""
    queue = load()
    known = set(store.load_seen()) | store.existing_urls() | {store.normalize_url(q["url"]) for q in queue}
    today = store.today()
    used = sum(1 for q in queue if q["by"] == by and q["date"] == today)
    queued, skipped = [], []
    for url in urls:
        key = store.normalize_url(url)
        if key in known:
            skipped.append(f"{url} (already in the collection or queue)")
            continue
        if used >= MAX_PER_PERSON_PER_DAY:
            skipped.append(f"{url} (daily limit of {MAX_PER_PERSON_PER_DAY} suggestions reached)")
            continue
        item = {"url": url, "by": by, "note": note, "date": today, "perspectives": perspectives or []}
        put(item)
        queue.append(item)
        known.add(key)
        queued.append(url)
        used += 1
    return queued, skipped


def take_all() -> list[dict]:
    """Hand every queued suggestion to the daily review issue and empty the queue."""
    items = load()
    for p in SUGGESTIONS_DIR.glob("*.json") if SUGGESTIONS_DIR.exists() else []:
        p.unlink()
    return items


def handle_comment_env() -> None:
    """GitHub Actions entry point for `/suggest` (anyone) and `/add` from non-owners."""
    number = int(os.environ["ISSUE_NUMBER"])
    body = os.environ.get("COMMENT_BODY", "")
    author = os.environ.get("COMMENT_AUTHOR", "")
    owner = os.environ.get("GITHUB_REPOSITORY", "/").split("/")[0]
    comment_id = os.environ.get("COMMENT_ID")
    urls, by, note = parse(body)
    # Only the owner's token (the web endpoint) may name someone else in `from:`.
    if author.lower() != owner.lower() or not by:
        by = f"@{author}"
    if not urls:
        gh.comment(number, "No link found. Use `/suggest https://...` with an optional note on the next lines.")
        return
    queued, skipped = add(urls, by, note, parse_perspectives(body))
    if queued and not skipped and comment_id:
        gh.react(int(comment_id), "+1")  # quiet acknowledgement instead of a reply
        return
    msg = []
    if queued:
        msg.append("Thanks! Queued for review in the next daily picks:\n" + "\n".join(f"- {u}" for u in queued))
    if skipped:
        msg.append("Not queued:\n" + "\n".join(f"- {s}" for s in skipped))
    gh.comment(number, "\n\n".join(msg))
