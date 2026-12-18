import pytest

from kcbot import discover, process, store
from kcbot.__main__ import parse_command
from kcbot.sources import Candidate, guess_type


@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    notes = tmp_path / "notes"
    for d in ("repos", "videos", "posts", "papers"):
        (notes / d).mkdir(parents=True)
    monkeypatch.setattr(store, "NOTES_DIR", notes)
    monkeypatch.setattr(store, "INDEX_PATH", tmp_path / "INDEX.md")
    monkeypatch.setattr(store, "SEEN_PATH", tmp_path / "state" / "seen.json")
    monkeypatch.setattr(process, "ROOT", tmp_path)
    return tmp_path


@pytest.mark.parametrize("a,b", [
    ("https://www.github.com/Foo/Bar/tree/main/src", "https://github.com/foo/bar"),
    ("https://github.com/foo/bar.git", "https://github.com/foo/bar"),
    ("https://youtu.be/abc123?si=xyz", "https://youtube.com/watch?v=abc123"),
    ("https://www.youtube.com/watch?v=abc123&feature=share", "https://youtube.com/watch?v=abc123"),
    ("https://arxiv.org/pdf/2401.00001v2.pdf", "https://arxiv.org/abs/2401.00001"),
    ("https://blog.x.com/post/?utm_source=tw", "https://blog.x.com/post"),
])
def test_normalize_url(a, b):
    assert store.normalize_url(a) == b


@pytest.mark.parametrize("url,typ", [
    ("https://github.com/foo/bar", "repo"),
    ("https://github.com/foo", "post"),
    ("https://youtu.be/abc", "video"),
    ("https://www.youtube.com/shorts/abc", "video"),
    ("https://arxiv.org/abs/2401.00001", "paper"),
    ("https://lilianweng.github.io/posts/x/", "post"),
])
def test_guess_type(url, typ):
    assert guess_type(url) == typ


def test_parse_command():
    assert parse_command("/approve 1 3 5", 10) == ("approve", [1, 3, 5])
    assert parse_command("/approve 2-4, 9, 42", 10) == ("approve", [2, 3, 4, 9])
    assert parse_command("/approve all", 3) == ("approve", [1, 2, 3])
    assert parse_command("/Reject", 3) == ("reject", [])
    assert parse_command("/add https://a.com/x and https://b.com\nbecause", 0) == ("add", ["https://a.com/x", "https://b.com"])
    assert parse_command("looks good", 3) == ("none", [])
    assert parse_command("", 3) == ("none", [])


def test_issue_roundtrip():
    from kcbot.config import Topic
    c = Candidate(title="t", url="https://github.com/a/b", type="repo", source="github", metrics={"stars": 5})
    c2 = Candidate(title="v", url="https://youtu.be/x", type="video", source="tiktok", metrics={"views": 600000})
    p = discover.Pick(candidate_id=0, type="repo", why="good", tags=["x"])
    p2 = discover.Pick(candidate_id=1, type="video", why="hot", tags=["y"])
    body = discover.issue_body("2026-12-15", [(Topic(name="A"), [(c, p)], ""), (Topic(name="B"), [(c2, p2)], "")],
                               "€0.10 of €1.00")
    data = discover.parse_issue_data(body)
    assert [d["n"] for d in data] == [1, 2] and data[1]["url"] == "https://youtu.be/x"
    assert "5 stars" in body and "600,000 views" in body and "### B" in body and "/set" in body


def test_dedupe():
    cs = [Candidate("a", "https://github.com/A/B", "repo", "github"),
          Candidate("a2", "https://github.com/a/b/", "repo", "web"),
          Candidate("c", "https://x.com/c", "post", "hn")]
    out = discover.dedupe(cs, {"https://x.com/c"})
    assert [c.title for c in out] == ["a"]


