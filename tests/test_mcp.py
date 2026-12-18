import asyncio
import json

import httpx
from mcp import Client

from kcbot import knowledge, mcp_server

GRAPH = {
    "site": {"repo": "SimbaSL/knowledge_collections"},
    "nodes": [
        {"id": "p:sleeping", "kind": "perspective", "title": "Sleeping", "perspectives": ["sleeping"]},
        {"id": "wiki/concepts/sleep-pressure.md", "kind": "concept", "title": "Sleep pressure",
         "aliases": ["adenosine"], "summary": "Why we get sleepy", "perspectives": ["sleeping"],
         "body": "Adenosine builds up."},
        {"id": "notes/posts/2026-12-18-coffee.md", "kind": "note", "type": "post", "title": "Coffee and sleep",
         "summary": "Late coffee cuts deep sleep", "tags": ["caffeine"], "perspectives": ["sleeping", "eating"],
         "url": "https://example.com/c", "date": "2026-12-18", "body": "Caffeine blocks adenosine."},
    ],
    "links": [
        {"source": "wiki/concepts/sleep-pressure.md", "target": "notes/posts/2026-12-18-coffee.md", "kind": "source"},
        {"source": "wiki/concepts/sleep-pressure.md", "target": "p:sleeping", "kind": "perspective"},
    ],
}


def coll():
    return knowledge.Collection(GRAPH)


def test_score_parity():
    # Same expected value as worker/test/mcp.test.js
    assert knowledge.score(GRAPH["nodes"][1], "adenosine") == 16.2


def test_collection_queries():
    c = coll()
    assert [h["id"] for h in c.search("adenosine")] == ["wiki/concepts/sleep-pressure.md",
                                                         "notes/posts/2026-12-18-coffee.md"]
    assert [h["id"] for h in c.search("adenosine", kind="note")] == ["notes/posts/2026-12-18-coffee.md"]
    assert [h["id"] for h in c.search("adenosine", perspective="eating")] == ["notes/posts/2026-12-18-coffee.md"]
    assert c.search("zzz") == []
    item = c.get("wiki/concepts/sleep-pressure.md")
    assert item["connected"][0]["relation"] == "source" and "blob/main/wiki" in item["github"]
    assert next(p for p in c.perspectives() if p["perspective"] == "eating")["notes"] == 1
    assert [r["title"] for r in c.recent()] == ["Coffee and sleep"]


def run(coro):
    return asyncio.run(coro)


def test_mcp_server_tools_and_suggest():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "message": "Thanks Anna! Sent for review."})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    server = mcp_server.create_server(coll, submit_endpoint="https://w.example/suggest", http=http)

    async def go():
        async with Client(server) as cl:
            tools = {t.name: t for t in (await cl.list_tools()).tools}
            assert set(tools) == {"search_knowledge", "get_item", "list_perspectives", "recent_items", "suggest_link"}
            assert tools["search_knowledge"].annotations.read_only_hint
            assert not tools["suggest_link"].annotations.read_only_hint
            r = await cl.call_tool("search_knowledge", {"query": "adenosine", "kind": "wiki"})
            assert "sleep-pressure" in r.content[0].text
            r = await cl.call_tool("get_item", {"id": "nope.md"})
            assert r.is_error
            r = await cl.call_tool("search_knowledge", {"query": "x", "perspective": "nope"})
            assert r.is_error and "perspective must be one of" in r.content[0].text
            r = await cl.call_tool("suggest_link", {"url": "https://a.com", "invite_code": "abc",
                                                    "perspectives": ["eating"]})
            assert not r.is_error and "Sent for review" in r.content[0].text

    run(go())
    assert sent == [{"url": "https://a.com", "note": "", "perspectives": ["eating"], "name": "", "code": "abc",
                     "via": "mcp"}]


def test_suggest_without_endpoint_points_to_inbox():
    server = mcp_server.create_server(coll, submit_endpoint="")

    async def go():
        async with Client(server) as cl:
            r = await cl.call_tool("suggest_link", {"url": "https://a.com"})
            assert "issues/1" in r.content[0].text

    run(go())
