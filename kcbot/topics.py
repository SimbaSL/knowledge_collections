"""Creating and changing topics: interactive wizard, `/set` comments, and the GitHub 'New topic' form."""
from __future__ import annotations

import os
import re
import shlex

from . import gh
from .config import ALL_SOURCES, CRITERIA_KEYS, DEFAULT_SOURCES, PERSPECTIVES, Criteria, Topic, load_topics

SET_HELP = (
    "Usage: `/set <topic> key=value ...`. Keys: `perspectives=exercise,social`, `keywords=a,b`, `sources=tiktok,instagram`, "
    "`window_hours=24`, `min_views=500000`, `min_likes=10000`, `min_comments`, `min_stars`, `min_points`, "
    "`min_reposts`, `match=any|all`, `picks=5`, `budget_eur=0.4`, `institutions=OpenAI,Google DeepMind`, "
    "`feeds=https://a.com/rss,https://b.substack.com/feed`, `sites=openai.com,deepmind.google`, "
    "`accounts=karpathy,ylecun`, "
    '`ranking="free text"`, `enabled=false`. Use `key=none` to clear a value.'
)

_LIST_KEYS = {"keywords", "sources", "institutions", "feeds", "sites", "accounts", "perspectives"}
_CRITERIA = {"window_hours", "match", *CRITERIA_KEYS}


def _none(v: str) -> bool:
    return v.strip().lower() in {"", "none", "null", "-"}


def apply_changes(t: Topic, changes: dict[str, str]) -> list[str]:
    """Apply key=value changes to a topic in place. Returns a human-readable list of changes."""
    done = []
    for key, val in changes.items():
        key = key.strip().lower()
        if key in _LIST_KEYS:
            items = [] if _none(val) else [v.strip() for v in val.split(",") if v.strip()]
            if key == "sources":
                bad = [s for s in items if s not in ALL_SOURCES]
                if bad:
                    raise ValueError(f"unknown source(s) {', '.join(bad)}; choose from {', '.join(ALL_SOURCES)}")
            if key == "perspectives":
                bad = [x for x in items if x not in PERSPECTIVES]
                if bad or not items:
                    raise ValueError(f"perspectives must be some of {', '.join(PERSPECTIVES)}")
            if key == "accounts":
                items = [i.lstrip("@") for i in items]
            setattr(t, key, items)
        elif key in _CRITERIA:
            if key == "match":
                if val.lower() not in ("any", "all"):
                    raise ValueError("match must be any or all")
                t.criteria.match = val.lower()
            else:
                setattr(t.criteria, key, None if _none(val) else int(float(val.replace("_", "").replace(",", ""))))
        elif key == "picks":
            t.picks = None if _none(val) else int(val)
        elif key == "budget_eur":
            t.budget_eur = None if _none(val) else float(val.lstrip("€"))
        elif key == "ranking":
            t.ranking = "" if _none(val) else val
        elif key == "enabled":
            t.enabled = val.lower() in ("1", "true", "yes", "on")
        elif key == "name":
            t.name = val
        else:
            raise ValueError(f"unknown key `{key}`")
        done.append(f"`{key}` → `{val}`")
    return done


def apply_set_command(spec: str) -> str:
    """Handle `<topic> key=value ...` (the text after /set)."""
    parts = shlex.split(spec)
    if len(parts) < 2:
        raise ValueError("name a topic and at least one key=value")
    topic_key, pairs = parts[0], parts[1:]
    t = next((x for x in load_topics() if topic_key.lower() in (x.slug.lower(), x.name.lower())), None)
    if t is None:
        raise ValueError(f"no topic `{topic_key}`; topics: {', '.join(x.slug for x in load_topics())}")
    changes = {}
    for p in pairs:
        if "=" not in p:
            raise ValueError(f"`{p}` is not key=value")
        k, v = p.split("=", 1)
        changes[k] = v
    done = apply_changes(t, changes)
    t.save()
    return f"Updated **{t.name}** for the next run: " + ", ".join(done) + f"\n\nNow: {t.describe()}"


def list_topics() -> str:
    return "\n".join(f"{t.slug}{'' if t.enabled else ' (disabled)'}: {t.describe()}" for t in load_topics()) \
        or "No topics yet"


# ---------- interactive wizard ----------

def _ask(question: str, default: str = "") -> str:
    ans = input(f"{question}{f' [{default}]' if default else ''}: ").strip()
    return ans or default


