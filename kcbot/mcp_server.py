"""MCP server for Better Human Knowledge.

Local (stdio):   python -m kcbot mcp                 reads this clone (notes/ and wiki/), always current
Remote data:     python -m kcbot mcp --data URL      reads a published graph.json instead of a clone
The same tools are served remotely by the Cloudflare Worker at /mcp (worker/src/mcp.js).

Read tools never change anything. `suggest_link` only queues a link for the maintainer's review, through the
same endpoint the website's "Add knowledge" form uses.
"""
from __future__ import annotations

from typing import Callable

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .config import PERSPECTIVES, ROOT, WIKI_DIR
from .knowledge import Collection

INSTRUCTIONS = (
    "Better Human Knowledge is a reviewed, crowdsourced knowledge base about living better across five "
    "perspectives: eating, sleeping, exercise, social, learning (learning includes AI and technical research). "
    "It has raw source notes (repos, videos, posts, papers) and LLM-compiled wiki pages (concepts and entities) "
    "that cite those notes. Start with search_knowledge; open results with get_item; prefer wiki pages, then "
    "follow their 'connected' sources for detail. Cite the item's url or github link when you use it. "
    "Use suggest_link only when the user asks to add something; it goes to a human review queue."
)
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _site_cfg() -> dict:
    from .site import _site_config

    return _site_config()


def create_server(load: Callable[[], Collection], submit_endpoint: str | None = None,
                  http: httpx.Client | None = None) -> MCPServer:
    server = MCPServer("better-human-knowledge", title="Better Human Knowledge", instructions=INSTRUCTIONS,
                       website_url="https://github.com/SimbaSL/knowledge_collections")

    @server.tool(annotations=READ)
    def search_knowledge(query: str, perspective: str | None = None, kind: str | None = None,
                         limit: int = 10) -> list[dict]:
        """Search notes and wiki pages by words in title, aliases, tags, summary and text.

        perspective: one of eating, sleeping, exercise, social, learning (optional filter).
        kind: "wiki" (concept and entity pages), "concept", "entity" or "note" (raw sources). Optional.
        Returns the best matches with id, title, summary, perspectives, tags and source url.
        """
        if perspective and perspective not in PERSPECTIVES:
            raise ToolError(f"perspective must be one of {', '.join(PERSPECTIVES)}")
        return load().search(query, perspective, kind, limit)

    @server.tool(annotations=READ)
    def get_item(id: str) -> dict:
        """Full markdown of one note or wiki page by its id (a path such as wiki/concepts/sleep-pressure.md),
        with its metadata and the ids of connected pages and sources."""
        item = load().get(id)
        if not item:
            raise ToolError(f"No item with id {id!r}. Use search_knowledge to find ids.")
        return item

    @server.tool(annotations=READ)
    def list_perspectives() -> list[dict]:
        """The five perspectives with how many notes and wiki pages each has, and the wiki page titles."""
        return load().perspectives()

    @server.tool(annotations=READ)
    def recent_items(perspective: str | None = None, limit: int = 20) -> list[dict]:
        """Most recently added source notes, optionally for one perspective."""
        return load().recent(perspective, limit)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False,
                                             openWorldHint=True))
    def suggest_link(url: str, note: str = "", perspectives: list[str] | None = None, name: str = "",
                     invite_code: str = "") -> dict:
        """Suggest a link for the collection. It is NOT published: it waits in the maintainer's review queue.

        note: what is useful about it. perspectives: any of eating, sleeping, exercise, social, learning.
        name: who suggests it. invite_code: needed unless the maintainer opened submissions.
        """
        endpoint = submit_endpoint if submit_endpoint is not None else _site_cfg().get("submit_endpoint", "")
        if not endpoint:
            return {"ok": False, "error": "Suggestions aren't switched on for this collection yet. Comment "
                    "`/suggest URL` on https://github.com/SimbaSL/knowledge_collections/issues/1 instead."}
        client = http or httpx.Client(timeout=20)
        r = client.post(endpoint, json={"url": url, "note": note, "perspectives": perspectives or [],
                                        "name": name, "code": invite_code, "via": "mcp"})
        try:
            return r.json()
        except ValueError:
            return {"ok": False, "error": f"Endpoint answered {r.status_code}"}

    @server.resource("knowledge://wiki/index", mime_type="text/markdown",
                     description="Wiki index: every concept and entity page, grouped by perspective")
    def wiki_index() -> str:
        p = WIKI_DIR / "index.md"
        return p.read_text(encoding="utf-8") if p.exists() else "No wiki index in this copy."

    @server.resource("knowledge://index", mime_type="text/markdown",
                     description="INDEX.md: one line per raw source note")
    def notes_index() -> str:
        p = ROOT / "INDEX.md"
        return p.read_text(encoding="utf-8") if p.exists() else "No INDEX.md in this copy."

    return server


def cached(load: Callable[[], Collection], seconds: float) -> Callable[[], Collection]:
    import time

    state: dict = {}

    def get() -> Collection:
        if "c" not in state or time.monotonic() - state["t"] > seconds:
            state["c"], state["t"] = load(), time.monotonic()
        return state["c"]

    return get


def main(data_url: str | None = None) -> None:
    # A clone is re-read at most every 10 s (cheap, and picks up `git pull`); a URL every 5 minutes.
    load = cached(lambda: Collection.remote(data_url), 300) if data_url else cached(Collection.local, 10)
    create_server(load).run("stdio")
