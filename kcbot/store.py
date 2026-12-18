"""Notes on disk, INDEX.md, and the seen-URL state."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

from .config import INDEX_PATH, NOTES_DIR, PERSPECTIVES, SEEN_PATH, TYPE_DIRS

_TRACKING = re.compile(r"^(utm_|ref$|ref_src$|source$|fbclid$|gclid$|si$|feature$)")


def normalize_url(url: str) -> str:
    """Canonical form used for de-duplication."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = parts.path.rstrip("/")
    query = [(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)]
    if host == "youtu.be":
        host, query, path = "youtube.com", [("v", path.lstrip("/"))], "/watch"
    if host == "github.com":
        path = "/".join(path.split("/")[:3]).lower().removesuffix(".git")
        query = []
    if host == "arxiv.org":
        path = re.sub(r"^/pdf/", "/abs/", path).removesuffix(".pdf")
        path = re.sub(r"v\d+$", "", path)
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def slugify(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:max_len].rstrip("-") or "item"


def today() -> str:
    return dt.date.today().isoformat()


# ---------- notes ----------

def note_path(typ: str, title: str, date: str) -> Path:
    base = NOTES_DIR / TYPE_DIRS[typ]
    path = base / f"{date}-{slugify(title)}.md"
    n = 2
    while path.exists():
        path = base / f"{date}-{slugify(title)}-{n}.md"
        n += 1
    return path


def write_note(frontmatter: dict, body: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fm = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True, width=1000).strip()
    path.write_text(f"---\n{fm}\n---\n\n{body.strip()}\n", encoding="utf-8")
    return path


def read_frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (yaml.safe_load(m.group(1)) or {}) if m else {}


def all_notes() -> list[tuple[Path, dict]]:
    return [(p, read_frontmatter(p)) for p in sorted(NOTES_DIR.rglob("*.md"))]


def existing_urls() -> set[str]:
    return {normalize_url(fm["url"]) for _, fm in all_notes() if fm.get("url")}


REQUIRED = ("title", "url", "type", "tags", "date", "summary_line")


def validate_notes() -> list[str]:
    problems, urls = [], {}
    for p, fm in all_notes():
        rel = p.relative_to(NOTES_DIR.parent).as_posix()
        missing = [k for k in REQUIRED if not fm.get(k)]
        if missing:
            problems.append(f"{rel}: missing {', '.join(missing)}")
        if fm.get("type") and fm["type"] not in TYPE_DIRS:
            problems.append(f"{rel}: type must be one of {', '.join(TYPE_DIRS)}")
        elif fm.get("type") and p.parent.name != TYPE_DIRS[fm["type"]]:
            problems.append(f"{rel}: a {fm['type']} note belongs in notes/{TYPE_DIRS[fm['type']]}/")
        bad = [x for x in fm.get("perspectives") or [] if x not in PERSPECTIVES]
        if bad:
            problems.append(f"{rel}: unknown perspectives {', '.join(map(str, bad))}; use {', '.join(PERSPECTIVES)}")
        if fm.get("url"):
            key = normalize_url(fm["url"])
            if key in urls:
                problems.append(f"{rel}: same url as {urls[key]}")
            urls[key] = rel
    return problems


# ---------- INDEX.md ----------

_SECTIONS = [("repo", "Repositories"), ("paper", "Papers"), ("post", "Posts and sites"), ("video", "Videos")]


def rebuild_index() -> Path:
    """INDEX.md is generated from note frontmatter, so it never drifts or conflicts."""
    notes = all_notes()
    lines = [
        "# Knowledge index",
        "",
        "One line per item. Read this first, then open only the notes that match your task.",
        "Format: `[title](note) · one-line summary · tags · date added`",
        "",
    ]
    for typ, heading in _SECTIONS:
        items = [(p, fm) for p, fm in notes if fm.get("type") == typ]
        if not items:
            continue
        items.sort(key=lambda x: str(x[1].get("date", "")), reverse=True)
        lines += [f"## {heading} ({len(items)})", ""]
        for p, fm in items:
            rel = p.relative_to(INDEX_PATH.parent).as_posix()
            tags = " ".join(f"#{t}" for t in fm.get("tags") or [])
            summary = str(fm.get("summary_line", "")).replace("\n", " ").strip()
            lines.append(f"- [{fm.get('title', p.stem)}]({rel}) · {summary} · {tags} · {fm.get('date', '')}")
        lines.append("")
    if not notes:
        lines += ["_No items yet._", ""]
    INDEX_PATH.write_text("\n".join(lines), encoding="utf-8")
    return INDEX_PATH


# ---------- seen state ----------

def load_seen() -> dict:
    return json.loads(SEEN_PATH.read_text()) if SEEN_PATH.exists() else {}


def save_seen(seen: dict) -> None:
    SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(seen, indent=1, sort_keys=True) + "\n")


def mark_seen(seen: dict, url: str, status: str) -> None:
    seen[normalize_url(url)] = {"status": status, "date": today()}
