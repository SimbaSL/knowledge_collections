# knowledge_collections

A curated, AI-readable knowledge base of repos, papers, posts and videos, plus the bot that grows it.

- **Read it:** start at [`INDEX.md`](INDEX.md), one line per item with tags.
- **Notes:** [`notes/`](notes), one markdown file per item with frontmatter (`url`, `type`, `tags`, `date`),
  a summary, key takeaways, a "For Claude Code" section, and the transcript or full text.
- **Contribute:** see [CONTRIBUTING.md](CONTRIBUTING.md).
- **Use it from Claude Code:** see [docs/claude-global-rule.md](docs/claude-global-rule.md).

## How the daily bot works

```
 00:00 UTC  ┌──────────── collect ────────────┐   ┌── rank ──┐   ┌─ review issue ─┐
 (Actions)  │ GitHub search · Hacker News     │ → │  Claude  │ → │ 10 numbered    │
            │ arXiv · YouTube · Claude search │   │  top 10  │   │ picks          │
            └─────────────────────────────────┘   └──────────┘   └───────┬────────┘
                                                                         │ you: /approve 1 3 7
            ┌───────────── for each approved item ─────────────┐         ▼
            │ repo  → fork to your account + reference note    │   review-comment
            │ video → transcript + summary note                │ ← workflow
            │ post / paper → extracted text + note             │
            └──────────────────────┬───────────────────────────┘
                                   ▼
                     rebuild INDEX.md → commit → push
```

1. **Collect** (`kcbot/sources.py`). For every topic in [`topics.yaml`](topics.yaml), from the last
   `lookback_days`:
   - GitHub search API: new repos with 20+ stars, and active repos with 300+ stars
   - Hacker News (Algolia API): stories with 30+ points
   - arXiv API: newest papers
   - YouTube Data API: most-viewed videos (only when `YOUTUBE_API_KEY` is set)
   - Claude web search: blog posts, talks and sites, preferring primary sources
2. **Filter.** Anything already saved, proposed or rejected (`state/seen.json`) is dropped.
3. **Rank** (`kcbot/discover.py`). Claude picks the `daily_count` best items against your `profile`:
   substance over popularity, no near-duplicates, spread across topics and types. Each pick gets a reason
   and tags.
4. **Review.** The bot opens an issue labelled `daily-picks`. Comment:
   - `/approve 1 3 7` (ranges like `2-5` work, and `/approve all`)
   - `/reject` closes it, and those links are never suggested again
   - `/add <url>` on any issue saves any link; lines after it become "Why I saved it"
5. **Save** (`kcbot/process.py`):
   - **repo:** forked to your account, plus a reference note covering what it does, why you saved it,
     the useful parts (`path: why`), how to use it and caveats. The code is not copied.
   - **video:** the YouTube transcript (timestamped, collapsed in the note), summary, key takeaways and
     "For Claude Code".
   - **post / paper:** extracted page text, summary, key takeaways and "For Claude Code" (patterns,
     recipes and pitfalls a coding agent can apply).
6. **Index + push.** `INDEX.md` is rebuilt from the notes' frontmatter, then committed and pushed.

Only the repository owner's comments trigger the bot, so public visitors can't make it fork or write.

## Setup (once)

Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Required | What |
|---|---|---|
| `ANTHROPIC_API_KEY` | yes | From console.anthropic.com → API keys |
| `FORK_TOKEN` | for forking | A classic personal access token with the `public_repo` scope (GitHub → Settings → Developer settings → Tokens (classic)). Without it, repo notes are still written, just without a fork. |
| `YOUTUBE_API_KEY` | optional | YouTube Data API v3 key from Google Cloud Console, enables the YouTube source |

Then edit `topics.yaml` and run **Actions → Daily discover → Run workflow** once to test.

**Other ways to add a link:** **Actions → Add a URL → Run workflow**, or locally:

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...            # FORK_TOKEN too if you want forks
python -m kcbot add https://youtu.be/... --why "for my RAG eval paper" --tags rag,evaluation
python -m kcbot discover --dry-run      # preview today's picks without opening an issue
```

### Notes and limits
- **YouTube transcripts** come from YouTube's caption tracks. YouTube often blocks cloud IPs (including
  GitHub Actions). When that happens, the note is still written from the page description and is marked
  `transcript: false`. Re-run `python -m kcbot add <url>` on your own machine to get the transcript.
- **Cost:** one ranking call per day (Claude Opus 5.5, high effort), one web-search call per topic, and one
  call per approved item. Set `KC_MODEL` to change the model.
- **Schedule:** 00:00 UTC. Change the cron line in `.github/workflows/daily-discover.yml`.
