import test from "node:test";
import assert from "node:assert/strict";
import worker, { cleanName, cleanNote, cleanPerspectives, cleanUrl, commentBody, parseInvites } from "../src/index.js";

const env = {
  GITHUB_TOKEN: "t",
  INVITES: JSON.stringify({ "abc-123": "Anna" }),
  REPO: "SimbaSL/knowledge_collections",
  INBOX_ISSUE: "1",
};

function post(body, type = "application/json") {
  return new Request("https://w.example/suggest", {
    method: "POST",
    headers: { "content-type": type },
    body: type === "application/json" ? JSON.stringify(body) : new URLSearchParams(body),
  });
}

test("cleanUrl accepts http(s) links only", () => {
  assert.equal(cleanUrl("https://www.tiktok.com/@a/video/1"), "https://www.tiktok.com/@a/video/1");
  assert.equal(cleanUrl("javascript:alert(1)"), null);
  assert.equal(cleanUrl("https://a.com/x y"), null);
  assert.equal(cleanUrl("https://a.com/\n/approve all"), null);
  assert.equal(cleanUrl(""), null);
});

test("cleanNote strips commands, mentions and fake bot data", () => {
  const n = cleanNote("/approve all\nhi @SimbaSL <!-- kc-data:x -->");
  assert.ok(!n.split("\n").some((l) => l.startsWith("/")));
  assert.ok(!n.includes("@S") && !n.includes("<!--"));
});

test("commentBody starts with /suggest and names the contributor", () => {
  assert.equal(commentBody("https://a.com", "Anna\n/approve", ""), "/suggest https://a.com\nfrom: Anna /approve");
});

test("parseInvites tolerates bad JSON", () => {
  assert.deepEqual(parseInvites("nope"), {});
  assert.deepEqual(parseInvites('["a"]'), {});
});

test("valid suggestion posts a comment to the Inbox issue", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, init });
    return new Response("{}", { status: 201 });
  });
  const res = await worker.fetch(post({ url: "https://youtu.be/x", note: "great", code: "abc-123" }), env);
  const data = await res.json();
  assert.equal(res.status, 200);
  assert.ok(data.ok);
  assert.equal(calls[0].url, "https://api.github.com/repos/SimbaSL/knowledge_collections/issues/1/comments");
  assert.equal(JSON.parse(calls[0].init.body).body, "/suggest https://youtu.be/x\nfrom: Anna\ngreat");
  assert.equal(calls[0].init.headers.authorization, "Bearer t");
});

test("form posts work too", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("{}", { status: 201 }));
  const res = await worker.fetch(post({ url: "https://a.com", code: "abc-123" }, "application/x-www-form-urlencoded"), env);
  assert.equal(res.status, 200);
});

test("wrong invite code is refused without calling GitHub", async (t) => {
  const f = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
  const res = await worker.fetch(post({ url: "https://a.com", code: "nope" }), env);
  assert.equal(res.status, 403);
  assert.equal(f.mock.callCount(), 0);
});

test("bad link is refused", async () => {
  const res = await worker.fetch(post({ url: "not a link", code: "abc-123" }), env);
  assert.equal(res.status, 400);
});

test("GitHub failure is reported", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("{}", { status: 401 }));
  const res = await worker.fetch(post({ url: "https://a.com", code: "abc-123" }), env);
  assert.equal(res.status, 502);
});

test("GET / serves the form page", async () => {
  const res = await worker.fetch(new Request("https://w.example/"), env);
  assert.match(await res.text(), /Save to knowledge/);
});

test("no code and open submissions off is refused", async (t) => {
  const f = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
  const res = await worker.fetch(post({ url: "https://a.com", name: "Bo" }), env);
  assert.equal(res.status, 403);
  assert.equal(f.mock.callCount(), 0);
});

test("open submissions need a name and carry perspectives", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    calls.push({ url, init });
    return new Response("{}", { status: 201 });
  });
  const open = { ...env, OPEN_SUBMISSIONS: "true" };
  let res = await worker.fetch(post({ url: "https://a.com" }), open);
  assert.equal(res.status, 400);
  res = await worker.fetch(post({ url: "https://a.com", name: "Bo @x", perspectives: ["sleeping", "nope", "eating"], note: "hi" }), open);
  assert.equal(res.status, 200);
  assert.equal(JSON.parse(calls[0].init.body).body,
    "/suggest https://a.com/\nfrom: Bo x (website)\nperspectives: eating, sleeping\nhi");
});

test("turnstile is checked when a secret is set", async (t) => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(String(url));
    if (String(url).includes("turnstile")) return new Response(JSON.stringify({ success: false }));
    return new Response("{}", { status: 201 });
  });
  const res = await worker.fetch(post({ url: "https://a.com", name: "Bo", turnstile: "bad" }),
    { ...env, OPEN_SUBMISSIONS: "true", TURNSTILE_SECRET: "s" });
  assert.equal(res.status, 403);
  assert.equal(calls.length, 1);
});

test("helpers clean names and perspectives", () => {
  assert.equal(cleanName(" Ann\n<b> "), "Ann b");
  assert.deepEqual(cleanPerspectives("social, LEARNING,x"), ["social", "learning"]);
});
