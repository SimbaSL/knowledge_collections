# The website

`site/` is a static page (no build step, no server) that draws the whole collection as a graph:
five perspective hubs (eating, sleeping, exercise, social, learning) on a wheel, wiki pages and notes
pulled toward the perspectives they belong to, and links between wiki pages and their sources.
Click anything to read it; search highlights matches; the legend filters one perspective.

Data comes from `site/data/graph.json`, which `python -m kcbot site` builds from `notes/` and `wiki/`
(it is not committed; the "Website" workflow builds it on every deploy).

## Publish it (once)
1. Repository **Settings → Pages → Source: GitHub Actions**.
2. Run **Actions → Website → Run workflow**. The site appears at
   `https://simbasl.github.io/knowledge_collections/`. After that it redeploys by itself whenever the bot
   saves notes or updates the wiki.
3. Custom domain (optional): buy one, then Settings → Pages → Custom domain.

## The "Add knowledge" form
The form posts to the Cloudflare Worker in `worker/` (the same one the phone web form uses).
1. Deploy the Worker with Actions → **Deploy Worker** (see `worker/README.md`). It fills in the setting
   below and republishes the site for you.
2. Anyone can send with just a name (`OPEN_SUBMISSIONS = "true"` in `worker/wrangler.toml`). Add a
   Turnstile secret if bots start sending junk; set it to `"false"` to require invite codes.
3. If you deploy by hand instead, put the Worker URL + `/suggest` in `config.yaml`:
   ```yaml
   site:
     submit_endpoint: https://save-to-knowledge.YOU.workers.dev/suggest
     turnstile_site_key: ""   # the public site key, if you use Turnstile
   ```
Until `submit_endpoint` is set, the form tells visitors to use the Shortcut or GitHub instead.

Every submission becomes a `/suggest` comment on the Inbox issue and appears in the next daily review
issue under "Suggestions from contributors", with the perspectives the visitor picked. Nothing is saved
until the maintainer approves it.

## Preview locally
```bash
python -m kcbot site
cd site && python -m http.server 8000   # open http://localhost:8000
```
