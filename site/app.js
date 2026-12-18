/* Better Human Knowledge: graph explorer + add form. Data: data/graph.json (built by `python -m kcbot site`). */
(async function () {
  const COLORS = {
    eating: "#d9822b", sleeping: "#4b5ba6", exercise: "#2e9e6e", social: "#d3487a", learning: "#1f8a9e",
  };
  const $ = (id) => document.getElementById(id);
  const el = (tag, props = {}, ...kids) => {
    const n = Object.assign(document.createElement(tag), props);
    kids.forEach((k) => n.append(k));
    return n;
  };

  let data;
  try {
    data = await (await fetch("data/graph.json", { cache: "no-store" })).json();
  } catch {
    data = { site: {}, perspectives: Object.keys(COLORS), nodes: [], links: [] };
  }
  const site = data.site || {};
  const P = data.perspectives || Object.keys(COLORS);
  if (site.title) { $("site-title").textContent = site.title; document.title = site.title; }
  $("site-tagline").textContent = site.tagline || "";
  const repo = site.repo || "SimbaSL/knowledge_collections";
  $("contrib-link").href = `https://github.com/${repo}#contribute`;
  $("contrib-link").target = "_blank";

  // Hubs are not in data.nodes as notes; they are the five perspectives.
  const nodes = data.nodes.map((d) => ({ ...d }));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const links = data.links.filter((l) => byId.has(l.source) && byId.has(l.target)).map((l) => ({ ...l }));
  const content = nodes.filter((n) => n.kind !== "perspective");
  $("empty").hidden = content.length > 0;

  // ---------- legend (also the perspective filter) ----------
  let active = null;
  const legend = $("legend");
  P.forEach((p) => {
    const count = content.filter((n) => (n.perspectives || []).includes(p)).length;
    const b = el("button", { type: "button" },
      el("span", { className: "dot" }),
      el("span", { textContent: p[0].toUpperCase() + p.slice(1) }),
      el("span", { className: "count", textContent: String(count) }));
    b.querySelector(".dot").style.background = COLORS[p];
    b.setAttribute("aria-pressed", "false");
    b.addEventListener("click", () => setFilter(active === p ? null : p));
    legend.append(b);
  });

  // ---------- graph ----------
  const svg = d3.select("#graph");
  const root = svg.append("g");
  let W = innerWidth, H = innerHeight;
  const R = () => (W < 600 ? Math.min(W * 0.3, H * 0.3) : Math.min(W, H) * 0.34);
  const hubPos = (p) => {
    const i = P.indexOf(p), a = -Math.PI / 2 + (i * 2 * Math.PI) / P.length;
    return [W / 2 + R() * Math.cos(a), H / 2 + R() * Math.sin(a)];
  };
  const target = (n) => {
    const ps = (n.perspectives || []).filter((p) => P.includes(p));
    if (!ps.length) return [W / 2, H / 2];
    const pts = ps.map(hubPos);
    // Items in several perspectives sit between their hubs, pulled a little toward the centre.
    const k = n.kind === "perspective" ? 1 : 0.78;
    return [W / 2 + (d3.mean(pts, (q) => q[0]) - W / 2) * k, H / 2 + (d3.mean(pts, (q) => q[1]) - H / 2) * k];
  };

  // The day wheel: five soft sectors behind everything.
  const sectors = root.append("g");
  function drawSectors() {
    sectors.selectAll("*").remove();
    const arc = d3.arc().innerRadius(0).outerRadius(R() * 1.45);
    const step = (2 * Math.PI) / P.length;
    P.forEach((p, i) => {
      const mid = i * step; // d3.arc measures from 12 o'clock, clockwise
      sectors.append("path").attr("class", "sector").attr("fill", COLORS[p])
        .attr("transform", `translate(${W / 2},${H / 2})`)
        .attr("d", arc({ startAngle: mid - step / 2, endAngle: mid + step / 2 }));
    });
  }
  drawSectors();

  const linkSel = root.append("g").selectAll("line").data(links).join("line")
    .attr("class", (l) => `link ${l.kind}`);
  const nodeSel = root.append("g").selectAll("g").data(nodes).join("g")
    .attr("class", (n) => `node ${n.kind === "perspective" ? "hub" : n.kind === "note" ? "note" : "page"}`)
    .attr("tabindex", 0).attr("role", "button")
    .attr("aria-label", (n) => `${n.title}${n.summary ? ": " + n.summary : ""}`);
  const radius = (n) => (n.kind === "perspective" ? (innerWidth < 600 ? 20 : 30) : n.kind === "note" ? 5.5 : 10);
  nodeSel.append("circle").attr("r", radius)
    .attr("fill", (n) => COLORS[(n.perspectives || [])[0]] || "#888")
    .attr("fill-opacity", (n) => (n.kind === "note" ? 0.75 : 1));
  nodeSel.append("text").text((n) => n.title.length > 42 ? n.title.slice(0, 40) + "…" : n.title)
    .attr("x", (n) => (n.kind === "perspective" ? 0 : radius(n) + 4))
    .attr("y", (n) => (n.kind === "perspective" ? radius(n) + 20 : 4))
    .attr("text-anchor", (n) => (n.kind === "perspective" ? "middle" : "start"));

  const sim = d3.forceSimulation(nodes)
    .force("link", d3.forceLink(links).id((n) => n.id).distance((l) => (l.kind === "perspective" ? 90 : 40)).strength((l) => (l.kind === "perspective" ? 0.02 : 0.25)))
    .force("charge", d3.forceManyBody().strength((n) => (n.kind === "perspective" ? -400 : n.kind === "note" ? -30 : -90)))
    .force("x", d3.forceX((n) => target(n)[0]).strength((n) => (n.kind === "perspective" ? 1 : 0.12)))
    .force("y", d3.forceY((n) => target(n)[1]).strength((n) => (n.kind === "perspective" ? 1 : 0.12)))
    .force("collide", d3.forceCollide((n) => radius(n) + 3))
    .on("tick", () => {
      nodes.forEach((n) => { n.x = Math.max(12, Math.min(W - 12, n.x)); n.y = Math.max(12, Math.min(H - 12, n.y)); });
      linkSel.attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y)
        .attr("x2", (l) => l.target.x).attr("y2", (l) => l.target.y);
      nodeSel.attr("transform", (n) => `translate(${n.x},${n.y})`);
    });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { sim.stop(); for (let i = 0; i < 300; i++) sim.tick(); sim.on("tick")(); }

  const zoom = d3.zoom().scaleExtent([0.4, 5]).on("zoom", (e) => {
    root.attr("transform", e.transform);
    document.body.classList.toggle("zoomed", e.transform.k > 1.8);
  });
  svg.call(zoom);
  nodeSel.call(d3.drag()
    .on("start", (e, n) => { if (!e.active) sim.alphaTarget(0.2).restart(); n.fx = n.x; n.fy = n.y; })
    .on("drag", (e, n) => { n.fx = e.x; n.fy = e.y; })
    .on("end", (e, n) => { if (!e.active) sim.alphaTarget(0); if (n.kind !== "perspective") { n.fx = null; n.fy = null; } }));
  nodeSel.on("click", (e, n) => open(n)).on("keydown", (e, n) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(n); } });

  addEventListener("resize", () => {
    W = innerWidth; H = innerHeight; drawSectors();
    sim.force("x").x((n) => target(n)[0]); sim.force("y").y((n) => target(n)[1]); sim.alpha(0.4).restart();
  });

  // ---------- neighbours, filter and search ----------
  const neighbours = new Map(nodes.map((n) => [n.id, new Set()]));
  links.forEach((l) => {
    const s = l.source.id || l.source, t = l.target.id || l.target;
    neighbours.get(s).add(t); neighbours.get(t).add(s);
  });

  function setFilter(p) {
    active = p;
    legend.querySelectorAll("button").forEach((b, i) => b.setAttribute("aria-pressed", String(P[i] === p)));
    nodeSel.classed("dim", (n) => p && !(n.perspectives || []).includes(p));
    linkSel.classed("dim", (l) => p && !((l.source.perspectives || []).includes(p) && (l.target.perspectives || []).includes(p)));
  }

  $("search-form").addEventListener("submit", (e) => e.preventDefault());
  $("q").addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    const hit = (n) => q && [n.title, n.summary, ...(n.tags || []), ...(n.aliases || [])].join(" ").toLowerCase().includes(q);
    nodeSel.classed("hit", hit).classed("dim", (n) => q && !hit(n) && n.kind !== "perspective");
    linkSel.classed("dim", !!q);
  });
  $("q").addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const first = nodeSel.filter(".hit").datum();
    if (first) { focusNode(first); open(first); }
  });

  function focusNode(n) {
    svg.transition().duration(500).call(zoom.transform, d3.zoomIdentity.translate(W / 2, H / 2).scale(2).translate(-n.x, -n.y));
  }

  // ---------- detail panel ----------
  const panel = $("panel"), body = $("panel-body");
  const KIND = { note: "Saved item", concept: "Concept", entity: "Entity", perspective: "Perspective" };

  function md(text) {
    return DOMPurify.sanitize(marked.parse(text || ""), { ADD_ATTR: ["target"] });
  }

  function open(n) {
    $("add-panel").hidden = true;
    body.replaceChildren();
    const kind = n.kind === "note" ? `${KIND.note} (${n.type})` : KIND[n.kind] || n.kind;
    body.append(el("span", { className: "kind", textContent: kind }), el("h2", { textContent: n.title }));
    const ps = el("div", { className: "tags" });
    (n.perspectives || []).forEach((p) => { const s = el("span", { className: "persp", textContent: p }); s.style.background = COLORS[p]; ps.append(s); });
    (n.tags || []).forEach((t) => ps.append(el("span", { className: "tag", textContent: t })));
    body.append(ps);
    if (n.summary) body.append(el("p", { textContent: n.summary }));
    if (n.url) body.append(el("a", { className: "source-link", href: n.url, target: "_blank", rel: "noopener", textContent: "Open the original" }));
    if (n.body) {
      const div = el("div", { className: "md" });
      div.innerHTML = md(n.body);
      div.querySelectorAll("a[href]").forEach((a) => {
        const href = a.getAttribute("href");
        if (/^https?:/i.test(href)) { a.target = "_blank"; a.rel = "noopener"; return; }
        if (href.endsWith(".md")) {
          const resolved = new URL(href, "https://x/" + n.id).pathname.slice(1);
          a.addEventListener("click", (e) => { e.preventDefault(); const t = byId.get(resolved); if (t) { focusNode(t); open(t); } });
        }
      });
      body.append(div);
    }
    const near = [...(neighbours.get(n.id) || [])].map((id) => byId.get(id)).filter((m) => m && m.kind !== "perspective");
    if (near.length) {
      body.append(el("h3", { textContent: n.kind === "perspective" ? "In this perspective" : "Connected" }));
      const ul = el("ul", { className: "related" });
      near.slice(0, 60).forEach((m) => {
        const label = m.kind === "note" ? `${m.title} (${m.type})` : `${m.title} (${m.kind})`;
        const b = el("button", { type: "button", textContent: label });
        b.addEventListener("click", () => { focusNode(m); open(m); });
        ul.append(el("li", {}, b));
      });
      body.append(ul);
    }
    if (n.kind !== "perspective") {
      body.append(el("p", { className: "hint" }, el("a", { href: `https://github.com/${repo}/blob/main/${n.id}`, target: "_blank", rel: "noopener", textContent: "View or edit on GitHub" })));
    }
    panel.hidden = false;
    nodeSel.classed("hit", (m) => m.id === n.id);
  }
  $("close-panel").addEventListener("click", () => { panel.hidden = true; nodeSel.classed("hit", false); });

  // ---------- add form ----------
  const chips = $("f-perspectives");
  P.forEach((p) => {
    const lab = el("label", {}, el("input", { type: "checkbox", name: "perspectives", value: p }), el("span", { textContent: p }));
    lab.style.setProperty("--c", COLORS[p]);
    chips.append(lab);
  });
  const openAdd = () => { panel.hidden = true; $("add-panel").hidden = false; $("f-url").focus(); };
  $("open-add").addEventListener("click", openAdd);
  $("empty-add").addEventListener("click", openAdd);
  $("close-add").addEventListener("click", () => { $("add-panel").hidden = true; });
  $("f-name").value = localStorage.getItem("bhk-name") || "";

  // Open the form straight away when a share shortcut or bookmark sends ?url=… (or ?add).
  const params = new URLSearchParams(location.search);
  const shared = params.get("url") || (params.get("text") || "").match(/https?:\/\/\S+/)?.[0];
  const draft = JSON.parse(localStorage.getItem("bhk-draft") || "null");
  if (shared || params.has("add")) {
    openAdd();
    if (shared) $("f-url").value = shared;
    if (params.get("title") && !$("f-note").value) $("f-note").placeholder = params.get("title");
    history.replaceState(null, "", location.pathname);
  } else if (draft) {
    $("f-url").value = draft.url || "";
    $("f-note").value = draft.note || "";
  }

  if (site.turnstile_site_key) {
    const s = el("script", { src: "https://challenges.cloudflare.com/turnstile/v0/api.js", async: true });
    document.head.append(s);
    $("turnstile").className = "cf-turnstile";
    $("turnstile").dataset.sitekey = site.turnstile_site_key;
  }

  $("add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("add-status");
    if (!site.submit_endpoint) {
      status.textContent = "Sending isn't switched on yet. Your link is kept here, so try again later.";
      localStorage.setItem("bhk-draft", JSON.stringify({ url: e.target.url.value, note: e.target.note.value }));
      return;
    }
    const f = e.target;
    const perspectives = [...f.querySelectorAll("input[name=perspectives]:checked")].map((i) => i.value);
    localStorage.setItem("bhk-name", f.name.value);
    status.textContent = "Sending…";
    try {
      const res = await fetch(site.submit_endpoint, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          url: f.url.value, note: f.note.value, name: f.name.value, perspectives,
          turnstile: (f.querySelector("[name='cf-turnstile-response']") || {}).value || "",
        }),
      });
      const j = await res.json();
      status.textContent = j.ok ? "Sent. It will appear on the map once it's reviewed." : j.error;
      if (j.ok) { f.url.value = ""; f.note.value = ""; localStorage.removeItem("bhk-draft"); }
    } catch {
      status.textContent = "Couldn't reach the server. Check your connection and send again.";
    }
  });
})();
