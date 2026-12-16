# Let other people send links from their phones

Two ways, both free. Whatever they send becomes a **suggestion**: it shows up under
"Suggestions from contributors" in your next daily review issue, and only `/approve` saves it.

## A. People with a GitHub account
They comment `/suggest <link>` (or `/add <link>`) on the Inbox issue:
<https://github.com/SimbaSL/knowledge_collections/issues/1>. A note can go on the next lines.

## B. Everyone else: the web endpoint + a one-tap shortcut
First deploy the endpoint once (see [worker/README.md](../worker/README.md)) and give each person an
invite code.

**Any phone (iPhone or Android):** open `https://save-to-knowledge.<you>.workers.dev` and add it to the
home screen (Share → Add to Home Screen). It remembers their invite code.

**iPhone share sheet (one tap from TikTok / Instagram / X / YouTube / Safari):** you build this shortcut
once and share it as an iCloud link; others install it with one tap.

1. Shortcuts → **+** → name it **Save to knowledge**. Tap ⓘ → **Show in Share Sheet** on; receives
   **URLs**, **Safari web pages**, **Text**; if there's no input: **Ask For → Clipboard**.
2. **Get URLs from Input** (Shortcut Input).
3. **Ask for Input** → `Why is it useful? (optional)`.
4. **Text** → paste your invite code placeholder `INVITE_CODE`.
5. **Get Contents of URL**
   - URL: `https://save-to-knowledge.<you>.workers.dev/suggest`
   - Method **POST**, Request Body **JSON** with fields: `url` = *URLs*, `note` = *Provided Input*,
     `code` = the *Text* from step 4
6. **Get Dictionary Value** `message` from *Contents of URL* → **Show Notification** with it.
7. Shortcut settings (ⓘ) → **Setup** (*Import Questions*) → add a question for the **Text** action from
   step 4: "What is your invite code?". Now when someone installs your shared link, iOS asks them for
   their code once.
8. Share → **Copy iCloud Link** and send it with their invite code.

Your own copy (the one in [iphone-shortcut.md](iphone-shortcut.md)) posts `/add` directly with your
token, so your links are saved straight away instead of waiting for review.
