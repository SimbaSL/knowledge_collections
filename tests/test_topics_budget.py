import datetime as dt

import pytest

from kcbot import budget, config, papers, topics
from kcbot.config import Criteria, Topic
from kcbot.sources import Candidate, passes

NOW = dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc)


def cand(**metrics):
    return Candidate("t", "https://x.com/1", "video", "tiktok", metrics=metrics, published="2026-12-15T01:00:00Z")


def test_criteria_any_all_and_window():
    crit = Criteria(window_hours=24, min_views=500_000, min_likes=10_000, match="any")
    assert passes(cand(views=600_000, likes=10), crit, NOW)
    assert passes(cand(views=10, likes=20_000), crit, NOW)
    assert not passes(cand(views=10, likes=10), crit, NOW)
    crit.match = "all"
    assert not passes(cand(views=600_000, likes=10), crit, NOW)
    assert passes(cand(views=600_000, likes=20_000), crit, NOW)
    old = cand(views=10**7)
    old.published = "2026-12-10T00:00:00Z"
    assert not passes(old, crit, NOW)
    assert passes(Candidate("p", "https://b.com", "post", "web"), crit, NOW)  # no metrics: not filtered


@pytest.fixture
def topics_dir(tmp_path, monkeypatch):
    d = tmp_path / "topics"
    monkeypatch.setattr(config, "TOPICS_DIR", d)
    Topic(name="Bachata", keywords=["bachata"], sources=["tiktok"]).save(d)
    return d


def test_set_command(topics_dir):
    msg = topics.apply_set_command('bachata min_views=300_000 window_hours=48 match=all '
                                   'sources=tiktok,instagram ranking="only sensual bachata" budget_eur=0.4')
    assert "Updated **Bachata**" in msg
    t = config.load_topics(topics_dir)[0]
    assert t.criteria.min_views == 300_000 and t.criteria.window_hours == 48 and t.criteria.match == "all"
    assert t.sources == ["tiktok", "instagram"] and t.ranking == "only sensual bachata" and t.budget_eur == 0.4
    topics.apply_set_command("Bachata min_views=none")
    assert config.load_topics(topics_dir)[0].criteria.min_views is None
    with pytest.raises(ValueError):
        topics.apply_set_command("bachata sources=myspace")
    with pytest.raises(ValueError):
        topics.apply_set_command("salsa min_views=1")


FORM = """### Topic name

Bachata

### Keywords

bachata
bachatasensual

### Sources

- [ ] github
- [x] instagram
- [x] tiktok

### Time window (hours)

24

### Minimum views

500000

### Minimum likes

10000

### Minimum GitHub stars

_No response_

### Match

any

### Ranking criteria

Bachata songs and dance videos only.

### Daily budget (EUR)

0.40
"""


def test_issue_form():
    t = topics.topic_from_form(FORM)
    assert t.name == "Bachata" and t.keywords == ["bachata", "bachatasensual"]
    assert t.sources == ["instagram", "tiktok"]
    assert t.criteria.window_hours == 24 and t.criteria.min_views == 500000 and t.criteria.min_stars is None
    assert t.ranking.startswith("Bachata") and t.budget_eur == 0.4


