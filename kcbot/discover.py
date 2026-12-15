"""Daily discovery: collect candidates, let Claude pick the top N, open a review issue."""
from __future__ import annotations

import base64
import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import gh, llm, sources, store
from .config import REVIEW_LABEL, Config, load_config


class Pick(BaseModel):
    candidate_id: int = Field(description="The [id] of the chosen candidate")
    type: Literal["repo", "video", "post", "paper"]
    why: str = Field(description="One or two sentences: why this is worth saving for this reader")
    tags: list[str] = Field(description="2-5 short lowercase tags, kebab-case")


class Ranking(BaseModel):
    picks: list[Pick]


def dedupe(cands: list[sources.Candidate], skip: set[str]) -> list[sources.Candidate]:
    out, seen = [], set(skip)
    for c in cands:
        key = store.normalize_url(c.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def rank(cfg: Config, cands: list[sources.Candidate]) -> list[tuple[sources.Candidate, Pick]]:
    listing = "\n".join(
        f"[{i}] ({c.type}, {c.source}, topic: {c.topic}) {c.title} | {c.url}"
        + (f" | {json.dumps(c.meta, default=str)}" if c.meta else "")
        + (f"\n     {c.snippet}" if c.snippet else "")
        for i, c in enumerate(cands)
    )
    topics = "\n".join(f"- {t.name}: {', '.join(t.queries)}" for t in cfg.topics)
    prompt = (
        f"Reader profile:\n{cfg.profile}\n\nTopics:\n{topics}\n\nCandidates:\n{listing}\n\n"
        f"Choose the {cfg.daily_count} candidates most worth saving into this reader's long-term knowledge base. "
        "Favour substance (reusable code, strong results, clear technical explanation) over popularity alone, "
        "avoid near-duplicates, and spread picks across topics and types when quality allows. "
        "Order picks best first."
    )
    result = llm.structured(
        "You are a careful research curator. Pick only from the given candidates.", prompt, Ranking, effort="high"
    )
    out = []
    for p in result.picks:
        if 0 <= p.candidate_id < len(cands) and all(p.candidate_id != q.candidate_id for _, q in out):
            out.append((cands[p.candidate_id], p))
    return out[: cfg.daily_count]


DATA_RE = re.compile(r"<!-- kc-data:([A-Za-z0-9+/=]+) -->")


def issue_body(date: str, picks: list[tuple[sources.Candidate, Pick]]) -> str:
    lines = [
        f"Daily picks for **{date}**. Reply with a comment:",
        "",
        "- `/approve 1 3 7` saves those items (`/approve all` saves every item)",
        "- `/reject` closes this issue without saving anything",
        "- `/add <url>` saves any other link, on any issue",
        "",
    ]
    data = []
    for n, (c, p) in enumerate(picks, 1):
        extra = ""
        if c.meta.get("stars"):
            extra = f" · ★{c.meta['stars']}"
        elif c.meta.get("points"):
            extra = f" · {c.meta['points']} HN points"
        lines.append(f"**{n}. [{c.title}]({c.url})** · {p.type} · {c.source}{extra}  ")
        lines.append(f"{p.why}  ")
        lines.append(f"_Tags: {', '.join(p.tags)}_\n")
        data.append({"n": n, "url": c.url, "title": c.title, "type": p.type, "why": p.why, "tags": p.tags,
                     "topic": c.topic, "source": c.source})
    blob = base64.b64encode(json.dumps(data).encode()).decode()
    lines.append(f"<!-- kc-data:{blob} -->")
    return "\n".join(lines)


def parse_issue_data(body: str) -> list[dict]:
    m = DATA_RE.search(body or "")
    return json.loads(base64.b64decode(m.group(1))) if m else []


def run(dry_run: bool = False) -> None:
    cfg = load_config()
    seen = store.load_seen()
    cands = sources.collect(cfg)
    cands = dedupe(cands, set(seen) | store.existing_urls())
    print(f"{len(cands)} new candidates")
    if not cands:
        return
    picks = rank(cfg, cands)
    date = store.today()
    body = issue_body(date, picks)
    if dry_run:
        print(body)
        return
    issue = gh.create_issue(f"Daily picks {date}", body, [REVIEW_LABEL])
    for c, _ in picks:
        store.mark_seen(seen, c.url, "proposed")
    store.save_seen(seen)
    print(f"Opened {issue['html_url']}")
