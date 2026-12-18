# Open the collection in Obsidian

The repository is a ready-made Obsidian vault. Nothing to install besides Obsidian.

1. Clone it: `git clone https://github.com/SimbaSL/knowledge_collections`
   (or download the ZIP from GitHub and unzip it).
2. In Obsidian: **Open folder as vault** and pick the `knowledge_collections` folder.
3. Open the **Graph view**. Wiki pages link to each other and to their source notes, so concepts appear as
   hubs with their sources around them. **Backlinks** on a note show which wiki pages cite it.

Where to start: `wiki/index.md` (every concept and entity page, grouped by perspective), then any page's
"Sources" section for the raw notes. `INDEX.md` lists every raw note.

## Why it works
- Links are standard relative markdown links (`[Caffeine](../entities/caffeine.md)`). Obsidian follows them,
  counts them in the graph and backlinks, and they also work on GitHub and on the website.
- Frontmatter is plain YAML. Obsidian reads `tags` and `aliases` natively, so you can link to a wiki page by
  any of its aliases and search by tag. `perspectives`, `type`, `sources`, `url` and `date` show up as
  properties, which you can filter with the core Search or the Bases/Dataview plugins, e.g.
  `[perspectives:sleeping]` in Search.

## Colour the graph by perspective (optional)
Graph view → Groups → New group, one per perspective, with queries such as
`[perspectives:sleeping]` and the site's colours: eating `#d9822b`, sleeping `#4b5ba6`,
exercise `#2e9e6e`, social `#d3487a`, learning `#1f8a9e`.

## Editing
Read-only use is the safe default: the bot rewrites `wiki/` pages and `INDEX.md`. If you write your own
notes, put them in `notes/` with the frontmatter from `templates/note.md` and open a pull request; the wiki
picks them up when the maintainer runs `python -m kcbot wiki ingest notes/...`.
Add `.obsidian/` to your local `.git/info/exclude` so your vault settings stay out of commits.
