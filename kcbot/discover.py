"""Daily discovery: collect candidates, let Claude pick the top N, open a review issue."""
from __future__ import annotations

import base64
import os
import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import budget, gh, llm, sources, store, suggest
from .config import REVIEW_LABEL, Config, Topic, load_config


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


def _metric_score(c: sources.Candidate) -> float:
    m = c.metrics
    return float(m.get("views") or 0) / 100 + float(m.get("likes") or 0) + 20 * float(m.get("stars") or 0) \
        + 50 * float(m.get("points") or 0)


def rank_without_claude(cands: list[sources.Candidate], n: int, reason: str) -> list[tuple[sources.Candidate, Pick]]:
    """Free fallback when the budget is used up: order by engagement numbers."""
    ordered = sorted(enumerate(cands), key=lambda ic: _metric_score(ic[1]), reverse=True)[:n]
    return [(c, Pick(candidate_id=i, type=c.type if c.type in ("repo", "video", "post", "paper") else "post",
                     why=f"Ranked by engagement only ({reason}).", tags=[store.slugify(c.topic)]))
            for i, c in ordered]


def rank(cfg: Config, topic: Topic, cands: list[sources.Candidate], n: int) -> list[tuple[sources.Candidate, Pick]]:
    listing = "\n".join(
        f"[{i}] ({c.type}, {c.source}) {c.title} | {c.url}"
        + (f" | metrics: {json.dumps(c.metrics)}" if c.metrics else "")
        + (f" | published: {c.published}" if c.published else "")
        + (f" | institution: {c.meta['institution']}" if c.meta.get("institution") else "")
        + (f"\n     {c.snippet[:300]}" if c.snippet else "")
        for i, c in enumerate(cands)
    )
    prompt = (
        f"Reader profile:\n{cfg.profile}\n\nTopic: {topic.name} (search terms: {', '.join(topic.queries)})\n"
        f"Topic-specific ranking criteria from the reader:\n{topic.ranking or '(none)'}\n"
        f"Numeric thresholds already applied: {topic.criteria.describe()}\n\nCandidates:\n{listing}\n\n"
        f"Choose the {n} candidates most worth saving into this reader's long-term knowledge base. "
        "Apply the topic-specific criteria strictly (drop off-topic items even if popular). "
        "Favour substance over popularity alone, avoid near-duplicates, and order picks best first. "
        "Pick fewer if fewer qualify."
    )
    result = llm.structured(
        "You are a careful curator. Pick only from the given candidates.", prompt, Ranking, effort="medium"
    )
    out: list[tuple[sources.Candidate, Pick]] = []
    for p in result.picks:
        if 0 <= p.candidate_id < len(cands) and all(p.candidate_id != q.candidate_id for _, q in out):
            out.append((cands[p.candidate_id], p))
    return out[:n]


DATA_RE = re.compile(r"<!-- kc-data:([A-Za-z0-9+/=]+) -->")


def issue_body(date: str, groups: list[tuple[Topic, list[tuple[sources.Candidate, Pick]], str]],
               spend: str = "") -> str:
    lines = [
        f"Daily picks for **{date}**. Reply with a comment:",
        "",
        "- `/approve 1 3 7` saves those items (`2-5` and `/approve all` work too)",
        "- `/reject` closes this issue without saving anything",
        "- `/add <url>` saves any other link (put the reason on the next lines)",
        "- `/set <topic> <key>=<value> ...` changes a topic for the next run, e.g. "
        "`/set bachata min_views=300000 window_hours=48`",
        "",
    ]
    data, n = [], 0
    for topic, picks, note in groups:
        lines.append(f"### {topic.name}")
        lines.append(f"<sub>{topic.describe() if topic.sources else 'links people sent; approve to save'}</sub>\n")
        if note:
            lines.append(f"_{note}_\n")
        if not picks:
            lines.append("_Nothing passed this topic's criteria today._\n")
        for c, p in picks:
            n += 1
            stats = " · ".join(f"{v:,} {k}" for k, v in c.metrics.items() if v)
            if c.meta.get("institution"):
                stats = (stats + " · " if stats else "") + c.meta["institution"]
            lines.append(f"**{n}. [{c.title}]({c.url})** · {p.type} · {c.source}{' · ' + stats if stats else ''}  ")
            lines.append(f"{p.why}  ")
            lines.append(f"_Tags: {', '.join(p.tags)}_\n")
            data.append({"n": n, "url": c.url, "title": c.title, "type": p.type, "why": p.why, "tags": p.tags,
                         "topic": c.topic, "source": c.source, "snippet": c.snippet[:500],
                         "perspectives": c.meta.get("perspectives") or []})
    if spend:
        lines.append(f"<sub>Claude API spend: {spend}</sub>")
    owner = os.environ.get("GITHUB_REPOSITORY", "/").split("/")[0]
    if owner:
        lines.append(f"\ncc @{owner}")  # a mention guarantees a push notification on GitHub Mobile
    blob = base64.b64encode(json.dumps(data).encode()).decode()
    lines.append(f"<!-- kc-data:{blob} -->")
    return "\n".join(lines)


def parse_issue_data(body: str) -> list[dict]:
    found = DATA_RE.findall(body or "")  # the bot's block is always the last one
    return json.loads(base64.b64decode(found[-1])) if found else []


def run(dry_run: bool = False) -> None:
    cfg = load_config()
    b = budget.current()
    seen = store.load_seen()
    skip = set(seen) | store.existing_urls()
    groups = []
    queued = [q for q in (suggest.load() if dry_run else suggest.take_all())
              if store.normalize_url(q["url"]) not in store.existing_urls()]
    if queued:
        picks = []
        for i, q in enumerate(queued):
            c = sources.Candidate(title=q["url"], url=q["url"], type=sources.guess_type(q["url"]),
                                  source=f"suggested by {q['by']}", snippet=q.get("note", ""),
                                  meta={"perspectives": q.get("perspectives") or []})
            # Contributor text: one line, no @mentions, no HTML comments that could fake bot data.
            why = " ".join((q.get("note") or "No note.").split()).replace("@", "@\u200b").replace("<!--", "")
            picks.append((c, Pick(candidate_id=i, type=c.type, why=why, tags=["suggested"])))
        groups.append((Topic(name="Suggestions from contributors", sources=[]), picks, ""))
        skip |= {store.normalize_url(q["url"]) for q in queued}
    for topic in [t for t in cfg.topics if t.enabled]:
        n = cfg.picks_for(topic)
        note = ""
        with b.scope(topic.slug, topic.budget_eur):
            try:
                cands = dedupe(sources.collect_topic(cfg, topic), skip)
            except budget.BudgetExceeded as e:
                cands, note = [], f"Skipped web search: {e}"
            if not cands:
                groups.append((topic, [], note))
                continue
            try:
                picks = rank(cfg, topic, cands, n)
            except budget.BudgetExceeded as e:
                picks, note = rank_without_claude(cands, n, "daily budget reached"), str(e)
        skip |= {store.normalize_url(c.url) for c, _ in picks}
        groups.append((topic, picks, note))
    date = store.today()
    body = issue_body(date, groups, b.summary())
    if dry_run:
        print(body)
        return
    if not any(p for _, p, _ in groups):
        print("Nothing to propose today")
        return
    issue = gh.create_issue(f"Daily picks {date}", body, [REVIEW_LABEL])
    for _, picks, _ in groups:
        for c, _ in picks:
            store.mark_seen(seen, c.url, "proposed")
    store.save_seen(seen)
    print(f"Opened {issue['html_url']}")
