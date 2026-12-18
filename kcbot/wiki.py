"""LLM Wiki layer (after Karpathy's "LLM Wiki" pattern).

Three layers:
- raw sources: `notes/` (one note per saved item). Written once, never edited by the wiki.
- the wiki: `wiki/concepts/*.md` and `wiki/entities/*.md`, compiled and kept up to date by Claude.
  Every page links back to the notes it is built from, and to related pages.
- `wiki/index.md` (catalogue, regenerated) and `wiki/log.md` (append-only history of ingests).

When an item is approved, `ingest(note)` asks Claude which concept/entity pages the note touches,
creates or rewrites those pages to integrate the new source, and records the change in the log.
Links are relative markdown links, so the repo works on GitHub and opens as an Obsidian vault
(graph view and backlinks included).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from . import llm, store
from .config import PERSPECTIVES, ROOT, STATE_DIR, WIKI_DIR

KIND_DIRS = {"concept": "concepts", "entity": "entities"}
QUEUE_PATH = STATE_DIR / "wiki_queue.json"
MAX_CANDIDATES = 8
MAX_NOTE_CHARS = 60_000

Perspective = Literal["eating", "sleeping", "exercise", "social", "learning"]


class PageUpdate(BaseModel):
    kind: Literal["concept", "entity"] = Field(
        description="concept = an idea, method or practice (e.g. 'sleep hygiene', 'retrieval augmented "
                    "generation'); entity = a specific person, organisation, product, tool, dance style, food...")
    title: str = Field(description="Page title. Reuse the exact title of an existing page when updating it")
    aliases: list[str] = Field(description="Other names people use for it (may be empty)")
    summary_line: str = Field(description="One line (<= 120 chars) for the wiki index")
    perspectives: list[Perspective] = Field(description="Which of the five perspectives it belongs to")
    body: str = Field(
        description="The whole page body in markdown (no front matter, no title heading, no Sources section): "
                    "a short definition, then the key points and practical advice synthesised from ALL sources "
                    "so far. Keep facts already on the page; add the new source's facts; say so explicitly when "
                    "sources disagree.")
    related: list[str] = Field(description="Titles of other wiki pages (existing or in this update) to link to")


class WikiUpdate(BaseModel):
    pages: list[PageUpdate] = Field(description="1-5 pages to create or update; only pages this note really informs")


SYSTEM = (
    "You maintain the wiki of Better Human Knowledge, a community knowledge base about living better across "
    "five perspectives: eating, sleeping, exercise, social life and learning. You compile raw source notes into "
    "durable concept and entity pages. Be accurate and concise; state only what the sources support."
)


# ---------- pages on disk ----------

def _split(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    return ((yaml.safe_load(m.group(1)) or {}), m.group(2)) if m else ({}, text)


def all_pages() -> list[tuple[Path, dict, str]]:
    out = []
    for d in KIND_DIRS.values():
        for p in sorted((WIKI_DIR / d).glob("*.md")):
            fm, body = _split(p)
            out.append((p, fm, body))
    return out


def _lookup(pages) -> dict[str, tuple[Path, dict, str]]:
    table = {}
    for p, fm, body in pages:
        for name in [fm.get("title", p.stem), *(fm.get("aliases") or [])]:
            table[str(name).strip().lower()] = (p, fm, body)
    return table


def _rel(target: Path, start: Path) -> str:
    return os.path.relpath(target, start.parent).replace(os.sep, "/")


def _strip_generated(body: str) -> str:
    """Remove the Related/Sources sections we generate, so Claude only sees the synthesis."""
    return re.split(r"\n## (?:Related|Sources)\n", "\n" + body.strip(), maxsplit=1)[0].strip()


def candidates_for(note_text: str, pages) -> list[tuple[Path, dict, str]]:
    """Existing pages whose title or alias appears in the note (cheap pre-selection)."""
    low = note_text.lower()
    hits = []
    for p, fm, body in pages:
        names = [fm.get("title", p.stem), *(fm.get("aliases") or [])]
        if any(re.search(rf"(?<![a-z0-9]){re.escape(str(n).lower())}(?![a-z0-9])", low) for n in names if n):
            hits.append((p, fm, body))
    return hits[:MAX_CANDIDATES]


# ---------- ingest ----------

def ingest(note_path: Path) -> list[Path]:
    """Integrate one saved note into the wiki. Returns the pages written."""
    note_fm = store.read_frontmatter(note_path)
    note_text = note_path.read_text(encoding="utf-8")
    pages = all_pages()
    cands = candidates_for(note_text, pages)
    catalogue = "\n".join(f"- {fm.get('title', p.stem)} ({fm.get('type', '?')}): {fm.get('summary_line', '')}"
                          for p, fm, _ in pages[:400]) or "(the wiki is empty)"
    existing = "\n\n".join(f"=== EXISTING PAGE: {fm.get('title', p.stem)} ===\n{_strip_generated(body)}"
                           for p, fm, body in cands) or "(none)"
    prompt = (
        f"New source note ({note_fm.get('type')}, perspectives: {note_fm.get('perspectives')}):\n"
        f"{note_text[:MAX_NOTE_CHARS]}\n\n"
        f"All wiki pages (title, kind, summary):\n{catalogue}\n\n"
        f"Full text of existing pages that this note may update:\n{existing}\n\n"
        "Decide which 1-5 concept/entity pages this note should create or update, and return each page's full "
        "new body. Prefer updating an existing page over creating a near-duplicate."
    )
    update = llm.structured(SYSTEM, prompt, WikiUpdate, effort="medium")
    return apply_update(note_path, note_fm, update, pages)


def apply_update(note_path: Path, note_fm: dict, update: WikiUpdate, pages=None) -> list[Path]:
    pages = pages if pages is not None else all_pages()
    table = _lookup(pages)
    today = dt.date.today().isoformat()
    # Resolve every page's path first so Related links can point at pages created in this same update.
    planned: list[tuple[PageUpdate, Path, dict]] = []
    for pu in update.pages:
        hit = table.get(pu.title.strip().lower()) or next(
            (table[a.strip().lower()] for a in pu.aliases if a.strip().lower() in table), None)
        if hit:
            path, old_fm, _ = hit
        else:
            path = WIKI_DIR / KIND_DIRS[pu.kind] / f"{store.slugify(pu.title)}.md"
            old_fm = {}
        planned.append((pu, path, old_fm))
        for name in [pu.title, *pu.aliases]:
            table.setdefault(name.strip().lower(), (path, {"title": pu.title}, ""))

    written = []
    for pu, path, old_fm in planned:
        sources = list(dict.fromkeys([*(old_fm.get("sources") or []),
                                      note_path.relative_to(ROOT).as_posix()]))
        perspectives = [p for p in dict.fromkeys([*(old_fm.get("perspectives") or []), *pu.perspectives])
                        if p in PERSPECTIVES] or list(note_fm.get("perspectives") or ["learning"])
        fm = {
            "title": old_fm.get("title") or pu.title,
            "type": old_fm.get("type") or pu.kind,
            "aliases": list(dict.fromkeys([*(old_fm.get("aliases") or []), *pu.aliases])),
            "perspectives": perspectives,
            "summary_line": pu.summary_line,
            "sources": sources,
            "created": old_fm.get("created") or today,
            "updated": today,
        }
        related_links = []
        for title in pu.related:
            hit = table.get(title.strip().lower())
            if hit and hit[0] != path:
                related_links.append(f"- [{hit[1].get('title', title)}]({_rel(hit[0], path)})")
        source_links = []
        for src in sources:
            sp = ROOT / src
            title = store.read_frontmatter(sp).get("title", sp.stem) if sp.exists() else sp.stem
            source_links.append(f"- [{title}]({_rel(sp, path)})")
        body = (f"# {fm['title']}\n\n{pu.body.strip()}\n"
                + ("\n## Related\n" + "\n".join(dict.fromkeys(related_links)) + "\n" if related_links else "")
                + "\n## Sources\n" + "\n".join(source_links) + "\n")
        path.parent.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=1000).strip()
        path.write_text(f"---\n{dumped}\n---\n\n{body}", encoding="utf-8")
        written.append((path, path in {p for p, _, _ in pages}))
    append_log(note_fm.get("title", note_path.stem), note_path, written)
    rebuild_index()
    return [p for p, _ in written]


# ---------- index.md and log.md ----------

def append_log(title: str, note_path: Path, written: list[tuple[Path, bool]]) -> None:
    log = WIKI_DIR / "log.md"
    if not log.exists():
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("# Wiki log\n\nAppend-only record of what was ingested and which pages changed.\n",
                       encoding="utf-8")
    lines = [f"\n## [{dt.date.today().isoformat()}] ingest | {title}",
             f"- source: [{note_path.name}]({_rel(note_path, log)})"]
    for p, existed in written:
        lines.append(f"- {'updated' if existed else 'created'}: [{p.stem}]({_rel(p, log)})")
    with log.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def rebuild_index() -> Path:
    index = WIKI_DIR / "index.md"
    pages = all_pages()
    lines = ["# Wiki index", "",
             "Concept and entity pages compiled from the notes. Read this first, then open the pages you need.",
             "Each page lists its sources (the raw notes) at the bottom.", ""]
    if not pages:
        lines.append("_No pages yet._")
    for persp in PERSPECTIVES:
        group = [(p, fm) for p, fm, _ in pages if persp in (fm.get("perspectives") or [])]
        if not group:
            continue
        lines += [f"## {persp.capitalize()} ({len(group)})", ""]
        for kind in ("concept", "entity"):
            for p, fm in sorted((x for x in group if x[1].get("type") == kind),
                                key=lambda x: str(x[1].get("title", "")).lower()):
                n = len(fm.get("sources") or [])
                lines.append(f"- [{fm.get('title', p.stem)}]({_rel(p, index)}) · {kind} · "
                             f"{fm.get('summary_line', '')} · {n} source{'s' if n != 1 else ''}")
        lines.append("")
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return index


# ---------- queue for when the daily budget runs out ----------

def queue(note_path: Path) -> None:
    items = json.loads(QUEUE_PATH.read_text()) if QUEUE_PATH.exists() else []
    rel = note_path.relative_to(ROOT).as_posix()
    if rel not in items:
        items.append(rel)
    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUEUE_PATH.write_text(json.dumps(items, indent=1) + "\n")


def take_queue() -> list[Path]:
    items = json.loads(QUEUE_PATH.read_text()) if QUEUE_PATH.exists() else []
    QUEUE_PATH.write_text("[]\n") if items else None
    return [ROOT / i for i in items if (ROOT / i).exists()]
