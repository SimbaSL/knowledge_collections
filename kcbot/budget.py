"""Daily spend cap, measured from the usage the API reports on every response."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import config

# USD per million tokens: (input, output). Cache writes bill 1.25x input and cache reads 0.1x input.
# Unknown models are priced as Opus to stay on the safe side.
PRICES_USD_PER_MTOK = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
WEB_SEARCH_USD = 10.0 / 1000  # per search
CACHE_WRITE_MULT, CACHE_READ_MULT = 1.25, 0.1


class BudgetExceeded(RuntimeError):
    pass


def price(model: str) -> tuple[float, float]:
    for key, p in PRICES_USD_PER_MTOK.items():
        if model.startswith(key):
            return p
    return PRICES_USD_PER_MTOK["claude-opus-5-5"]


def usage_cost_usd(model: str, usage) -> float:
    """Cost of one response from its `usage` object (SDK object or dict)."""
    g = (lambda k: (usage.get(k) if isinstance(usage, dict) else getattr(usage, k, None)) or 0)
    pin, pout = price(model)
    cost = (
        g("input_tokens") * pin
        + g("cache_creation_input_tokens") * pin * CACHE_WRITE_MULT
        + g("cache_read_input_tokens") * pin * CACHE_READ_MULT
        + g("output_tokens") * pout
    ) / 1_000_000
    stu = g("server_tool_use")
    if stu:
        n = stu.get("web_search_requests", 0) if isinstance(stu, dict) else getattr(stu, "web_search_requests", 0)
        cost += (n or 0) * WEB_SEARCH_USD
    return cost


def estimate_usd(model: str, prompt_chars: int, max_output_tokens: int, searches: int = 0) -> float:
    """Upper-bound guess used before a call; ~3.5 chars per token, output assumed large."""
    pin, pout = price(model)
    return (prompt_chars / 3.5 * pin + max_output_tokens * pout) / 1_000_000 + searches * WEB_SEARCH_USD


@dataclass
class Budget:
    cap_eur: float
    usd_to_eur: float = 0.92
    path: Path = field(default_factory=lambda: config.USAGE_PATH)
    topic: str | None = None
    topic_cap_eur: float | None = None

    # ----- persistence -----
    def _load(self) -> dict:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Keep 60 days of history.
        keep = sorted(data)[-60:]
        self.path.write_text(json.dumps({k: data[k] for k in keep}, indent=1, sort_keys=True) + "\n")

    @staticmethod
    def today() -> str:
        return dt.datetime.now(dt.timezone.utc).date().isoformat()

    def _day(self) -> dict:
        return self._load().get(self.today(), {"eur": 0.0, "calls": 0, "by_topic": {}})

    # ----- queries -----
    def spent_eur(self, topic: str | None = None) -> float:
        day = self._day()
        return float(day["by_topic"].get(topic, 0.0) if topic else day["eur"])

    def remaining_eur(self) -> float:
        left = self.cap_eur - self.spent_eur()
        if self.topic and self.topic_cap_eur is not None:
            left = min(left, self.topic_cap_eur - self.spent_eur(self.topic))
        return max(0.0, left)

    def check(self, estimate_usd_: float, what: str = "call") -> None:
        need = estimate_usd_ * self.usd_to_eur
        left = self.remaining_eur()
        if need > left:
            scope = f"topic '{self.topic}'" if self.topic and self.topic_cap_eur is not None else "today"
            raise BudgetExceeded(f"{what} needs ~€{need:.3f} but only €{left:.3f} is left for {scope}")

    # ----- recording -----
    def record_usd(self, usd: float, label: str = "") -> float:
        eur = usd * self.usd_to_eur
        data = self._load()
        day = data.setdefault(self.today(), {"eur": 0.0, "calls": 0, "by_topic": {}})
        day["eur"] = round(day["eur"] + eur, 6)
        day["calls"] += 1
        key = self.topic or "_saving"
        day["by_topic"][key] = round(day["by_topic"].get(key, 0.0) + eur, 6)
        self._save(data)
        return eur

    def record(self, model: str, usage, label: str = "") -> float:
        return self.record_usd(usage_cost_usd(model, usage), label)

    @contextlib.contextmanager
    def scope(self, topic: str | None, topic_cap_eur: float | None = None):
        prev = (self.topic, self.topic_cap_eur)
        self.topic, self.topic_cap_eur = topic, topic_cap_eur
        try:
            yield self
        finally:
            self.topic, self.topic_cap_eur = prev

    def summary(self) -> str:
        day = self._day()
        return f"€{day['eur']:.3f} of €{self.cap_eur:.2f} used today ({day['calls']} calls)"


_current: Budget | None = None


def current() -> Budget:
    """The process-wide budget, created from config.yaml on first use."""
    global _current
    if _current is None:
        try:
            cfg = config.load_config()
            _current = Budget(cfg.daily_cap_eur, cfg.usd_to_eur)
        except SystemExit:  # no topics yet; still enforce the default cap
            _current = Budget(1.0)
    return _current


def set_current(b: Budget | None) -> None:
    global _current
    _current = b
