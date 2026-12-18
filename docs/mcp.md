# Use the collection over MCP

Better Human Knowledge is MCP-native: any MCP client (Claude Code, Claude Desktop, claude.ai connectors,
Cursor, other agents) can search it, read notes and wiki pages, and suggest new links. Two servers expose
the same tools, so pick whichever fits.

| Tool | What it does | Changes anything? |
|---|---|---|
| `search_knowledge(query, perspective?, kind?, limit?)` | Ranked search over wiki pages and notes. `kind`: `wiki`, `concept`, `entity` or `note`. | No |
| `get_item(id)` | Full markdown of one item, its metadata, connected pages/sources and GitHub link. | No |
| `list_perspectives()` | The five perspectives with counts and their wiki pages. | No |
| `recent_items(perspective?, limit?)` | Newest source notes. | No |
| `suggest_link(url, note?, perspectives?, name?, invite_code?)` | Queues a link for the maintainer's review. Nothing is published until `/approve`. | Adds to the review queue |

Resources: `knowledge://wiki/index` (and `knowledge://index`, INDEX.md, on the local server).

## 1. Remote server (no clone, works anywhere)
The Cloudflare Worker in `worker/` serves MCP at `/mcp` (Streamable HTTP, stateless, no login for reading).
It reads the website's published `graph.json`, so it always matches the site.

- **Claude Code:** `claude mcp add --transport http better-human-knowledge https://save-to-knowledge.YOU.workers.dev/mcp`
- **claude.ai / Claude Desktop:** Settings → Connectors → Add custom connector → paste the same URL.
- Other clients: add a "Streamable HTTP" server with that URL.

## 2. Local server (from a clone, always up to date with `git pull`)
```bash
git clone https://github.com/SimbaSL/knowledge_collections ~/knowledge_collections
cd ~/knowledge_collections && pip install -r requirements.txt
claude mcp add better-human-knowledge --scope user -- python -m kcbot mcp   # run inside the clone
```
Opening the clone itself in Claude Code picks up the server automatically from `.mcp.json`.
Without a clone you can also run it against the published data:
`python -m kcbot mcp --data https://simbasl.github.io/knowledge_collections/data/graph.json`.

## Who can suggest over MCP
`suggest_link` goes through the same Worker as the website form and the iPhone Shortcut:
- with an **invite code** it is always accepted (the reviewer sees the invited person's name);
- without a code it is refused unless the maintainer sets `MCP_OPEN_SUBMISSIONS = "true"` in
  `worker/wrangler.toml`. Website-only open submissions (`OPEN_SUBMISSIONS`) don't open MCP, because
  assistants can't pass the website's robot check.
Every suggestion still waits for the maintainer's `/approve`.

## Suggested global rule
Add to `~/.claude/CLAUDE.md`:
```markdown
## Knowledge collection
Before starting a task, call `search_knowledge` on the better-human-knowledge MCP server with the task's
key terms; open the best 1-3 results with `get_item` and use their guidance. Mention which items you used.
```
