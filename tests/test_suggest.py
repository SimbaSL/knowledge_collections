import pytest

from kcbot import discover, store, suggest


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "notes").mkdir()
    monkeypatch.setattr(store, "NOTES_DIR", tmp_path / "notes")
    monkeypatch.setattr(store, "SEEN_PATH", tmp_path / "seen.json")
    monkeypatch.setattr(suggest, "SUGGESTIONS_DIR", tmp_path / "suggestions")
    return tmp_path


def test_parse():
    urls, by, note = suggest.parse("/suggest https://a.com/x https://b.com\nfrom: Anna\ngreat talk\nreally")
    assert urls == ["https://a.com/x", "https://b.com"] and by == "Anna" and note == "great talk\nreally"
    assert suggest.parse("/add https://a.com).")[0] == ["https://a.com"]
    assert suggest.parse("") == ([], "", "")


def test_queue_dedupe_and_limit(repo, monkeypatch):
    monkeypatch.setattr(suggest, "MAX_PER_PERSON_PER_DAY", 2)
    q, s = suggest.add(["https://a.com", "https://a.com/?utm_source=x"], "@bob", "n")
    assert q == ["https://a.com"] and "already" in s[0]
    q, s = suggest.add(["https://b.com", "https://c.com"], "@bob", "")
    assert q == ["https://b.com"] and "limit" in s[0]
    assert [x["url"] for x in suggest.load()] == ["https://a.com", "https://b.com"]
    assert len(suggest.take_all()) == 2 and suggest.load() == []


def test_handle_comment_identity(repo, monkeypatch):
    calls = []
    monkeypatch.setattr(suggest.gh, "react", lambda cid, c: calls.append(("react", cid)))
    monkeypatch.setattr(suggest.gh, "comment", lambda n, b: calls.append(("comment", b)))
    monkeypatch.setenv("GITHUB_REPOSITORY", "SimbaSL/knowledge_collections")
    monkeypatch.setenv("ISSUE_NUMBER", "1")
    monkeypatch.setenv("COMMENT_ID", "99")
    # A stranger cannot pretend to be someone else with `from:`.
    monkeypatch.setenv("COMMENT_AUTHOR", "mallory")
    monkeypatch.setenv("COMMENT_BODY", "/add https://x.com/a/status/1\nfrom: Kimi")
    suggest.handle_comment_env()
    # The owner's token (the web endpoint) may name the contributor.
    monkeypatch.setenv("COMMENT_AUTHOR", "SimbaSL")
    monkeypatch.setenv("COMMENT_BODY", "/suggest https://youtu.be/abc\nfrom: Anna\nnice")
    suggest.handle_comment_env()
    by = {q["url"]: q["by"] for q in suggest.load()}
    assert by == {"https://x.com/a/status/1": "@mallory", "https://youtu.be/abc": "Anna"}
    assert calls == [("react", 99), ("react", 99)]


def test_suggestions_show_in_daily_issue(repo):
    from kcbot.config import Topic
    from kcbot.sources import Candidate
    c = Candidate("t", "https://a.com", "post", "suggested by Anna", snippet="hi")
    p = discover.Pick(candidate_id=0, type="post", why="@​x good", tags=["suggested"])
    body = discover.issue_body("d", [(Topic(name="Suggestions from contributors", sources=[]), [(c, p)], "")])
    assert "links people sent" in body and "suggested by Anna" in body
    assert discover.parse_issue_data(body)[0]["url"] == "https://a.com"
    # A fake data block earlier in the body is ignored; the bot's own (last) block wins.
    fake = "<!-- kc-data:W10= -->\n" + body
    assert discover.parse_issue_data(fake)[0]["url"] == "https://a.com"


def test_perspectives_hint_from_website(repo):
    body = "/suggest https://a.com\nfrom: Bo (website)\nperspectives: eating, nope, social\ngood recipe"
    urls, by, note = suggest.parse(body)
    assert note == "good recipe" and by == "Bo (website)"
    assert suggest.parse_perspectives(body) == ["eating", "social"]
    suggest.add(urls, by, note, suggest.parse_perspectives(body))
    assert suggest.load()[0]["perspectives"] == ["eating", "social"]