def test_post_note_and_index(tmp_repo, monkeypatch):
    monkeypatch.setattr(process, "fetch_text", lambda url: ("Great Post", "Body text about agents."))
    monkeypatch.setattr(process.llm, "structured", lambda *a, **k: process.ContentNote(
        summary_line="How agents plan", summary="S", key_takeaways=["k1", "k2"],
        for_claude_code="Use a planner.", tags=["Agents", "planning"], perspectives=["learning"]))
    path = process.process(process.Item(url="https://blog.x.com/p", why="for my paper", tags=["llm agents"]))
    fm = store.read_frontmatter(path)
    assert fm["type"] == "post" and fm["tags"] == ["llm-agents", "agents", "planning"]
    assert fm["perspectives"] == ["learning"]
    assert path.parent.name == "posts"
    text = path.read_text()
    assert "## For Claude Code" in text and "for my paper" in text
    store.rebuild_index()
    index = (tmp_repo / "INDEX.md").read_text()
    assert "Great Post" in index and "How agents plan" in index and "#planning" in index
    assert store.validate_notes() == []
    # Saving the same URL again is a no-op.
    assert process.process(process.Item(url="https://blog.x.com/p/?utm_source=a")) is None


def test_video_note_without_transcript(tmp_repo, monkeypatch):
    monkeypatch.setattr(process, "video_meta", lambda url: {"title": "Talk", "author_name": "Lab"})
    def boom(_):
        raise RuntimeError("blocked")
    monkeypatch.setattr(process, "youtube_transcript", boom)
    monkeypatch.setattr(process, "fetch_text", lambda url: ("", "description"))
    monkeypatch.setattr(process.llm, "structured", lambda *a, **k: process.ContentNote(
        summary_line="x", summary="S", key_takeaways=["k"], for_claude_code="", tags=["talk"], perspectives=["exercise"]))
    path = process.process(process.Item(url="https://youtu.be/abc"))
    fm = store.read_frontmatter(path)
    assert fm["type"] == "video" and fm["transcript"] is False and fm["channel"] == "Lab"
    assert "Transcript not available" in path.read_text()


def test_validate_catches_problems(tmp_repo):
    store.write_note({"title": "x", "url": "https://a.com", "type": "repo"}, "body",
                     tmp_repo / "notes" / "posts" / "x.md")
    problems = store.validate_notes()
    assert any("missing" in p for p in problems) and any("belongs in notes/repos" in p for p in problems)


def test_youtube_id():
    assert process.youtube_id("https://www.youtube.com/watch?v=abc&t=3") == "abc"
    assert process.youtube_id("https://youtu.be/abc?si=1") == "abc"
    assert process.youtube_id("https://youtube.com/shorts/abc") == "abc"
    assert process.youtube_id("https://vimeo.com/1") is None


ARXIV_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.01234v1</id>
    <published>{date}</published>
    <title>A  Paper
      Title</title>
    <summary>An abstract.</summary>
  </entry>
</feed>"""


def test_arxiv_parser(monkeypatch):
    import datetime as dt
    from kcbot import sources

    class R:
        text = ARXIV_SAMPLE.format(date=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        def raise_for_status(self): pass
    monkeypatch.setattr(sources.httpx, "get", lambda *a, **k: R())
    out = sources.arxiv("x", "t", 7)
    assert out[0].title == "A Paper Title" and out[0].url == "https://arxiv.org/abs/2612.01234v1"
    assert out[0].type == "paper"


def test_hackernews_parser(monkeypatch):
    from kcbot import sources

    class R:
        def raise_for_status(self): pass
        def json(self):
            return {"hits": [{"objectID": "1", "title": "Show HN", "url": "https://github.com/a/b", "points": 99},
                             {"objectID": "2", "title": "Ask HN", "url": None, "points": 50}]}
    monkeypatch.setattr(sources.httpx, "get", lambda *a, **k: R())
    out = sources.hackernews("x", "t", 7)
    assert out[0].type == "repo" and out[1].url == "https://news.ycombinator.com/item?id=2"
