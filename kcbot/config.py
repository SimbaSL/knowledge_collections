"""Paths, global settings (config.yaml) and per-topic settings (topics/*.yaml)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("KC_ROOT", Path(__file__).resolve().parent.parent))
NOTES_DIR = ROOT / "notes"
INDEX_PATH = ROOT / "INDEX.md"
STATE_DIR = ROOT / "state"
SEEN_PATH = STATE_DIR / "seen.json"
USAGE_PATH = STATE_DIR / "usage.json"
PENDING_PATH = STATE_DIR / "pending.json"
CONFIG_PATH = ROOT / "config.yaml"
TOPICS_DIR = ROOT / "topics"

MODEL = os.environ.get("KC_MODEL", "claude-opus-5-5")
REVIEW_LABEL = "daily-picks"

TYPE_DIRS = {"repo": "repos", "video": "videos", "post": "posts", "paper": "papers"}

# The five perspectives of Better Human Knowledge. Every note and wiki page belongs to one or more.
PERSPECTIVES = ("eating", "sleeping", "exercise", "social", "learning")
WIKI_DIR = ROOT / "wiki"
SITE_DIR = ROOT / "site"

# Every source the bot knows. Topics pick from these.
ALL_SOURCES = ("github", "hackernews", "arxiv", "hf_papers", "youtube", "web_search", "rss", "news", "x",
               "instagram", "tiktok")
DEFAULT_SOURCES = ["github", "hackernews", "arxiv", "youtube", "web_search"]

# Numeric criteria a topic can set. A candidate missing a metric is not filtered on it.
CRITERIA_KEYS = ("min_views", "min_likes", "min_comments", "min_reposts", "min_stars", "min_points")


@dataclass
class Criteria:
    window_hours: int | None = None  # only items published/active in the last N hours
    min_views: int | None = None
    min_likes: int | None = None
    min_comments: int | None = None
    min_reposts: int | None = None
    min_stars: int | None = None
    min_points: int | None = None
    match: str = "any"  # "any": passing one threshold is enough; "all": must pass every one it has data for

    @classmethod
    def from_dict(cls, d: dict | None) -> "Criteria":
        d = d or {}
        kw = {k: (int(d[k]) if d.get(k) is not None else None) for k in ("window_hours", *CRITERIA_KEYS)}
        return cls(**kw, match=str(d.get("match", "any")).lower())

    def to_dict(self) -> dict:
        out = {k: getattr(self, k) for k in ("window_hours", *CRITERIA_KEYS) if getattr(self, k) is not None}
        if out:
            out["match"] = self.match
        return out

    def describe(self) -> str:
        parts = [f"{k.removeprefix('min_')} ≥ {getattr(self, k):,}" for k in CRITERIA_KEYS if getattr(self, k)]
        s = f" {self.match.upper()} ".join(parts) if parts else "no thresholds"
        return s + (f", last {self.window_hours}h" if self.window_hours else "")


@dataclass
class Topic:
    name: str
    keywords: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=lambda: list(DEFAULT_SOURCES))
    criteria: Criteria = field(default_factory=Criteria)
    ranking: str = ""  # free-text: what makes an item great for this topic
    picks: int | None = None  # how many daily picks this topic gets (default: share of daily_count)
    budget_eur: float | None = None  # optional per-topic daily cap (inside the global cap)
    institutions: list[str] = field(default_factory=list)  # papers: keep only these affiliations
    perspectives: list[str] = field(default_factory=lambda: ["learning"])  # default for this topic's notes
    feeds: list[str] = field(default_factory=list)  # rss: RSS/Atom feed URLs (blogs, news sites, Substack)
    sites: list[str] = field(default_factory=list)  # web_search: only search these domains
    accounts: list[str] = field(default_factory=list)  # x: only posts from these @handles
    enabled: bool = True
    path: Path | None = None

    @property
    def slug(self) -> str:
        return self.path.stem if self.path else self.name.lower().replace(" ", "-")

    @property
    def queries(self) -> list[str]:
        return self.keywords or [self.name]

    @classmethod
    def from_dict(cls, d: dict, path: Path | None = None) -> "Topic":
        sources = [s for s in (d.get("sources") or DEFAULT_SOURCES) if s in ALL_SOURCES]
        return cls(
            name=str(d["name"]),
            keywords=[str(k) for k in d.get("keywords") or []],
            sources=sources,
            criteria=Criteria.from_dict(d.get("criteria")),
            ranking=str(d.get("ranking") or "").strip(),
            picks=int(d["picks"]) if d.get("picks") else None,
            budget_eur=float(d["budget_eur"]) if d.get("budget_eur") is not None else None,
            institutions=[str(i) for i in d.get("institutions") or []],
            perspectives=[p for p in (d.get("perspectives") or ["learning"]) if p in PERSPECTIVES] or ["learning"],
            feeds=[str(i) for i in d.get("feeds") or []],
            sites=[str(i) for i in d.get("sites") or []],
            accounts=[str(i).lstrip("@") for i in d.get("accounts") or []],
            enabled=bool(d.get("enabled", True)),
            path=path,
        )

    def to_dict(self) -> dict:
        d = {"name": self.name, "perspectives": self.perspectives, "keywords": self.keywords,
             "sources": self.sources}
        if self.criteria.to_dict():
            d["criteria"] = self.criteria.to_dict()
        if self.ranking:
            d["ranking"] = self.ranking
        if self.picks:
            d["picks"] = self.picks
        if self.budget_eur is not None:
            d["budget_eur"] = self.budget_eur
        for key in ("institutions", "feeds", "sites", "accounts"):
            if getattr(self, key):
                d[key] = getattr(self, key)
        if not self.enabled:
            d["enabled"] = False
        return d

    def save(self, directory: Path | None = None) -> Path:
        directory = directory or TOPICS_DIR
        directory.mkdir(parents=True, exist_ok=True)
        path = self.path or directory / f"{_slug(self.name)}.yaml"
        path.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True))
        self.path = path
        return path

    def describe(self) -> str:
        bits = [f"perspectives: {', '.join(self.perspectives)}", f"sources: {', '.join(self.sources)}",
                f"criteria: {self.criteria.describe()}"]
        if self.picks:
            bits.append(f"picks: {self.picks}")
        if self.budget_eur is not None:
            bits.append(f"budget: €{self.budget_eur:.2f}")
        if self.institutions:
            bits.append(f"institutions: {len(self.institutions)} allowed")
        if self.feeds:
            bits.append(f"feeds: {len(self.feeds)}")
        if self.sites:
            bits.append(f"sites: {', '.join(self.sites[:4])}{'…' if len(self.sites) > 4 else ''}")
        if self.accounts:
            bits.append(f"X accounts: {len(self.accounts)}")
        return " · ".join(bits)


@dataclass
class Config:
    daily_count: int
    lookback_days: int
    profile: str
    daily_cap_eur: float
    usd_to_eur: float
    topics: list[Topic]
    site: dict = field(default_factory=dict)

    def topic(self, name_or_slug: str) -> Topic | None:
        key = name_or_slug.strip().lower()
        return next((t for t in self.topics if key in (t.slug.lower(), t.name.lower())), None)

    def picks_for(self, topic: Topic) -> int:
        if topic.picks:
            return topic.picks
        active = [t for t in self.topics if t.enabled] or [topic]
        return max(1, round(self.daily_count / len(active)))


def _slug(text: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "topic"


def load_topics(directory: Path | None = None) -> list[Topic]:
    directory = directory or TOPICS_DIR
    return [Topic.from_dict(yaml.safe_load(p.read_text()) or {}, p) for p in sorted(directory.glob("*.yaml"))]


def load_config(path: Path | None = None, topics_dir: Path | None = None) -> Config:
    raw = yaml.safe_load((path or CONFIG_PATH).read_text()) or {}
    budget = raw.get("budget") or {}
    topics = load_topics(topics_dir)
    if not topics:
        raise SystemExit("No topics yet. Run `python -m kcbot topic add` or open a 'New topic' issue.")
    return Config(
        daily_count=int(raw.get("daily_count", 10)),
        lookback_days=int(raw.get("lookback_days", 7)),
        profile=str(raw.get("profile", "")).strip(),
        daily_cap_eur=float(budget.get("daily_cap_eur", 1.0)),
        usd_to_eur=float(budget.get("usd_to_eur", 0.92)),
        topics=topics,
        site=dict(raw.get("site") or {}),
    )
