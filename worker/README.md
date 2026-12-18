# Save-to-knowledge endpoint (Cloudflare Worker)

Lets people **without GitHub accounts** send links from their phones. Their links arrive as
`/suggest` comments on the Inbox issue (#1) and show up under "Suggestions from contributors" in your next
daily review issue. Nothing is saved until you `/approve` it.

Free on Cloudflare's Workers free plan (100,000 requests/day).

## Deploy from GitHub (easiest, no terminal)
1. Create a free Cloudflare account at https://dash.cloudflare.com/sign-up.
2. Cloudflare: My Profile → API Tokens → Create Token → template **Edit Cloudflare Workers** → Create.
   Also copy your **Account ID** (Workers & Pages overview, right-hand side).
3. GitHub: Settings → Developer settings → Fine-grained tokens → Generate. Repository access: only
   `knowledge_collections`. Permissions: **Issues: Read and write**.
4. This repo: Settings → Secrets and variables → Actions → add `CLOUDFLARE_API_TOKEN`,
   `CLOUDFLARE_ACCOUNT_ID` and `WORKER_GITHUB_TOKEN` (optional: `WORKER_INVITES`, `TURNSTILE_SECRET`).
5. Actions → **Deploy Worker** → Run workflow. The run's summary shows the form URL and the MCP connector
   URL, writes the form URL into `config.yaml` and republishes the website.

## Deploy from your computer (alternative, about 10 minutes)

1. Create a free account at <https://dash.cloudflare.com/sign-up>.
2. Create a GitHub **fine-grained token** for the Worker: GitHub → Settings → Developer settings →
   Fine-grained tokens → Generate. Repository access: only `knowledge_collections`. Permissions:
   **Issues: Read and write**. Nothing else.
3. In a terminal:
   ```bash
   cd knowledge_collections/worker
   npm install
   npx wrangler login                       # opens the browser once
   npx wrangler secret put GITHUB_TOKEN     # paste the token from step 2
   npx wrangler secret put INVITES          # paste e.g. {"k7f2-anna":"Anna","p9x1-ben":"Ben"}
   npx wrangler deploy
   ```
   `deploy` prints your URL, e.g. `https://save-to-knowledge.<you>.workers.dev`.
4. Open that URL on your phone: it's a small form (link, note, invite code). Send a test link and check
   that a `/suggest` comment appears on issue #1 with a 👍 from the bot.

## Invite codes
`INVITES` maps a code to the name shown in your review issue. Make codes hard to guess
(e.g. `python -c "import secrets;print(secrets.token_urlsafe(6))"`). To add or revoke someone, run
`npx wrangler secret put INVITES` again with the new list. Each person can suggest at most 10 links a day.

## Website submissions (Better Human Knowledge site)
The public website's "Add knowledge" form posts to this same Worker. Two modes:

- **Invite codes only** (default): visitors type their invite code in the form.
- **Open submissions**: anyone can send a link with just their name. Turn it on in `wrangler.toml`
  (`OPEN_SUBMISSIONS = "true"`) and redeploy. Every link still waits for your `/approve`.

For open submissions, add a free Cloudflare **Turnstile** widget so bots can't flood your inbox:
Cloudflare dashboard → Turnstile → Add widget (domain: your site, e.g. `simbasl.github.io`). Then
`npx wrangler secret put TURNSTILE_SECRET` (the secret key) and put the *site* key in `config.yaml` under
`site.turnstile_site_key`. Optionally set `ALLOWED_ORIGIN = "https://simbasl.github.io"` so only your
site can call the Worker from a browser.

Finally put the Worker's URL plus `/suggest` in `config.yaml` → `site.submit_endpoint`, e.g.
`https://save-to-knowledge.<you>.workers.dev/suggest`, and push. The site picks it up on its next build.

## MCP endpoint
The same Worker serves a remote MCP server at `/mcp` for AI assistants (search, read, suggest).
It reads `GRAPH_URL` (the website's `data/graph.json`), so publish the website first. Suggestions over MCP
need an invite code unless `MCP_OPEN_SUBMISSIONS = "true"`. Details: [docs/mcp.md](../docs/mcp.md).

## Test
```bash
npm test
```