def test_wizard(topics_dir, monkeypatch):
    answers = iter(["Salsa", "exercise,social", "salsa, salsaon2", "tiktok,youtube", "24", "200000", "5000", "", "", "all",
                    "Only on2", "3", "0.2"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    path = topics.wizard()
    t = config.Topic.from_dict(__import__("yaml").safe_load(open(path)))
    assert t.keywords == ["salsa", "salsaon2"] and t.criteria.min_likes == 5000 and t.criteria.match == "all"
    assert t.picks == 3 and t.budget_eur == 0.2 and t.perspectives == ["exercise", "social"]


def test_budget_records_and_blocks(tmp_path):
    b = budget.Budget(cap_eur=1.0, usd_to_eur=1.0, path=tmp_path / "u.json")
    usage = {"input_tokens": 100_000, "output_tokens": 10_000, "server_tool_use": {"web_search_requests": 5}}
    cost = budget.usage_cost_usd("claude-opus-5-5", usage)
    assert cost == pytest.approx(0.4 + 0.2 + 0.05)
    with b.scope("bachata", 0.5):
        b.record("claude-opus-5-5", usage)
        assert b.remaining_eur() == 0  # topic cap 0.5 already passed
        with pytest.raises(budget.BudgetExceeded):
            b.check(0.01)
    assert b.spent_eur() == pytest.approx(0.65) and b.remaining_eur() == pytest.approx(0.35)
    b.check(0.3)
    with pytest.raises(budget.BudgetExceeded):
        b.check(0.5)


def test_llm_call_is_blocked_when_over_budget(tmp_path, monkeypatch):
    from kcbot import llm, process
    b = budget.Budget(cap_eur=0.0001, path=tmp_path / "u.json")
    budget.set_current(b)
    monkeypatch.setattr(llm, "client", lambda: (_ for _ in ()).throw(AssertionError("must not call the API")))
    try:
        with pytest.raises(budget.BudgetExceeded):
            llm.structured("s", "p" * 1000, process.ContentNote)
    finally:
        budget.set_current(None)


def test_institution_filter(monkeypatch):
    monkeypatch.setattr(papers, "affiliations", lambda url: "Jane Doe Google DeepMind, London" if url.endswith("1") else
                        "John Roe, University of Nowhere")
    cs = [Candidate("a", "https://arxiv.org/abs/2612.00001", "paper", "arxiv"),
          Candidate("b", "https://arxiv.org/abs/2612.00002", "paper", "arxiv"),
          Candidate("c", "https://arxiv.org/abs/2612.00003", "paper", "hf_papers", meta={"organization": "OpenAI"}),
          Candidate("d", "https://blog.com", "post", "web")]
    kept = papers.filter_by_institution(cs, ["OpenAI", "Google DeepMind", "MIT"])
    assert [c.title for c in kept] == ["a", "c", "d"] and kept[0].meta["institution"] == "Google DeepMind"
    assert papers.match_institution("Submitted by MITRE Corp", ["MIT"]) is None


def test_pending_queue(tmp_path, monkeypatch):
    import kcbot.__main__ as cli
    from kcbot import store
    monkeypatch.setattr(cli, "PENDING_PATH", tmp_path / "pending.json")
    monkeypatch.setattr(store, "rebuild_index", lambda: None)
    calls = []

    def fake(item):
        calls.append(item.url)
        raise budget.BudgetExceeded("over")
    monkeypatch.setattr(cli, "process", fake)
    saved, failed = cli.run_items([cli.Item(url="https://a.com"), cli.Item(url="https://b.com")])
    assert calls == ["https://a.com"] and not failed and all("queued" in s for s in saved)
    assert [i.url for i in cli.load_pending()] == ["https://a.com", "https://b.com"]


def test_example_topics_load():
    cfg = config.load_config()
    names = {t.name for t in cfg.topics}
    assert {"Bachata", "LLM agents", "LLM and agent papers"} <= names
    assert sum(cfg.picks_for(t) for t in cfg.topics) == cfg.daily_count


def test_affiliations_parse(monkeypatch):
    html = ('<div class="ltx_authors"><span class="ltx_creator">Ada <span class="ltx_role_affiliation">'
            'Google&nbsp;DeepMind</span></span></div><div class="ltx_abstract">Abstract</div>')

    class R:
        is_success = True
        text = html
    monkeypatch.setattr(papers.httpx, "get", lambda *a, **k: R())
    assert "Google DeepMind" in papers.affiliations("https://arxiv.org/abs/2612.00001")
    assert papers.affiliations("https://blog.com/x") == ""
