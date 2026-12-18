// Remote MCP server (Streamable HTTP, stateless, JSON responses) at POST /mcp.
//
// Same tools as the local Python server (kcbot/mcp_server.py): search_knowledge, get_item,
// list_perspectives, recent_items, suggest_link. Data comes from the website's published graph.json
// (GRAPH_URL), so it always matches the site. Add it in any MCP client as a remote server:
//   https://save-to-knowledge.<you>.workers.dev/mcp

export const PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const DEFAULT_GRAPH_URL = "https://simbasl.github.io/knowledge_collections/data/graph.json";
const PERSPECTIVES = ["eating", "sleeping", "exercise", "social", "learning"];
const CACHE_MS = 5 * 60 * 1000;

const INSTRUCTIONS =
  "Better Human Knowledge is a reviewed, crowdsourced knowledge base about living better across five " +
  "perspectives: eating, sleeping, exercise, social, learning (learning includes AI and technical research). " +
  "It has raw source notes (repos, videos, posts, papers) and LLM-compiled wiki pages (concepts and entities) " +
  "that cite those notes. Start with search_knowledge; open results with get_item; prefer wiki pages, then " +
  "follow their 'connected' sources for detail. Cite the item's url or github link when you use it. " +
  "Use suggest_link only when the user asks to add something; it goes to a human review queue.";

const READ = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
const persp = { type: "string", enum: PERSPECTIVES, description: "Only items in this perspective" };

export const TOOLS = [
  {
    name: "search_knowledge",
    title: "Search the collection",
    description:
      "Search notes and wiki pages by words in title, aliases, tags, summary and text. Returns the best " +
      "matches with id, title, summary, perspectives, tags and source url.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Words to look for" },
        perspective: persp,
        kind: {
          type: "string",
          enum: ["wiki", "concept", "entity", "note"],
          description: "wiki = concept and entity pages; note = raw sources",
        },
        limit: { type: "integer", minimum: 1, maximum: 50, default: 10 },
      },
      required: ["query"],
    },
    annotations: READ,
  },
  {
    name: "get_item",
    title: "Read one item",
    description:
      "Full markdown of one note or wiki page by its id (a path such as wiki/concepts/sleep-pressure.md), " +
      "with its metadata and the ids of connected pages and sources.",
    inputSchema: { type: "object", properties: { id: { type: "string" } }, required: ["id"] },
    annotations: READ,
  },
  {
    name: "list_perspectives",
    title: "List the five perspectives",
    description: "The five perspectives with how many notes and wiki pages each has, and the wiki page titles.",
    inputSchema: { type: "object", properties: {} },
    annotations: READ,
  },
  {
    name: "recent_items",
    title: "Recently added",
    description: "Most recently added source notes, optionally for one perspective.",
    inputSchema: {
      type: "object",
      properties: { perspective: persp, limit: { type: "integer", minimum: 1, maximum: 100, default: 20 } },
    },
    annotations: READ,
  },
  {
    name: "suggest_link",
    title: "Suggest a link",
    description:
      "Suggest a link for the collection. It is NOT published: it waits in the maintainer's review queue. " +
      "Needs an invite code unless the maintainer opened submissions to assistants.",
    inputSchema: {
      type: "object",
      properties: {
        url: { type: "string", description: "https link" },
        note: { type: "string", description: "What is useful about it" },
        perspectives: { type: "array", items: { type: "string", enum: PERSPECTIVES } },
        name: { type: "string", description: "Who suggests it" },
        invite_code: { type: "string" },
      },
      required: ["url"],
    },
    annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: true },
  },
];

// ---------- data ----------

let cache = { at: 0, url: "", data: null };

export function resetCache() {
  cache = { at: 0, url: "", data: null };
}

async function loadGraph(env) {
  const url = env.GRAPH_URL || DEFAULT_GRAPH_URL;
  if (cache.data && cache.url === url && Date.now() - cache.at < CACHE_MS) return cache.data;
  const res = await fetch(url, { headers: { accept: "application/json" } });
  if (!res.ok) throw new Error(`Couldn't load the collection (${res.status}). Is the website published?`);
  cache = { at: Date.now(), url, data: await res.json() };
  return cache.data;
}

// ---------- search (mirrors kcbot/knowledge.py) ----------

