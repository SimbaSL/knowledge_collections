# Let other people add links

Send them the website: https://simbasl.github.io/knowledge_collections/

They tap **Add knowledge**, paste a link, write what they learned, pick the part of life and add their name.
No account or code needed. On a phone they can add the site to their Home Screen, or install the
one-tap share shortcut from [iphone-shortcut.md](iphone-shortcut.md).

Every link lands under "Suggestions from contributors" in your next daily review issue, and only
`/approve` saves it. People with a GitHub account can also comment `/suggest https://...` on the
[Inbox issue](https://github.com/SimbaSL/knowledge_collections/issues/1). AI assistants can suggest through
MCP ([mcp.md](mcp.md)).

The website's form needs the Worker to be deployed once (Actions → Deploy Worker, see
[worker/README.md](../worker/README.md)). Want invite-only again? Set `OPEN_SUBMISSIONS = "false"` in
`worker/wrangler.toml` and hand out codes from the `WORKER_INVITES` secret; people then send links through
the Worker's own page (`https://save-to-knowledge.<you>.workers.dev`), which has a code field.
