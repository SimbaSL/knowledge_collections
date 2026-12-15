import datetime as dt

from kcbot import process, sources, topics
from kcbot.config import Topic

NOW = dt.datetime.now(dt.timezone.utc)
RFC = NOW.strftime("%a, %d %b %Y %H:%M:%S +0000")
OLD = (NOW - dt.timedelta(days=30)).strftime("%a, %d %b %Y %H:%M:%S +0000")

FEED = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>Lab Blog</title>
<item><title>New agent framework</title><link>https://lab.ai/agents</link><pubDate>{RFC}</pubDate>
<description>&lt;p&gt;We release an LLM agent toolkit&lt;/p&gt;</description></item>
<item><title>Office party</title><link>https://lab.ai/party</link><pubDate>{RFC}</pubDate><description>cake</description></item>
<item><title>Old agent post</title><link>https://lab.ai/old</link><pubDate>{OLD}</pubDate><description>agent</description></item>
</channel></rss>"""


class Resp:
    def __init__(self, content=b"", js=None):
        self.content, self._js, self.text = content, js, content.decode() if content else ""
        self.is_success = True

    def raise_for_status(self):
        pass

    def json(self):
        return self._js


def test_rss_filters_keywords_and_age(monkeypatch):
    monkeypatch.setattr(sources.httpx, "get", lambda *a, **k: Resp(FEED.encode()))
    t = Topic(name="News", keywords=["agent"], feeds=["https://lab.ai/feed"])
    out = sources.rss(t, days=2)
    assert [c.url for c in out] == ["https://lab.ai/agents"]
    assert out[0].meta["site"] == "Lab Blog" and "toolkit" in out[0].snippet
    t.keywords = []
    assert len(sources.rss(t, days=2)) == 2  # no keywords: take every recent entry


def test_news(monkeypatch):
    captured = {}

    def get(url, **k):
        captured.update(k["params"])
        return Resp(FEED.encode())
    monkeypatch.setattr(sources.httpx, "get", get)
    out = sources.news("llm agents", "News", 2)
    assert captured["q"] == "llm agents when:2d" and out[0].source == "news" and out[0].type == "post"


def test_x_posts(monkeypatch):
    monkeypatch.setenv("X_BEARER_TOKEN", "t")
    captured = {}

    def get(url, **k):
        captured.update(k["params"])
        return Resp(js={
            "data": [
                {"id": "1", "author_id": "u", "text": "New paper https://t.co/x", "created_at": "2026-12-15T00:00:00Z",
                 "public_metrics": {"like_count": 900, "retweet_count": 50, "reply_count": 3, "impression_count": 10**5},
                 "entities": {"urls": [{"expanded_url": "https://arxiv.org/abs/2612.00001"}]}},
                {"id": "2", "author_id": "u", "text": "Just a thought", "public_metrics": {"like_count": 10}},
            ],
            "includes": {"users": [{"id": "u", "username": "karpathy"}]}})
    monkeypatch.setattr(sources.httpx, "get", get)
    t = Topic(name="News", keywords=["llm agents", "rag"], accounts=["karpathy", "OpenAI"])
    out = sources.x_posts(t, 2)
    assert '("llm agents" OR rag)' in captured["query"] and "from:karpathy OR from:OpenAI" in captured["query"]
    assert out[0].url == "https://arxiv.org/abs/2612.00001" and out[0].type == "paper"
    assert out[0].meta["post"] == "https://x.com/karpathy/status/1" and out[0].metrics["likes"] == 900
    assert out[1].url == "https://x.com/karpathy/status/2"


def test_x_posts_without_token(monkeypatch):
    monkeypatch.delenv("X_BEARER_TOKEN", raising=False)
    assert sources.x_posts(Topic(name="n"), 1) == []


def test_x_post_text(monkeypatch):
    monkeypatch.setattr(process.httpx, "get", lambda *a, **k: Resp(
        js={"author_name": "Andrej", "html": "<blockquote><p>Agents are <a>cool</a></p></blockquote>"}))
    assert process.fetch_text("https://x.com/karpathy/status/1") == ("Andrej on X", "Agents are cool")


def test_form_with_feeds_sites_accounts():
    body = """### Topic name

AI news

### Keywords

LLM

### Sources

- [x] rss
- [x] x
- [x] web_search

### RSS feeds

https://a.com/rss
https://b.substack.com/feed

### Websites to search

openai.com
deepmind.google

### X accounts

@karpathy
OpenAI

### Minimum reposts

100
"""
    t = topics.topic_from_form(body)
    assert t.sources == ["rss", "x", "web_search"]
    assert t.feeds == ["https://a.com/rss", "https://b.substack.com/feed"]
    assert t.sites == ["openai.com", "deepmind.google"] and t.accounts == ["karpathy", "OpenAI"]
    assert t.criteria.min_reposts == 100
