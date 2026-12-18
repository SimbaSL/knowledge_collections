# Contributing

Thanks for adding to the collection!

**Quickest:** press **Add knowledge** on the website, or comment `/suggest https://...` on the
[Inbox issue](https://github.com/SimbaSL/knowledge_collections/issues/1) with a note on why it's useful.
The maintainer reviews suggestions daily. (README → "Contribute" lists all three ways.)

**Full notes** come in as pull requests:

## Add a note
1. Copy `templates/note.md` into the folder for its type: `notes/repos/`, `notes/videos/`,
   `notes/posts/` or `notes/papers/`. Name it `YYYY-MM-DD-short-slug.md`.
2. Fill in the frontmatter (`title`, `url`, `type`, `tags`, `date`, `summary_line` are required;
   add `perspectives:` with one or more of `eating, sleeping, exercise, social, learning`) and the
   sections. Keep it factual and link to the source. For repos, write a reference note; don't copy code.
3. Don't edit `INDEX.md` or `wiki/`. They are rebuilt by the bot.
4. Run `python -m kcbot validate` before opening the PR (CI runs it too).

Or generate a draft note with the bot: `ANTHROPIC_API_KEY=... python -m kcbot add <url> --why "..."`.

## Improve the bot
Code lives in `kcbot/`, tests in `tests/`. Run `python -m pytest -q`.

## Ground rules
- Only link to content that is publicly accessible. Respect the source's license; quote, don't republish
  paywalled text.
- One note per source. CI rejects duplicates of an existing URL.
