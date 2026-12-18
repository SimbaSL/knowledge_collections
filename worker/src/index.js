// "Save to knowledge" endpoint for people without GitHub accounts.
//
// POST /suggest  {url, note?, code?, name?, perspectives?, turnstile?} (JSON or form)
//                -> posts `/suggest <url>` on the Inbox issue.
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
//   OPEN_SUBMISSIONS  "true" lets anyone send with just a name (the website's form); invite codes still work
//   TURNSTILE_SECRET  optional Cloudflare Turnstile secret; when set, open submissions must pass it
//   ALLOWED_ORIGIN    optional, e.g. "https://simbasl.github.io" (default "*")

import { handleMcp } from "./mcp.js";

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

export const PERSPECTIVES = ["eating", "sleeping", "exercise", "social", "learning"];

export function cleanPerspectives(value) {
  const list = Array.isArray(value) ? value : String(value || "").split(",");
  const wanted = new Set(list.map((p) => String(p).trim().toLowerCase()));
  return PERSPECTIVES.filter((p) => wanted.has(p));
}

export function cleanName(value) {
  return String(value || "").replace(/[\r\n@<>`]/g, " ").replace(/\s+/g, " ").trim().slice(0, 40);
}

export function commentBody(url, name, note, perspectives = []) {
  const safeName = String(name).replace(/[\r\n]/g, " ").slice(0, 60);
  const persp = perspectives.length ? `\nperspectives: ${perspectives.join(", ")}` : "";
  return `/suggest ${url}\nfrom: ${safeName}${persp}${note ? `\n${note}` : ""}`;
}

async function verifyTurnstile(token, secret, ip) {
  const form = new FormData();
  form.append("secret", secret);
  form.append("response", String(token || ""));
  if (ip) form.append("remoteip", ip);
  const res = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: form });
  const out = await res.json().catch(() => ({}));
  return Boolean(out.success);
}

async function readInput(request) {
  const type = request.headers.get("content-type") || "";
  if (type.includes("application/json")) return await request.json();
  const form = await request.formData();
  return Object.fromEntries(form.entries());
}

let ORIGIN = "*";

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": ORIGIN },
  });
}

// Shared by the web form (/suggest) and the MCP tool (/mcp). Returns {status, data}.
// channel "web": invite code, or (OPEN_SUBMISSIONS) a name plus Turnstile when TURNSTILE_SECRET is set.
// channel "mcp": AI agents can't solve Turnstile, so a name alone is accepted only with MCP_OPEN_SUBMISSIONS.
export async function submit(input, env, { channel = "web", ip = "" } = {}) {
  const fail = (status, error) => ({ status, data: { ok: false, error } });
  const invites = parseInvites(env.INVITES);
  const code = String(input.code || "").trim();
  let name = code ? invites[code] : undefined;
  if (code && !name) return fail(403, "Unknown invite code. Check it, or leave it empty.");
  if (!name) {
    const open = channel === "mcp" ? env.MCP_OPEN_SUBMISSIONS === "true" : env.OPEN_SUBMISSIONS === "true";
    if (!open) return fail(403, "An invite code is needed to send links.");
    const given = cleanName(input.name);
    if (!given) return fail(400, "Add your name so the reviewer knows who sent it.");
    if (channel === "web" && env.TURNSTILE_SECRET) {
      const ok = await verifyTurnstile(input.turnstile, env.TURNSTILE_SECRET, ip);
      if (!ok) return fail(403, "The robot check didn't pass. Try sending again.");
    }
    name = `${given} (${channel === "mcp" ? "AI assistant" : "website"})`;
  }
  const url = cleanUrl(input.url);
  if (!url) return fail(400, "That doesn't look like a link.");
  const note = cleanNote(input.note);
  const perspectives = cleanPerspectives(input.perspectives);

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
      body: JSON.stringify({ body: commentBody(url, name, note, perspectives) }),
    },
  );
  if (!res.ok) return fail(502, `GitHub said ${res.status}`);
  return { status: 200, data: { ok: true, message: `Thanks ${name}! Sent for review.` } };
}

async function suggest(request, env) {
  let input;
  try {
    input = await readInput(request);
  } catch {
    return json({ ok: false, error: "Send JSON or a form with url, note and code." }, 400);
  }
  const channel = input.via === "mcp" ? "mcp" : "web";
  const { status, data } = await submit(input, env, { channel, ip: request.headers.get("cf-connecting-ip") || "" });
  return json(data, status);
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
<label for="name">Your name</label><input id="name" name="name" maxlength="40" autocomplete="nickname">
<label for="code">Invite code (if you have one)</label><input id="code" name="code" autocomplete="off">
<button>Send</button></form><p id="msg" role="status"></p>
<script>
const f=document.getElementById('f'),m=document.getElementById('msg'),c=document.getElementById('code');
c.value=localStorage.getItem('kc-code')||'';f.name.value=localStorage.getItem('kc-name')||'';
const p=new URLSearchParams(location.search);if(p.get('url'))f.url.value=p.get('url');
f.addEventListener('submit',async e=>{e.preventDefault();localStorage.setItem('kc-code',c.value);localStorage.setItem('kc-name',f.name.value);
m.textContent='Sending…';const r=await fetch('suggest',{method:'POST',headers:{'content-type':'application/json'},
body:JSON.stringify({url:f.url.value,note:f.note.value,code:c.value,name:f.name.value})});const j=await r.json();
m.textContent=j.ok?j.message:j.error;if(j.ok){f.url.value='';f.note.value=''}});
</script></body></html>`;

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    ORIGIN = env.ALLOWED_ORIGIN || "*";
    if (request.method === "OPTIONS") {
      return new Response(null, {
        headers: {
          "access-control-allow-origin": ORIGIN,
          "access-control-allow-methods": "POST, GET, OPTIONS",
          "access-control-allow-headers": "content-type, mcp-protocol-version, mcp-session-id, authorization",
        },
      });
    }
    if (request.method === "POST" && pathname === "/suggest") return suggest(request, env);
    if (pathname === "/mcp") return handleMcp(request, env, submit);
    if (request.method === "GET" && pathname === "/") {
      return new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8" } });
    }
    return json({ ok: false, error: "Not found" }, 404);
  },
};
