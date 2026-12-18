import json

import pytest

from kcbot import __main__ as cli
from kcbot import budget, site, store, wiki


@pytest.fixture
def repo(tmp_path, monkeypatch):
    notes = tmp_path / "notes"
    (notes / "posts").mkdir(parents=True)
    monkeypatch.setattr(store, "NOTES_DIR", notes)
    monkeypatch.setattr(wiki, "ROOT", tmp_path)
    monkeypatch.setattr(wiki, "WIKI_DIR", tmp_path / "wiki")
    monkeypatch.setattr(wiki, "QUEUE_PATH", tmp_path / "state" / "wiki_queue.json")
    monkeypatch.setattr(site, "ROOT", tmp_path)
    monkeypatch.setattr(site, "CONFIG_PATH", tmp_path / "config.yaml")
    (tmp_path / "config.yaml").write_text("site:\n  title: Test Site\n  submit_endpoint: https://w.example/suggest\n")
    return tmp_path


def note(repo, slug, title, persp):
    p = repo / "notes" / "posts" / f"2026-12-18-{slug}.md"
    p.write_text(f"---\ntitle: {title}\nurl: https://example.com/{slug}\ntype: post\ntags: [t]\n"
                 f"date: 2026-12-18\nsummary_line: About {title}\nperspectives: {json.dumps(persp)}\n---\n\n"
                 f"## Summary\n{title}\n\n<details><summary>Full text</summary>long</details>\n")
    return p


def update(*pages):
    return wiki.WikiUpdate(pages=[wiki.PageUpdate(**p) for p in pages])


PAGE = dict(kind="concept", title="Sleep pressure", aliases=["adenosine"], summary_line="Why we get sleepy",
            perspectives=["sleeping"], body="Adenosine builds up while awake.", related=["Caffeine"])
CAFFEINE = dict(kind="entity", title="Caffeine", aliases=[], summary_line="A stimulant",
                perspectives=["sleeping", "eating"], body="Blocks adenosine receptors.", related=["Sleep pressure"])


def test_apply_update_creates_pages_index_and_log(repo):
    n1 = note(repo, "coffee", "Coffee and sleep", ["sleeping"])
    written = wiki.apply_update(n1, store.read_frontmatter(n1), update(PAGE, CAFFEINE))
    assert [p.relative_to(repo).as_posix() for p in written] == [
        "wiki/concepts/sleep-pressure.md", "wiki/entities/caffeine.md"]
    text = written[0].read_text()
    fm = store.read_frontmatter(written[0])
    assert fm["sources"] == ["notes/posts/2026-12-18-coffee.md"] and fm["aliases"] == ["adenosine"]
    assert "[Caffeine](../entities/caffeine.md)" in text  # related link to a page from the same update
    assert "[Coffee and sleep](../../notes/posts/2026-12-18-coffee.md)" in text
    index = (repo / "wiki" / "index.md").read_text()
    assert "## Sleeping (2)" in index and "## Eating (1)" in index
    log = (repo / "wiki" / "log.md").read_text()
    assert "ingest | Coffee and sleep" in log and "created: [sleep-pressure]" in log
    # The raw note is never edited.
    assert "<details>" in n1.read_text()


def test_second_source_updates_existing_page_by_alias(repo):
    n1 = note(repo, "coffee", "Coffee and sleep", ["sleeping"])
    wiki.apply_update(n1, store.read_frontmatter(n1), update(PAGE))
    n2 = note(repo, "naps", "Napping", ["sleeping", "exercise"])
    again = dict(PAGE, title="Adenosine", aliases=[], perspectives=["exercise"], body="New body.", related=[])
    written = wiki.apply_update(n2, store.read_frontmatter(n2), update(again))
    assert written == [repo / "wiki" / "concepts" / "sleep-pressure.md"]
    fm = store.read_frontmatter(written[0])
    assert fm["title"] == "Sleep pressure" and len(fm["sources"]) == 2
    assert fm["perspectives"] == ["sleeping", "exercise"]
    assert "updated: [sleep-pressure]" in (repo / "wiki" / "log.md").read_text()
    assert len(wiki.all_pages()) == 1


def test_candidates_match_titles_and_aliases(repo):
    n1 = note(repo, "coffee", "Coffee and sleep", ["sleeping"])
    wiki.apply_update(n1, store.read_frontmatter(n1), update(PAGE, CAFFEINE))
    found = wiki.candidates_for("Too much CAFFEINE late", wiki.all_pages())
    assert [fm["title"] for _, fm, _ in found] == ["Caffeine"]
    assert [fm["title"] for _, fm, _ in wiki.candidates_for("adenosine!", wiki.all_pages())] == ["Sleep pressure"]


def test_budget_exceeded_queues_and_pending_retries(repo, monkeypatch):
    n1 = note(repo, "coffee", "Coffee and sleep", ["sleeping"])

    def broke(path):
        raise budget.BudgetExceeded("cap reached")

    monkeypatch.setattr(wiki, "ingest", broke)
    cli.compile_wiki(n1)
    assert json.loads(wiki.QUEUE_PATH.read_text()) == ["notes/posts/2026-12-18-coffee.md"]
    seen = []
    monkeypatch.setattr(wiki, "ingest", lambda p: seen.append(p) or [])
    assert wiki.take_queue() == [n1]
    assert wiki.take_queue() == []
    cli.compile_wiki(n1)
    assert seen == [n1]


def test_site_graph(repo):
    n1 = note(repo, "coffee", "Coffee and sleep", ["sleeping"])
    wiki.apply_update(n1, store.read_frontmatter(n1), update(PAGE, CAFFEINE))
    out = site.build(repo / "site" / "data")
    data = json.loads(out.read_text())
    assert data["site"]["title"] == "Test Site" and data["site"]["submit_endpoint"].endswith("/suggest")
    kinds = sorted(n["kind"] for n in data["nodes"])
    assert kinds.count("perspective") == 5 and kinds.count("note") == 1
    note_node = next(n for n in data["nodes"] if n["kind"] == "note")
    assert note_node["id"] == "notes/posts/2026-12-18-coffee.md" and "<details>" not in note_node["body"]
    links = {(l["source"], l["target"], l["kind"]) for l in data["links"]}
    assert ("wiki/concepts/sleep-pressure.md", "notes/posts/2026-12-18-coffee.md", "source") in links
    assert ("wiki/concepts/sleep-pressure.md", "wiki/entities/caffeine.md", "related") in links
    assert ("wiki/entities/caffeine.md", "p:eating", "perspective") in links
    ids = {n["id"] for n in data["nodes"]}
    assert all(l["source"] in ids and l["target"] in ids for l in data["links"])
