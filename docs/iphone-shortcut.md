# Add links from your phone

No GitHub account, no token, no app. Everything goes through the website:
https://simbasl.github.io/knowledge_collections/

## Easiest: put the website on your Home Screen (any phone, 20 seconds)
1. Open the website in Safari (iPhone) or Chrome (Android).
2. iPhone: tap **Share → Add to Home Screen**. Android: **⋮ → Add to Home screen** (or *Install app*).
3. To add a link: copy it in TikTok, Instagram, YouTube, X or any app, open **Better Human** from your Home
   Screen, tap **Add knowledge**, paste, tap **Send for review**.

On **Android** the installed site also appears in the normal **Share** menu, so you can skip copy-paste.

## iPhone share sheet (optional, 2 minutes, one tap from any app)
1. Open the **Shortcuts** app → **+** → name it **Add to Better Human**.
2. Tap **ⓘ** → turn on **Show in Share Sheet**.
3. Add the action **URL Encode** (input: *Shortcut Input*).
4. Add the action **Open URLs** with
   `https://simbasl.github.io/knowledge_collections/?url=` followed by the *URL Encoded Text* variable.

Now in any app tap **Share → Add to Better Human**: the website opens with the link already filled in.
Pick the part of life, tap **Send for review**, done. Once you've built it, Share → **Copy iCloud Link** in the
Shortcuts app gives friends a one-tap install.

Links sent this way go to the maintainer's review queue and appear on the map once approved.

<details><summary>Maintainer only: save straight away without review (uses a GitHub token)</summary>

This older shortcut posts `/add` to the Inbox issue with your own token, so the bot saves the link
immediately. You don't need it if you're happy to approve your own links in the daily review.

### Create a token for the shortcut (once)
GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate new token:
- Repository access: **Only select repositories** → `knowledge_collections`
- Permissions → Repository → **Issues: Read and write** (nothing else)
- Expiration: up to a year (set a reminder to renew)

Copy the token. It can only comment on issues in this one repo.

### Build the shortcut (Shortcuts app, about 3 minutes)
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


</details>
