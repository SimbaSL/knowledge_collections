"""Build the website's data file from the notes and the wiki.

`python -m kcbot site` writes `site/data/graph.json`, which `site/index.html` loads to draw the graph:
five perspective hubs, the wiki's concept/entity pages, and the raw notes, with links between them.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import store, wiki
from .config import CONFIG_PATH, PERSPECTIVES, ROOT, SITE_DIR

PERSPECTIVE_INFO = {
    "eating": "Food, nutrition and cooking",
    "sleeping": "Sleep, rest and recovery",
    "exercise": "Movement, sport, dance and fitness",
    "social": "Relationships, community and communication",
    "learning": "Skills, research, technology and ideas",
}
LINK_RE = re.compile(r"\]\(([^)\s]+\.md)\)")


def _strip_details(body: str) -> str:
    """Drop the long collapsed full-text/transcript blocks; the site links to GitHub for those."""
    return re.sub(r"<details>.*?</details>", "", body, flags=re.S).strip()


def _body(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n.*?\n---\n(.*)$", text, re.S)
    return _strip_details(m.group(1) if m else text)


def _site_config() -> dict:
    import yaml

    raw = yaml.safe_load(CONFIG_PATH.read_text()) if CONFIG_PATH.exists() else {}
    return dict((raw or {}).get("site") or {})


def graph_data() -> dict:
    """Everything the website and the MCP servers need: nodes (perspectives, notes, wiki pages) and links."""
    cfg = _site_config()
    nodes, links, ids = [], [], {}

    for p in PERSPECTIVES:
        nodes.append({"id": f"p:{p}", "kind": "perspective", "title": p.capitalize(),
                      "summary": PERSPECTIVE_INFO[p], "perspectives": [p]})

    def node_id(path: Path) -> str:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()

    for path, fm in store.all_notes():
        nid = node_id(path)
        ids[nid] = nid
        persp = [x for x in fm.get("perspectives") or ["learning"] if x in PERSPECTIVES] or ["learning"]
        nodes.append({"id": nid, "kind": "note", "type": fm.get("type", "post"), "title": fm.get("title", path.stem),
                      "url": fm.get("url", ""), "summary": fm.get("summary_line", ""), "tags": fm.get("tags") or [],
                      "date": str(fm.get("date", "")), "perspectives": persp, "body": _body(path)})
        links += [{"source": nid, "target": f"p:{x}", "kind": "perspective"} for x in persp]

    for path, fm, body in wiki.all_pages():
        nid = node_id(path)
        ids[nid] = nid
        persp = [x for x in fm.get("perspectives") or [] if x in PERSPECTIVES] or ["learning"]
        nodes.append({"id": nid, "kind": fm.get("type", "concept"), "title": fm.get("title", path.stem),
                      "summary": fm.get("summary_line", ""), "aliases": fm.get("aliases") or [],
                      "perspectives": persp, "body": _strip_details(body), "updated": str(fm.get("updated", ""))})
        links += [{"source": nid, "target": f"p:{x}", "kind": "perspective"} for x in persp]
        for target in LINK_RE.findall(body):
            tid = node_id((path.parent / target))
            if tid != nid:
                links.append({"source": nid, "target": tid, "kind": "source" if tid.startswith("notes/") else "related"})

    known = {n["id"] for n in nodes}
    links = [l for l in links if l["source"] in known and l["target"] in known]
    seen, unique = set(), []
    for l in links:
        key = (l["source"], l["target"])
        if key not in seen:
            seen.add(key)
            unique.append(l)

    data = {
        "site": {
            "title": cfg.get("title", "Better Human Knowledge"),
            "tagline": cfg.get("tagline", "Crowdsourced knowledge for living better."),
            "repo": cfg.get("repo", "SimbaSL/knowledge_collections"),
            "submit_endpoint": cfg.get("submit_endpoint", ""),
            "turnstile_site_key": cfg.get("turnstile_site_key", ""),
        },
        "perspectives": list(PERSPECTIVES),
        "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "nodes": nodes,
        "links": unique,
    }
    return data


def build(out_dir: Path | None = None) -> Path:
    out_dir = out_dir or SITE_DIR / "data"
    data = graph_data()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "graph.json"
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return out