def wizard() -> str:
    print("New topic. Press Enter to accept the [default].\n")
    name = _ask("Topic name (e.g. Bachata, LLM agents)")
    if not name:
        raise SystemExit("A topic needs a name")
    t = Topic(name=name)
    apply_changes(t, {"perspectives": _ask(f"Perspectives ({', '.join(PERSPECTIVES)}), comma-separated", "learning")})
    t.keywords = [k.strip() for k in _ask("Search keywords / hashtags, comma-separated", name).split(",") if k.strip()]
    print(f"Sources available: {', '.join(ALL_SOURCES)}")
    src = _ask("Sources, comma-separated", ",".join(DEFAULT_SOURCES))
    apply_changes(t, {"sources": src})
    print("\nCriteria (leave blank to skip a threshold)")
    crit = {}
    for key, q in [("window_hours", "Only items from the last N hours"),
                   ("min_views", "Minimum views"), ("min_likes", "Minimum likes"),
                   ("min_stars", "Minimum GitHub stars"), ("min_points", "Minimum Hacker News points")]:
        v = _ask(q)
        if v:
            crit[key] = v
    if len([k for k in crit if k != "window_hours"]) > 1:
        crit["match"] = _ask("Pass when ANY threshold is met, or ALL? (any/all)", "any")
    apply_changes(t, crit)
    if "rss" in t.sources:
        apply_changes(t, {"feeds": _ask("RSS/Atom feed URLs of blogs or news sites, comma-separated")})
    if "web_search" in t.sources:
        apply_changes(t, {"sites": _ask("Only search these websites (domains, comma-separated, blank = whole web)")})
    if "x" in t.sources:
        apply_changes(t, {"accounts": _ask("Only these X accounts (comma-separated @handles, blank = anyone)")})
    if any(s in t.sources for s in ("arxiv", "hf_papers")):
        inst = _ask("Only papers from these institutions (comma-separated, blank = any)")
        if inst:
            apply_changes(t, {"institutions": inst})
    t.ranking = _ask("What makes an item great for this topic? (free text)")
    picks = _ask("How many picks per day for this topic (blank = share of daily_count)")
    if picks:
        t.picks = int(picks)
    cap = _ask("Daily budget for this topic in EUR (blank = only the global cap)")
    if cap:
        t.budget_eur = float(cap)
    path = t.save()
    print(f"\n{t.describe()}")
    return str(path)


# ---------- GitHub issue form ----------

_FORM_FIELDS = {
    "topic name": "name", "perspectives": "perspectives", "keywords": "keywords", "sources": "sources", "time window (hours)": "window_hours",
    "minimum views": "min_views", "minimum likes": "min_likes", "minimum github stars": "min_stars",
    "minimum hacker news points": "min_points", "match": "match", "institutions": "institutions",
    "ranking criteria": "ranking", "picks per day": "picks", "daily budget (eur)": "budget_eur",
    "rss feeds": "feeds", "websites to search": "sites", "x accounts": "accounts", "minimum reposts": "min_reposts",
}


def parse_issue_form(body: str) -> dict[str, str]:
    """GitHub renders issue forms as '### Label' followed by the answer."""
    out: dict[str, str] = {}
    for label, answer in re.findall(r"^###\s+(.+?)\s*\n+(.*?)(?=^###\s|\Z)", body or "", re.S | re.M):
        key = _FORM_FIELDS.get(label.strip().lower())
        answer = answer.strip()
        if not key or answer in ("_No response_", "None"):
            continue
        if key in ("sources", "perspectives"):  # checkboxes: "- [x] tiktok"
            picked = re.findall(r"- \[[xX]\]\s*(\S+)", answer)
            answer = ",".join(picked) if picked else answer
        out[key] = ",".join(x.strip() for x in answer.splitlines() if x.strip()) \
            if key in ("keywords", "institutions", "feeds", "sites", "accounts") else answer
    return out


def topic_from_form(body: str) -> Topic:
    fields = parse_issue_form(body)
    if not fields.get("name"):
        raise ValueError("the form has no topic name")
    t = Topic(name=fields.pop("name"))
    t.criteria = Criteria()
    apply_changes(t, fields)
    return t


def from_issue_env() -> None:
    number = int(os.environ["ISSUE_NUMBER"])
    body = os.environ.get("ISSUE_BODY", "")
    try:
        t = topic_from_form(body)
        if any(x.slug == t.slug for x in load_topics()):
            raise ValueError(f"a topic `{t.slug}` already exists; change it with `/set {t.slug} key=value`")
        path = t.save()
    except ValueError as e:
        gh.comment(number, f"Could not create the topic: {e}")
        raise SystemExit(1)
    gh.comment(number, f"Created topic **{t.name}** (`{path.name}`). It joins tomorrow's daily picks.\n\n"
                       f"{t.describe()}\n\nChange it any time with `/set {t.slug} key=value`.")
    gh.close_issue(number)
