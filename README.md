# knowledge_collections

A curated, AI-readable knowledge base of repos, papers, posts and videos, plus the bot that grows it.

- **Read it:** start at [`INDEX.md`](INDEX.md), one line per item with tags.
- **Notes:** [`notes/`](notes), one markdown file per item with frontmatter (`url`, `type`, `tags`, `date`),
  a summary, key takeaways, a "For Claude Code" section, and the transcript or full text.
- **Contribute:** see [CONTRIBUTING.md](CONTRIBUTING.md).
- **Use it from Claude Code:** see [docs/claude-global-rule.md](docs/claude-global-rule.md).
- **Save from your iPhone:** share any link to the bot, see [docs/iphone-shortcut.md](docs/iphone-shortcut.md).
- **Suggest a link:** comment `/suggest <link>` on the [Inbox issue](https://github.com/SimbaSL/knowledge_collections/issues/1),
  or use the web form, see [docs/share-with-others.md](docs/share-with-others.md). The maintainer reviews
  every suggestion.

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

1. **Collect per topic** (`kcbot/sources.py`, `kcbot/papers.py`). Each topic in [`topics/`](topics) chooses
   its own sources:

   | Source | What it finds | Metrics for criteria | Needs |
   |---|---|---|---|
   | `github` | new repos gaining stars, active popular repos | stars | nothing |
   | `hackernews` | stories (Algolia API) | points, comments | nothing |
   | `arxiv` | newest papers matching the keywords | (none) | nothing |
   | `hf_papers` | Hugging Face Daily Papers, the papers people are upvoting | likes (upvotes) | nothing |
   | `youtube` | videos (YouTube Data API) | views, likes, comments | `YOUTUBE_API_KEY` |
   | `web_search` | blog posts, talks and sites (Claude web search), optionally only the topic's `sites` | (none) | uses budget |
   | `rss` | new entries from the topic's own `feeds` (blogs, lab blogs, news sites, Substack) | (none) | nothing |
   | `news` | industry news (Google News search) | (none) | nothing |
   | `x` | X posts, optionally only from the topic's `accounts`; links inside posts become the item | likes, reposts, comments, views | `X_BEARER_TOKEN` (pay-per-use) |
   | `instagram` | hashtag top + recent media (official Graph API) | likes, comments | `IG_ACCESS_TOKEN`, `IG_USER_ID` |
   | `tiktok` | not connected yet | | |

2. **Filter by the topic's criteria.** Numeric thresholds (`min_views`, `min_likes`, `min_comments`,
   `min_reposts`, `min_stars`, `min_points`), a time window (`window_hours`), and `match: any|all`. A metric a source
   doesn't provide is not checked. Paper topics can also list `institutions`; a paper is kept only when an
   author's affiliation (from arXiv's HTML version or the Hugging Face organization) matches. Anything already
   saved, proposed or rejected (`state/seen.json`) is dropped.
3. **Rank** (`kcbot/discover.py`). Claude picks each topic's `picks` best items using your global `profile`
   plus the topic's own `ranking` text. Each pick gets a reason and tags. If the budget runs out, the rest
   are ranked by engagement numbers only, at no cost.
4. **Review.** The bot opens one issue labelled `daily-picks`, grouped by topic, with each topic's settings
   and the day's spend. Comment:
   - `/approve 1 3 7` (ranges like `2-5` work, and `/approve all`)
   - `/reject` closes it, and those links are never suggested again
   - `/add <url>` on any issue saves any link; lines after it become "Why I saved it"
   - `/set <topic> key=value ...` changes a topic for the next run, e.g.
     `/set bachata min_views=300000 window_hours=48 ranking="only sensual bachata"`
5. **Save** (`kcbot/process.py`):
   - **repo:** forked to your account, plus a reference note covering what it does, why you saved it,
     the useful parts (`path: why`), how to use it and caveats. The code is not copied.
   - **video:** the YouTube transcript (timestamped, collapsed in the note), summary, key takeaways and
     "For Claude Code".
   - **post / paper:** extracted page text, summary, key takeaways and "For Claude Code" (patterns,
     recipes and pitfalls a coding agent can apply).
6. **Index + push.** `INDEX.md` is rebuilt from the notes' frontmatter, then committed and pushed.

Only the repository owner's commands save, fork or change settings. Anyone else's `/suggest` (or `/add`)
only joins a review queue that appears at the top of the next daily issue.

## Setup (once)

Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Required | What |
|---|---|---|
| `ANTHROPIC_API_KEY` | yes | From console.anthropic.com → API keys |
| `FORK_TOKEN` | for forking | A classic personal access token with the `public_repo` scope (GitHub → Settings → Developer settings → Tokens (classic)). Without it, repo notes are still written, just without a fork. |
| `YOUTUBE_API_KEY` | optional | YouTube Data API v3 key from Google Cloud Console, enables the YouTube source |
| `X_BEARER_TOKEN` | optional | X API bearer token, enables the `x` source. X bills per post read |
| `IG_ACCESS_TOKEN`, `IG_USER_ID` | optional | Instagram Graph API token and your Instagram Business/Creator account id, enables the `instagram` source (30 hashtags per 7 days, likes but no views) |

Then add your topics and run **Actions → Daily discover → Run workflow** once to test.

## Topics and budget

Global settings are in [`config.yaml`](config.yaml): `daily_count`, `lookback_days`, your `profile`, and
`budget.daily_cap_eur` (default **€1.00 per day**). Each topic is one file in [`topics/`](topics) and has
full freedom over where to look and what counts as good:

| Key | Meaning |
|---|---|
| `keywords` | search terms / hashtags |
| `sources` | any of `github hackernews arxiv hf_papers youtube web_search rss news x instagram tiktok` |
| `feeds`, `sites`, `accounts`, `institutions` | source-specific lists (RSS feeds, web-search domains, X handles, paper affiliations) |
| `criteria` | `window_hours`, `min_views`, `min_likes`, `min_comments`, `min_reposts`, `min_stars`, `min_points`, `match: any\|all` |
| `ranking` | in your words, what makes an item great for this topic |
| `picks`, `budget_eur`, `enabled` | picks per day, the topic's own daily cap, on/off |

Examples included: `llm-agents.yaml` (repos and posts), `llm-agent-papers.yaml` (hot agent/LLM papers
from well-known institutions), `ai-industry-news.yaml` (blogs, news and X) and `bachata.yaml` (videos).

The bot asks you for a topic's settings in three ways:
- **GitHub:** Issues → New issue → **New topic**. It's a form for keywords, sources, time window, views,
  likes, institutions, ranking criteria, picks and budget. The bot turns it into `topics/<name>.yaml`.
- **Terminal:** `python -m kcbot topic add` asks the same questions. `topic list` shows every topic.
- **Daily issue:** every review issue shows each topic's settings. Change them with `/set`.

**Budget.** Every Claude response reports its token usage. The bot prices it (Claude Opus 5.5:
$4 / $20 per million input/output tokens, $10 per 1,000 web searches), converts to EUR, and records it in
`state/usage.json`. Before each call it estimates the cost and skips the call if it would pass the daily
cap or the topic's own `budget_eur`. Approvals that don't fit today are queued in `state/pending.json` and
saved first on the next run. `python -m kcbot budget` shows today's spend.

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
- **Cost:** one ranking call per topic per day (Claude Opus 5.5), one web-search call per topic, and one
  call per approved item, all inside the daily cap. Set `KC_MODEL` to change the model (for example
  `claude-sonnet-5-5` costs half as much per token).
- **Schedule:** 00:00 UTC. Change the cron line in `.github/workflows/daily-discover.yml`.
