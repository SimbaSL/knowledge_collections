# Make every Claude Code project check the collection

Easiest: connect the MCP server instead (see [mcp.md](mcp.md)); then no clone or rule is needed beyond
"search better-human-knowledge before starting". The clone-based setup below still works.

## 1. Keep a local clone
```bash
git clone https://github.com/SimbaSL/knowledge_collections.git ~/knowledge_collections
```

## 2. Add this to `~/.claude/CLAUDE.md` (applies to every project on your machine)
```markdown
## Knowledge collection
At the start of a new task or project:
1. Run `git -C ~/knowledge_collections pull --quiet` (skip silently if offline).
2. Read `~/knowledge_collections/INDEX.md`.
3. Open only the notes whose summary or tags match the task, and use their
   "For Claude Code" and "Useful parts" sections. Mention which notes you used.
Do not read the whole notes/ folder.
```

## 3. In claude.ai projects
Add `SimbaSL/knowledge_collections` to the project's repositories so threads can read it.
