# Save-to-knowledge endpoint (Cloudflare Worker)

Lets people **without GitHub accounts** send links from their phones. Their links arrive as
`/suggest` comments on the Inbox issue (#1) and show up under "Suggestions from contributors" in your next
daily review issue. Nothing is saved until you `/approve` it.

Free on Cloudflare's Workers free plan (100,000 requests/day).

## Deploy (once, about 10 minutes, on your computer)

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

## Test
```bash
npm test
```
