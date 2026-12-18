"""Read-only query layer over the collection, shared by the MCP server and tests.

Works on the same graph data the website uses (`site.graph_data()` from a local clone, or the published
`graph.json`), so every client sees the same notes, wiki pages, perspectives and links.
The Cloudflare Worker's remote MCP endpoint (worker/src/mcp.js) implements the same scoring in JS.
"""
from __future__ import annotations

import json
import re
import urllib.request

from .config import PERSPECTIVES

WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#.-]*")
KINDS = ("note", "concept", "entity")


def terms(text: str) -> list[str]:
    return [w.strip(".-") for w in WORD_RE.findall((text or "").lower()) if len(w.strip(".-")) > 1]


def score(node: dict, query: str) -> float:
    q = query.strip().lower()
    words = terms(q)
    if not words:
        return 0.0
    title = str(node.get("title", "")).lower()
    names = " ".join([title, *map(str, node.get("aliases") or [])]).lower()
    tags = " ".join(map(str, node.get("tags") or [])).lower()
    summary = str(node.get("summary", "")).lower()
    body = str(node.get("body", "")).lower()
    s = 0.0
    for w in words:
        s += 5 * (w in names) + 3 * (w in tags) + 2 * (w in summary) + min(body.count(w), 3) * 0.5
    if q in names:
        s += 8
    elif q in summary or q in body:
        s += 3
    # Every word should matter: penalise results that match only some of a multi-word query.
    matched = sum(1 for w in words if w in f"{names} {tags} {summary} {body}")
    s *= matched / len(words)
    if node.get("kind") in ("concept", "entity"):
        s *= 1.2  # compiled pages first: they already synthesise several sources
    return round(s, 2)


def brief(node: dict) -> dict:
    out = {k: node[k] for k in ("id", "kind", "type", "title", "summary", "perspectives", "tags", "url", "date",
                                "updated") if node.get(k)}
    return out


class Collection:
    def __init__(self, data: dict):
        self.data = data
        self.nodes = [n for n in data.get("nodes", []) if n.get("kind") != "perspective"]
        self.by_id = {n["id"]: n for n in self.nodes}
        self.links = data.get("links", [])

    @classmethod
    def local(cls) -> "Collection":
        from . import site

        return cls(site.graph_data())

    @classmethod
    def remote(cls, url: str) -> "Collection":
        with urllib.request.urlopen(url, timeout=30) as r:  # noqa: S310 (https URL from config)
            return cls(json.loads(r.read().decode("utf-8")))

    def search(self, query: str, perspective: str | None = None, kind: str | None = None,
               limit: int = 10) -> list[dict]:
        hits = []
        for n in self.nodes:
            if perspective and perspective not in (n.get("perspectives") or []):
                continue
            if kind == "wiki" and n["kind"] not in ("concept", "entity"):
                continue
            if kind in KINDS and n["kind"] != kind:
                continue
            sc = score(n, query)
            if sc > 0:
                hits.append({**brief(n), "score": sc})
        hits.sort(key=lambda h: (-h["score"], h["title"].lower()))
        return hits[:max(1, min(limit, 50))]

    def connected(self, node_id: str) -> list[dict]:
        out = []
        for l in self.links:
            if l.get("kind") == "perspective":
                continue
            other = l["target"] if l["source"] == node_id else l["source"] if l["target"] == node_id else None
            if other and other in self.by_id:
                o = self.by_id[other]
                out.append({"id": other, "title": o["title"], "kind": o["kind"], "relation": l["kind"]})
        return out

    def get(self, node_id: str) -> dict | None:
        n = self.by_id.get(node_id.strip().lstrip("/"))
        if not n:
            return None
        repo = self.data.get("site", {}).get("repo", "")
        return {**brief(n), "aliases": n.get("aliases") or [], "body": n.get("body", ""),
                "connected": self.connected(n["id"]),
                "github": f"https://github.com/{repo}/blob/main/{n['id']}" if repo else ""}

    def perspectives(self) -> list[dict]:
        out = []
        for p in PERSPECTIVES:
            members = [n for n in self.nodes if p in (n.get("perspectives") or [])]
            wiki = sorted((n for n in members if n["kind"] != "note"), key=lambda n: n["title"].lower())
            out.append({"perspective": p, "notes": sum(1 for n in members if n["kind"] == "note"),
                        "wiki_pages": len(wiki), "pages": [{"id": n["id"], "title": n["title"]} for n in wiki[:50]]})
        return out

    def recent(self, perspective: str | None = None, limit: int = 20) -> list[dict]:
        items = [n for n in self.nodes if n["kind"] == "note"
                 and (not perspective or perspective in (n.get("perspectives") or []))]
        items.sort(key=lambda n: str(n.get("date", "")), reverse=True)
        return [brief(n) for n in items[:max(1, min(limit, 100))]]
