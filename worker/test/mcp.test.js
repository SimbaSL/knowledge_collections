import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { resetCache, score } from "../src/mcp.js";

const graph = {
  site: { repo: "SimbaSL/knowledge_collections" },
  nodes: [
    { id: "p:sleeping", kind: "perspective", title: "Sleeping", perspectives: ["sleeping"] },
    { id: "wiki/concepts/sleep-pressure.md", kind: "concept", title: "Sleep pressure", aliases: ["adenosine"],
      summary: "Why we get sleepy", perspectives: ["sleeping"], body: "Adenosine builds up." },
    { id: "notes/posts/2026-12-18-coffee.md", kind: "note", type: "post", title: "Coffee and sleep",
      summary: "Late coffee cuts deep sleep", tags: ["caffeine"], perspectives: ["sleeping", "eating"],
      url: "https://example.com/c", date: "2026-12-18", body: "Caffeine blocks adenosine." },
  ],
  links: [
    { source: "wiki/concepts/sleep-pressure.md", target: "notes/posts/2026-12-18-coffee.md", kind: "source" },
    { source: "wiki/concepts/sleep-pressure.md", target: "p:sleeping", kind: "perspective" },
  ],
};
const env = { GITHUB_TOKEN: "t", REPO: "SimbaSL/knowledge_collections", INBOX_ISSUE: "1",
  INVITES: JSON.stringify({ abc: "Anna" }), GRAPH_URL: "https://g.example/graph.json" };

function rpc(body, method = "POST") {
  return new Request("https://w.example/mcp", {
    method, headers: { "content-type": "application/json", accept: "application/json, text/event-stream" },
    body: method === "POST" ? JSON.stringify(body) : undefined,
  });
}

function mockFetch(t, github = []) {
  resetCache();
  return t.mock.method(globalThis, "fetch", async (url, init) => {
    if (String(url).startsWith("https://api.github.com")) {
      github.push(JSON.parse(init.body).body);
      return new Response("{}", { status: 201 });
    }
    return new Response(JSON.stringify(graph));
  });
}

async function call(name, args, e = env) {
  const res = await worker.fetch(rpc({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name, arguments: args } }), e);
  const out = await res.json();
  return { isError: !!out.result.isError, value: out.result.content[0].text };
}

test("initialize negotiates a supported version, notifications get 202", async () => {
  let res = await worker.fetch(rpc({ jsonrpc: "2.0", id: 1, method: "initialize",
    params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } } }), env);
  const init = await res.json();
  assert.equal(init.result.protocolVersion, "2025-06-18");
  assert.ok(init.result.capabilities.tools);
  res = await worker.fetch(rpc({ jsonrpc: "2.0", method: "notifications/initialized" }), env);
  assert.equal(res.status, 202);
  res = await worker.fetch(rpc(null, "GET"), env);
  assert.equal(res.status, 405);
  res = await worker.fetch(rpc({ jsonrpc: "2.0", id: 2, method: "server/discover" }), env);
  assert.equal((await res.json()).error.code, -32601);
});

test("tools/list exposes read-only tools and suggest_link", async () => {
  const res = await worker.fetch(rpc({ jsonrpc: "2.0", id: 1, method: "tools/list" }), env);
  const tools = (await res.json()).result.tools;
  assert.deepEqual(tools.map((t) => t.name),
    ["search_knowledge", "get_item", "list_perspectives", "recent_items", "suggest_link"]);
  assert.ok(tools.filter((t) => t.name !== "suggest_link").every((t) => t.annotations.readOnlyHint));
});

test("search ranks the wiki page first and filters by perspective", async (t) => {
  mockFetch(t);
  const hits = JSON.parse((await call("search_knowledge", { query: "adenosine" })).value);
  assert.deepEqual(hits.map((h) => h.id), ["wiki/concepts/sleep-pressure.md", "notes/posts/2026-12-18-coffee.md"]);
  const eating = JSON.parse((await call("search_knowledge", { query: "adenosine", perspective: "eating" })).value);
  assert.deepEqual(eating.map((h) => h.id), ["notes/posts/2026-12-18-coffee.md"]);
  assert.ok((await call("search_knowledge", { query: "x", perspective: "nope" })).isError);
});

test("get_item returns body, connections and GitHub link", async (t) => {
  mockFetch(t);
  const item = JSON.parse((await call("get_item", { id: "wiki/concepts/sleep-pressure.md" })).value);
  assert.equal(item.body, "Adenosine builds up.");
  assert.deepEqual(item.connected, [{ id: "notes/posts/2026-12-18-coffee.md", title: "Coffee and sleep", kind: "note", relation: "source" }]);
  assert.match(item.github, /blob\/main\/wiki\/concepts/);
  assert.ok((await call("get_item", { id: "nope.md" })).isError);
});

test("perspectives and recent items", async (t) => {
  mockFetch(t);
  const ps = JSON.parse((await call("list_perspectives", {})).value);
  assert.equal(ps.find((p) => p.perspective === "sleeping").wiki_pages, 1);
  const recent = JSON.parse((await call("recent_items", { perspective: "eating" })).value);
  assert.deepEqual(recent.map((r) => r.title), ["Coffee and sleep"]);
});

test("suggest_link needs an invite code unless MCP submissions are open", async (t) => {
  const github = [];
  mockFetch(t, github);
  assert.ok((await call("suggest_link", { url: "https://a.com", name: "Bo" })).isError);
  assert.ok(!(await call("suggest_link", { url: "https://a.com", invite_code: "abc" })).isError);
  // Open web submissions don't open the MCP channel (assistants can't do the robot check).
  assert.ok((await call("suggest_link", { url: "https://a.com", name: "Bo" }, { ...env, OPEN_SUBMISSIONS: "true" })).isError);
  const open = await call("suggest_link", { url: "https://a.com", name: "Bo", perspectives: ["social"] },
    { ...env, MCP_OPEN_SUBMISSIONS: "true" });
  assert.ok(!open.isError);
  assert.deepEqual(github, ["/suggest https://a.com/\nfrom: Anna",
    "/suggest https://a.com/\nfrom: Bo (AI assistant)\nperspectives: social"]);
});

test("score matches the Python implementation's numbers", () => {
  // Same expected value as tests/test_mcp.py::test_score_parity
  assert.equal(score(graph.nodes[1], "adenosine"), 16.2);
});

test("browser GET shows a help page; MCP GET (SSE) still gets 405", async () => {
  let res = await worker.fetch(new Request("https://w.example/mcp", { headers: { accept: "text/html,application/xhtml+xml" } }), env);
  assert.equal(res.status, 200);
  assert.match(await res.text(), /Add custom connector[\s\S]*https:\/\/w\.example\/mcp/);
  res = await worker.fetch(new Request("https://w.example/mcp", { headers: { accept: "text/event-stream" } }), env);
  assert.equal(res.status, 405);
});
