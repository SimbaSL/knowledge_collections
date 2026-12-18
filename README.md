# Better Human Knowledge

Crowdsourced knowledge for living better, organised around five parts of life: **eating, sleeping,
exercise, social life and learning**. Anyone can add what helped them; a maintainer reviews every link;
an LLM compiles the links into a connected wiki you can browse as a map.

This repository (`knowledge_collections`) holds everything: the raw notes, the compiled wiki, the website
and the bot that grows it.

- **Browse the map:** the website draws every item and wiki page as a graph around the five perspectives
  (after GitHub Pages is switched on: `https://simbasl.github.io/knowledge_collections/`).
- **Read it as files:** start at [`INDEX.md`](INDEX.md) (one line per source) or [`wiki/index.md`](wiki/index.md)
  (compiled concept and entity pages).
- **Use it from any AI assistant (MCP):** search, read and suggest through MCP, remotely
  (`https://save-to-knowledge.<you>.workers.dev/mcp`) or locally (`python -m kcbot mcp`).
  See [docs/mcp.md](docs/mcp.md).
- **Open it in Obsidian:** clone the repo and open the folder as a vault, see [docs/obsidian.md](docs/obsidian.md).
- **Use it from Claude Code:** see [docs/claude-global-rule.md](docs/claude-global-rule.md).

## Contribute

There are three ways to add knowledge, and AI assistants can add links too over MCP. Everything ends up
in the same review queue, and nothing is published until the maintainer approves it.

| | Who it's for | How |
|---|---|---|
| **1. The website** | Everyone. No account needed | Open the site, press **Add knowledge**, paste a link, say what you learned and pick which part of life it helps. |
| **2. iPhone share sheet** | People who find things on their phone | Install the "Save to knowledge" Shortcut, then in any app tap **Share → Save to knowledge**. See [docs/iphone-shortcut.md](docs/iphone-shortcut.md) (maintainer) and [docs/share-with-others.md](docs/share-with-others.md) (friends with an invite code). |
| **3. GitHub** | People comfortable with GitHub | Comment `/suggest https://...` with a note on the [Inbox issue](https://github.com/SimbaSL/knowledge_collections/issues/1), or open a pull request with a full note. See [CONTRIBUTING.md](CONTRIBUTING.md). |
| **AI assistants (MCP)** | Anyone using Claude or another MCP client | Ask the assistant to "suggest this link to Better Human Knowledge"; it calls `suggest_link`. See [docs/mcp.md](docs/mcp.md). |

## How the knowledge is organised

Three layers, in the spirit of Andrej Karpathy's "LLM wiki" idea:

1. **Raw sources** in [`notes/`](notes): one markdown file per repo, video, post or paper, with frontmatter
   (`title, url, type, tags, date, summary_line, perspectives`), a summary, key takeaways and the
   transcript or full text. Once written, the bot never edits them.
2. **The wiki** in [`wiki/`](wiki): concept pages (`wiki/concepts/`, ideas and practices such as
   "sleep pressure") and entity pages (`wiki/entities/`, specific people, tools, foods, dance styles).
   Each time a note is approved, Claude reads it next to the related pages and rewrites those pages to
   include the new facts, with links back to every source. [`wiki/index.md`](wiki/index.md) lists every page
   by perspective; [`wiki/log.md`](wiki/log.md) records each ingest and which pages it created or updated.
3. **Views** on top: `INDEX.md`, the website's graph, and Obsidian's graph and backlinks.

Every note and wiki page has `perspectives:` in its frontmatter, one or more of
`eating, sleeping, exercise, social, learning`. Each topic sets a default (`perspectives:` in `topics/*.yaml`).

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

**Website:** Settings → Pages → Source: **GitHub Actions**. The "Website" workflow then rebuilds the site
whenever notes or the wiki change. To let visitors add links from the site, deploy the Worker in
[`worker/`](worker/README.md) and put its URL in `config.yaml` → `site.submit_endpoint`.
More in [docs/website.md](docs/website.md).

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
