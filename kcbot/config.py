"""Paths and settings shared by every command."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("KC_ROOT", Path(__file__).resolve().parent.parent))
NOTES_DIR = ROOT / "notes"
INDEX_PATH = ROOT / "INDEX.md"
SEEN_PATH = ROOT / "state" / "seen.json"
TOPICS_PATH = ROOT / "topics.yaml"

MODEL = os.environ.get("KC_MODEL", "claude-opus-5-5")
REVIEW_LABEL = "daily-picks"

TYPE_DIRS = {"repo": "repos", "video": "videos", "post": "posts", "paper": "papers"}


@dataclass
class Topic:
    name: str
    keywords: list[str] = field(default_factory=list)

    @property
    def queries(self) -> list[str]:
        return self.keywords or [self.name]


@dataclass
class Config:
    daily_count: int
    lookback_days: int
    profile: str
    topics: list[Topic]
    sources: dict[str, bool]


def load_config(path: Path = TOPICS_PATH) -> Config:
    raw = yaml.safe_load(path.read_text()) or {}
    topics = [Topic(name=t["name"], keywords=list(t.get("keywords") or [])) for t in raw.get("topics") or []]
    if not topics:
        raise SystemExit(f"No topics defined in {path}")
    return Config(
        daily_count=int(raw.get("daily_count", 10)),
        lookback_days=int(raw.get("lookback_days", 7)),
        profile=str(raw.get("profile", "")).strip(),
        topics=topics,
        sources={k: bool(v) for k, v in (raw.get("sources") or {}).items()},
    )
