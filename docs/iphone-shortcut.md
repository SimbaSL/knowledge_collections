# "Save to knowledge" from your iPhone share sheet (your own copy)

To let other people send links too, see [share-with-others.md](share-with-others.md).

One tap from TikTok, Instagram, X, YouTube, Safari or any app sends the link to the bot, which writes the
note and pushes it a couple of minutes later.

## 1. Pin the Inbox issue (once)
The Inbox is issue **#1**: <https://github.com/SimbaSL/knowledge_collections/issues/1>. Open it and choose
**Pin issue** so it stays at the top.

## 2. Create a token for the shortcut (once)
GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate new token:
- Repository access: **Only select repositories** → `knowledge_collections`
- Permissions → Repository → **Issues: Read and write** (nothing else)
- Expiration: up to a year (set a reminder to renew)

Copy the token. It can only comment on issues in this one repo.

## 3. Build the shortcut (Shortcuts app, about 3 minutes)
1. Shortcuts → **+** → name it **Save to knowledge**.
2. Tap the **ⓘ** (details) → turn on **Show in Share Sheet**. Under *Receives*, keep **URLs**, **Safari web
   pages** and **Text**. *If there's no input*: **Ask For** → **Clipboard** (so it also works from the
   Shortcuts widget after "Copy link").
3. Add action **Get URLs from Input** (input: *Shortcut Input*).
4. Add action **Ask for Input** → Prompt: `Why save it? (optional)`, Input type: Text.
   (Delete this step if you want zero taps.)
5. Add action **Text** with three lines:
   ```
   /add [URLs]
   [Provided Input]
   ```
   Insert *URLs* (from step 3) and *Provided Input* (from step 4) as variables.
6. Add action **Get Contents of URL**:
   - URL: `https://api.github.com/repos/SimbaSL/knowledge_collections/issues/1/comments`
   - Method: **POST**
   - Headers: `Authorization` = `Bearer YOUR_TOKEN`, `Accept` = `application/vnd.github+json`
   - Request Body: **JSON**, one field: key `body`, type Text, value = the *Text* variable from step 5
7. Add action **Show Notification** → `Saved to knowledge`.

## 4. Use it
In TikTok / Instagram / X / YouTube / Safari: **Share → Save to knowledge** (in TikTok and Instagram it may sit
under *More* or *Share to…*; you can drag it to the front). If an app only offers *Copy link*, copy it and run
the shortcut from the widget.

The bot replies on the Inbox issue with the saved note (GitHub Mobile notifies you) and leaves the issue
open for the next link.

## What gets saved
- **YouTube / TikTok / Instagram videos:** title, channel, caption or transcript when available, summary,
  key takeaways, tags.
- **Posts, blogs, news, X posts:** extracted text, summary, takeaways and a "For Claude Code" section.
- **GitHub repos:** forked to your account plus a reference note.