export function terms(text) {
  return (String(text || "").toLowerCase().match(/[a-z0-9][a-z0-9+#.-]*/g) || [])
    .map((w) => w.replace(/^[.-]+|[.-]+$/g, ""))
    .filter((w) => w.length > 1);
}

const count = (hay, w) => hay.split(w).length - 1;

export function score(node, query) {
  const q = String(query || "").trim().toLowerCase();
  const words = terms(q);
  if (!words.length) return 0;
  const names = [node.title || "", ...(node.aliases || [])].join(" ").toLowerCase();
  const tags = (node.tags || []).join(" ").toLowerCase();
  const summary = String(node.summary || "").toLowerCase();
  const body = String(node.body || "").toLowerCase();
  let s = 0;
  for (const w of words) {
    s += 5 * names.includes(w) + 3 * tags.includes(w) + 2 * summary.includes(w) + Math.min(count(body, w), 3) * 0.5;
  }
  if (names.includes(q)) s += 8;
  else if (summary.includes(q) || body.includes(q)) s += 3;
  const all = `${names} ${tags} ${summary} ${body}`;
  s *= words.filter((w) => all.includes(w)).length / words.length;
  if (node.kind === "concept" || node.kind === "entity") s *= 1.2;
  return Math.round(s * 100) / 100;
}

function brief(n) {
  const out = {};
  for (const k of ["id", "kind", "type", "title", "summary", "perspectives", "tags", "url", "date", "updated"]) {
    if (n[k] && !(Array.isArray(n[k]) && !n[k].length)) out[k] = n[k];
  }
  return out;
}

const items = (g) => (g.nodes || []).filter((n) => n.kind !== "perspective");
const clamp = (v, lo, hi, d) => Math.max(lo, Math.min(hi, Number.isFinite(+v) && v !== null ? +v : d));

export function search(g, { query, perspective, kind, limit }) {
  return items(g)
    .filter((n) => !perspective || (n.perspectives || []).includes(perspective))
    .filter((n) => !kind || (kind === "wiki" ? n.kind !== "note" : n.kind === kind))
    .map((n) => ({ ...brief(n), score: score(n, query) }))
    .filter((h) => h.score > 0)
    .sort((a, b) => b.score - a.score || a.title.toLowerCase().localeCompare(b.title.toLowerCase()))
    .slice(0, clamp(limit, 1, 50, 10));
}

export function getItem(g, id) {
  const key = String(id || "").trim().replace(/^\/+/, "");
  const all = items(g);
  const n = all.find((x) => x.id === key);
  if (!n) return null;
  const byId = new Map(all.map((x) => [x.id, x]));
  const connected = [];
  for (const l of g.links || []) {
    if (l.kind === "perspective") continue;
    const other = l.source === n.id ? l.target : l.target === n.id ? l.source : null;
    if (other && byId.has(other)) {
      const o = byId.get(other);
      connected.push({ id: other, title: o.title, kind: o.kind, relation: l.kind });
    }
  }
  const repo = (g.site || {}).repo;
  return {
    ...brief(n),
    aliases: n.aliases || [],
    body: n.body || "",
    connected,
    github: repo ? `https://github.com/${repo}/blob/main/${n.id}` : "",
  };
}

export function perspectives(g) {
  return PERSPECTIVES.map((p) => {
    const members = items(g).filter((n) => (n.perspectives || []).includes(p));
    const wiki = members.filter((n) => n.kind !== "note").sort((a, b) => a.title.localeCompare(b.title));
    return {
      perspective: p,
      notes: members.filter((n) => n.kind === "note").length,
      wiki_pages: wiki.length,
      pages: wiki.slice(0, 50).map((n) => ({ id: n.id, title: n.title })),
    };
  });
}

export function recent(g, { perspective, limit }) {
  return items(g)
    .filter((n) => n.kind === "note" && (!perspective || (n.perspectives || []).includes(perspective)))
    .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
    .slice(0, clamp(limit, 1, 100, 20))
    .map(brief);
}

function wikiIndex(g) {
  const lines = ["# Wiki index", ""];
  for (const p of perspectives(g)) {
    if (!p.pages.length) continue;
    lines.push(`## ${p.perspective}`, "", ...p.pages.map((x) => `- ${x.title} (${x.id})`), "");
  }
  return lines.length > 2 ? lines.join("\n") : "No wiki pages yet.";
}

// ---------- JSON-RPC ----------

const text = (value) => ({ content: [{ type: "text", text: typeof value === "string" ? value : JSON.stringify(value, null, 1) }] });
const toolError = (message) => ({ ...text(message), isError: true });
const rpcError = (id, code, message) => ({ jsonrpc: "2.0", id, error: { code, message } });

async function callTool(name, args, env, submit) {
  args = args && typeof args === "object" ? args : {};
  if (args.perspective && !PERSPECTIVES.includes(args.perspective)) {
    return toolError(`perspective must be one of ${PERSPECTIVES.join(", ")}`);
  }
  if (name === "suggest_link") {
    const { data } = await submit(
      { url: args.url, note: args.note, perspectives: args.perspectives, name: args.name, code: args.invite_code },
      env,
      { channel: "mcp" },
    );
    return data.ok ? text(data) : toolError(data.error);
  }
  let g;
  try {
    g = await loadGraph(env);
  } catch (e) {
    return toolError(e.message);
  }
  if (name === "search_knowledge") {
    if (!String(args.query || "").trim()) return toolError("query is required");
    return text(search(g, args));
  }
  if (name === "get_item") {
    const item = getItem(g, args.id);
    return item ? text(item) : toolError(`No item with id ${JSON.stringify(args.id)}. Use search_knowledge to find ids.`);
  }
  if (name === "list_perspectives") return text(perspectives(g));
  if (name === "recent_items") return text(recent(g, args));
  return null;
}

async function dispatch(msg, env, submit) {
  const { id, method, params = {} } = msg;
  switch (method) {
    case "initialize": {
      const asked = params.protocolVersion;
      return {
        jsonrpc: "2.0",
        id,
        result: {
          protocolVersion: PROTOCOL_VERSIONS.includes(asked) ? asked : PROTOCOL_VERSIONS[0],
          capabilities: { tools: {}, resources: {} },
          serverInfo: { name: "better-human-knowledge", title: "Better Human Knowledge", version: "1.0.0" },
          instructions: INSTRUCTIONS,
        },
      };
    }
    case "ping":
      return { jsonrpc: "2.0", id, result: {} };
    case "tools/list":
      return { jsonrpc: "2.0", id, result: { tools: TOOLS } };
    case "tools/call": {
      if (!TOOLS.some((t) => t.name === params.name)) return rpcError(id, -32602, `Unknown tool: ${params.name}`);
      return { jsonrpc: "2.0", id, result: await callTool(params.name, params.arguments, env, submit) };
    }
    case "resources/list":
      return {
        jsonrpc: "2.0",
        id,
        result: {
          resources: [
            {
              uri: "knowledge://wiki/index",
              name: "wiki-index",
              title: "Wiki index",
              description: "Every concept and entity page, grouped by perspective",
              mimeType: "text/markdown",
            },
          ],
        },
      };
    case "resources/read": {
      if (params.uri !== "knowledge://wiki/index") return rpcError(id, -32002, `Unknown resource: ${params.uri}`);
      const g = await loadGraph(env).catch(() => null);
      const body = g ? wikiIndex(g) : "The collection couldn't be loaded.";
      return { jsonrpc: "2.0", id, result: { contents: [{ uri: params.uri, mimeType: "text/markdown", text: body }] } };
    }
    default:
      return rpcError(id, -32601, `Method not found: ${method}`);
  }
}

const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

export function infoPage(url) {
  const u = esc(url);
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Better Human Knowledge MCP</title>
<style>body{font:17px/1.5 -apple-system,system-ui,sans-serif;max-width:36rem;margin:2.5rem auto;padding:0 1.2rem;color:#1f2a2e;background:#eef2f0}
code{background:#fff;padding:.15rem .35rem;border-radius:6px;word-break:break-all}h1{font-size:1.5rem}a{color:#1f8a9e}</style></head><body>
<h1>This is an AI connector, not a web page</h1>
<p>Better Human Knowledge speaks MCP here, so AI assistants such as Claude can search the collection,
read notes and wiki pages, and suggest new links.</p>
<p><b>Connector URL:</b><br><code>${u}</code></p>
<p><b>Claude (web, desktop, mobile):</b> Settings, Connectors, Add custom connector, paste the URL.</p>
<p><b>Claude Code:</b><br><code>claude mcp add --transport http better-human-knowledge ${u}</code></p>
<p>To browse or add links yourself, use the website:
<a href="https://simbasl.github.io/knowledge_collections/">simbasl.github.io/knowledge_collections</a></p>
</body></html>`;
}

export async function handleMcp(request, env, submit) {
  const headers = {
    "content-type": "application/json",
    "access-control-allow-origin": env.ALLOWED_ORIGIN || "*",
  };
  const accept = request.headers.get("accept") || "";
  if (request.method === "GET" && accept.includes("text/html") && !accept.includes("text/event-stream")) {
    // A person opened the URL in a browser: explain what it is instead of a bare 405.
    return new Response(infoPage(new URL(request.url).href), {
      status: 200,
      headers: { "content-type": "text/html; charset=utf-8" },
    });
  }
  if (request.method !== "POST") {
    // Stateless server: no server-initiated stream (GET) and no sessions to delete (DELETE).
    return new Response(null, { status: 405, headers: { allow: "POST", ...headers } });
  }
  let body;
  try {
    body = await request.json();
  } catch {
    return new Response(JSON.stringify(rpcError(null, -32700, "Parse error")), { status: 400, headers });
  }
  const batch = Array.isArray(body);
  const msgs = batch ? body : [body];
  const out = [];
  for (const m of msgs) {
    if (!m || m.jsonrpc !== "2.0" || typeof m.method !== "string") {
      if (m && m.id !== undefined && m.method === undefined) continue; // a response from the client
      out.push(rpcError(m && m.id !== undefined ? m.id : null, -32600, "Invalid request"));
      continue;
    }
    if (m.id === undefined || m.id === null) continue; // notification
    try {
      out.push(await dispatch(m, env, submit));
    } catch (e) {
      out.push(rpcError(m.id, -32603, `Internal error: ${e.message}`));
    }
  }
  if (!out.length) return new Response(null, { status: 202, headers });
  return new Response(JSON.stringify(batch ? out : out[0]), { status: 200, headers });
}
