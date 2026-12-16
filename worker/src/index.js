// "Save to knowledge" endpoint for people without GitHub accounts.
//
// POST /suggest  {url, note?, code}  (JSON or form) -> posts `/suggest <url>` on the Inbox issue.
// GET  /         a small mobile page with the same form (works in any phone browser).
//
// The GitHub token lives only here (Worker secret). Contributors get personal invite codes;
// their links become suggestions that the repository owner approves in the daily review issue.
//
// Secrets / vars (see wrangler.toml and README):
//   GITHUB_TOKEN  fine-grained token: this repo only, Issues read+write
//   INVITES       JSON object {"code": "Display name", ...}
//   REPO          "SimbaSL/knowledge_collections"
//   INBOX_ISSUE   "1"

const MAX_URL = 2000;
const MAX_NOTE = 1000;

export function parseInvites(raw) {
  try {
    const obj = JSON.parse(raw || "{}");
    return obj && typeof obj === "object" && !Array.isArray(obj) ? obj : {};
  } catch {
    return {};
  }
}

export function cleanUrl(value) {
  const s = String(value || "").trim();
  if (!s || s.length > MAX_URL || /\s/.test(s)) return null;
  let u;
  try {
    u = new URL(s);
  } catch {
    return null;
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") return null;
  if (/[<>"'`]/.test(u.href)) return null;
  return u.href;
}

export function cleanNote(value) {
  return String(value || "")
    .replace(/\r/g, "")
    .replace(/<!--/g, "")
    .replace(/@/g, "@​") // no @mentions from strangers
    .split("\n")
    .map((l) => l.replace(/^\s*\//, "")) // no extra bot commands
    .join("\n")
    .trim()
    .slice(0, MAX_NOTE);
}

export function commentBody(url, name, note) {
  const safeName = String(name).replace(/[\r\n]/g, " ").slice(0, 60);
  return `/suggest ${url}\nfrom: ${safeName}${note ? `\n${note}` : ""}`;
}

async function readInput(request) {
  const type = request.headers.get("content-type") || "";
  if (type.includes("application/json")) return await request.json();
  const form = await request.formData();
  return Object.fromEntries(form.entries());
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*" },
  });
}

async function suggest(request, env) {
  let input;
  try {
    input = await readInput(request);
  } catch {
    return json({ ok: false, error: "Send JSON or a form with url, note and code." }, 400);
  }
  const invites = parseInvites(env.INVITES);
  const name = invites[String(input.code || "").trim()];
  if (!name) return json({ ok: false, error: "Unknown invite code." }, 403);
  const url = cleanUrl(input.url);
  if (!url) return json({ ok: false, error: "That doesn't look like a link." }, 400);
  const note = cleanNote(input.note);

  const res = await fetch(
    `https://api.github.com/repos/${env.REPO}/issues/${env.INBOX_ISSUE}/comments`,
    {
      method: "POST",
      headers: {
        authorization: `Bearer ${env.GITHUB_TOKEN}`,
        accept: "application/vnd.github+json",
        "user-agent": "knowledge-collections-worker",
        "content-type": "application/json",
      },
      body: JSON.stringify({ body: commentBody(url, name, note) }),
    },
  );
  if (!res.ok) return json({ ok: false, error: `GitHub said ${res.status}` }, 502);
  return json({ ok: true, message: `Thanks ${name}! Sent for review.` });
}

const PAGE = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Save to knowledge</title>
<style>
body{font:16px/1.4 -apple-system,system-ui,sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem}
label{display:block;margin:.8rem 0 .3rem;font-weight:600}
input,textarea,button{width:100%;box-sizing:border-box;font:inherit;padding:.7rem;border-radius:.6rem;border:1px solid #bbb}
button{margin-top:1rem;background:#111;color:#fff;border:0}#msg{margin-top:1rem}
</style></head><body>
<h1>Save to knowledge</h1>
<form id="f">
<label for="url">Link</label><input id="url" name="url" type="url" required placeholder="https://...">
<label for="note">Why is it useful? (optional)</label><textarea id="note" name="note" rows="3"></textarea>
<label for="code">Invite code</label><input id="code" name="code" required autocomplete="off">
<button>Send</button></form><p id="msg" role="status"></p>
<script>
const f=document.getElementById('f'),m=document.getElementById('msg'),c=document.getElementById('code');
c.value=localStorage.getItem('kc-code')||'';
const p=new URLSearchParams(location.search);if(p.get('url'))f.url.value=p.get('url');
f.addEventListener('submit',async e=>{e.preventDefault();localStorage.setItem('kc-code',c.value);
m.textContent='Sending…';const r=await fetch('suggest',{method:'POST',headers:{'content-type':'application/json'},
body:JSON.stringify({url:f.url.value,note:f.note.value,code:c.value})});const j=await r.json();
m.textContent=j.ok?j.message:j.error;if(j.ok){f.url.value='';f.note.value=''}});
</script></body></html>`;

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, {
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-methods": "POST, GET, OPTIONS",
          "access-control-allow-headers": "content-type",
        },
      });
    }
    if (request.method === "POST" && pathname === "/suggest") return suggest(request, env);
    if (request.method === "GET" && pathname === "/") {
      return new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8" } });
    }
    return json({ ok: false, error: "Not found" }, 404);
  },
};
