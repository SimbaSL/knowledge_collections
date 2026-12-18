"""CLI: python -m kcbot {discover,comment,add,topic,budget,reindex,validate}"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from dataclasses import asdict

from . import budget, discover, gh, store, suggest, topics, wiki
from .config import PENDING_PATH, ROOT
from .process import Item, process


def parse_command(body: str, count: int) -> tuple[str, list[int] | list[str]]:
    """Parse the first line of a comment.

    Returns ("approve", [numbers]), ("reject", []), ("add", [urls]) or ("none", []).
    """
    first = (body or "").strip().splitlines()[0].strip() if (body or "").strip() else ""
    m = re.match(r"^/(approve|reject|add|set)\b(.*)$", first, re.I)
    if not m:
        return "none", []
    cmd, rest = m.group(1).lower(), m.group(2)
    if cmd == "approve":
        if re.search(r"\ball\b", rest, re.I):
            return "approve", list(range(1, count + 1))
        nums: list[int] = []
        for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", rest):
            lo, hi = int(a), int(b or a)
            nums += [n for n in range(lo, hi + 1) if 1 <= n <= count and n not in nums]
        return "approve", nums
    if cmd == "add":
        return "add", re.findall(r"https?://\S+", body)
    if cmd == "set":
        return "set", [rest.strip()]
    return "reject", []


def _why_after_urls(body: str) -> str:
    """Text after the /add line is used as the 'why I saved it' reason."""
    lines = body.strip().splitlines()
    return "\n".join(lines[1:]).strip()


def load_pending() -> list[Item]:
    return [Item(**d) for d in json.loads(PENDING_PATH.read_text())] if PENDING_PATH.exists() else []


def save_pending(items: list[Item]) -> None:
    PENDING_PATH.parent.mkdir(parents=True, exist_ok=True)
    PENDING_PATH.write_text(json.dumps([asdict(i) for i in items], indent=1) + "\n")


def run_items(items: list[Item]) -> tuple[list[str], list[str]]:
    """Process items. Items that would break the daily budget are queued for the next run."""
    saved, failed, deferred = [], [], []
    for it in items:
        if deferred:  # budget already hit: queue the rest without trying
            deferred.append(it)
            continue
        try:
            path = process(it)
            if path:
                saved.append(f"- [{it.title or it.url}]({it.url}) → `{path.relative_to(ROOT).as_posix()}`")
                compile_wiki(path)
            else:
                saved.append(f"- {it.url} (already in the collection)")
        except budget.BudgetExceeded as e:
            print(f"[budget] {e}", file=sys.stderr)
            deferred.append(it)
        except Exception as e:
            traceback.print_exc()
            failed.append(f"- {it.url}: `{type(e).__name__}: {e}`")
    if deferred:
        queued = load_pending()
        known = {store.normalize_url(i.url) for i in queued}
        save_pending(queued + [i for i in deferred if store.normalize_url(i.url) not in known])
        saved += [f"- {i.url} (queued: daily budget reached, saved automatically on the next run)" for i in deferred]
    store.rebuild_index()
    return saved, failed


def compile_wiki(path) -> None:
    """Update the wiki from a new note. The note is already saved, so failures here never lose it."""
    try:
        pages = wiki.ingest(path)
        print(f"[wiki] {path.name}: {', '.join(p.stem for p in pages)}")
    except budget.BudgetExceeded as e:
        print(f"[wiki] queued {path.name}: {e}", file=sys.stderr)
        wiki.queue(path)
    except Exception:
        traceback.print_exc()
        wiki.queue(path)


def run_pending() -> None:
    for path in wiki.take_queue():
        compile_wiki(path)
    items = load_pending()
    if not items:
        return
    save_pending([])
    saved, failed = run_items(items)
    print("Pending items:\n" + "\n".join(saved + failed))


def cmd_comment() -> None:
    number = int(os.environ["ISSUE_NUMBER"])
    body = os.environ.get("COMMENT_BODY", "")
    issue = gh.get_issue(number)
    data = discover.parse_issue_data(issue.get("body", ""))
    action, args = parse_command(body, len(data))
    seen = store.load_seen()

    if action == "none":
        print("No command in comment")
        return
    if action == "reject":
        for d in data:
            store.mark_seen(seen, d["url"], "rejected")
        store.save_seen(seen)
        gh.comment(number, "Rejected. These links won't be suggested again.")
        gh.close_issue(number)
        return
    if action == "set":
        try:
            msg = topics.apply_set_command(args[0])
        except ValueError as e:
            msg = f"Could not change the topic: {e}\n\n{topics.SET_HELP}"
        gh.comment(number, msg)
        return
    if action == "add":
        if not args:
            gh.comment(number, "No URL found. Use `/add https://...` and put an optional reason on the next lines.")
            return
        items = [Item(url=u.rstrip(").,>"), why=_why_after_urls(body), source="manual") for u in args]
    else:  # approve
        if not data:
            gh.comment(number, "This issue has no daily picks to approve. Use `/add <url>` instead.")
            return
        if not args:
            gh.comment(number, f"No valid item numbers found. Use e.g. `/approve 1 3 5` (1-{len(data)}) or `/approve all`.")
            return
        chosen = [d for d in data if d["n"] in args]
        try:
            persp = {t.name: t.perspectives for t in topics.load_topics()}
        except Exception:
            persp = {}
        items = [Item(url=d["url"], type=d["type"], title=d["title"], why=d["why"], tags=d["tags"],
                      source=d.get("source", "daily"), snippet=d.get("snippet", ""),
                      perspectives=d.get("perspectives") or persp.get(d.get("topic", ""), [])) for d in chosen]
        for d in data:
            store.mark_seen(seen, d["url"], "approved" if d["n"] in args else "skipped")

    saved, failed = run_items(items)
    for it in items:
        store.mark_seen(seen, it.url, "saved")
    store.save_seen(seen)
    msg = "Saved and pushed:\n" + ("\n".join(saved) or "- (nothing)")
    if failed:
        msg += "\n\nFailed:\n" + "\n".join(failed)
    gh.comment(number, msg)
    if action == "approve" and not failed:
        gh.close_issue(number)
    if failed:
        sys.exit(1)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="kcbot")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover", help="find today's picks and open a review issue")
    d.add_argument("--dry-run", action="store_true", help="print the issue instead of opening it")
    sub.add_parser("comment", help="handle an /approve, /reject or /add comment (reads env)")
    a = sub.add_parser("add", help="save one URL right now")
    a.add_argument("url")
    a.add_argument("--why", default="", help="why you are saving it")
    a.add_argument("--tags", default="", help="comma-separated tags")
    a.add_argument("--type", default="", choices=["", "repo", "video", "post", "paper"])
    sub.add_parser("pending", help="save items queued when the budget ran out")
    sub.add_parser("suggest", help="queue a contributor's /suggest comment (reads env)")
    t = sub.add_parser("topic", help="manage topics")
    tsub = t.add_subparsers(dest="topic_cmd", required=True)
    tsub.add_parser("add", help="answer a few questions to create a topic")
    tsub.add_parser("list", help="show every topic and its settings")
    ts = tsub.add_parser("set", help="change a topic, e.g. bachata min_views=300000")
    ts.add_argument("spec", nargs="+")
    tsub.add_parser("from-issue", help="create a topic from a 'New topic' issue form (reads env)")
    w = sub.add_parser("wiki", help="the compiled concept/entity wiki")
    wsub = w.add_subparsers(dest="wiki_cmd", required=True)
    wi = wsub.add_parser("ingest", help="compile one or more notes into the wiki")
    wi.add_argument("notes", nargs="+")
    wsub.add_parser("index", help="rebuild wiki/index.md")
    sub.add_parser("site", help="build the website data (site/data/graph.json)")
    mp = sub.add_parser("mcp", help="run the MCP server over stdio (for Claude Code and other MCP clients)")
    mp.add_argument("--data", help="read a published graph.json URL instead of this clone")
    sub.add_parser("budget", help="show today's Claude API spend")
    sub.add_parser("reindex", help="rebuild INDEX.md from the notes")
    sub.add_parser("validate", help="check every note has the required frontmatter")
    args = p.parse_args(argv)

    if args.cmd == "discover":
        if not args.dry_run:
            run_pending()
        discover.run(dry_run=args.dry_run)
    elif args.cmd == "pending":
        run_pending()
    elif args.cmd == "suggest":
        suggest.handle_comment_env()
    elif args.cmd == "topic":
        if args.topic_cmd == "add":
            print(f"Saved {topics.wizard()}")
        elif args.topic_cmd == "list":
            print(topics.list_topics())
        elif args.topic_cmd == "set":
            print(topics.apply_set_command(" ".join(args.spec)))
        elif args.topic_cmd == "from-issue":
            topics.from_issue_env()
    elif args.cmd == "wiki":
        if args.wiki_cmd == "ingest":
            from pathlib import Path
            for n in args.notes:
                compile_wiki(Path(n).resolve())
        else:
            print(wiki.rebuild_index())
    elif args.cmd == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main(args.data)
    elif args.cmd == "site":
        from . import site
        print(site.build())
    elif args.cmd == "budget":
        print(budget.current().summary())
    elif args.cmd == "comment":
        cmd_comment()
    elif args.cmd == "add":
        tags = [t.strip() for t in args.tags.split(",") if t.strip()]
        saved, failed = run_items([Item(url=args.url, why=args.why, tags=tags, type=args.type)])
        print("\n".join(saved + failed))
        seen = store.load_seen()
        store.mark_seen(seen, args.url, "saved")
        store.save_seen(seen)
        if failed:
            sys.exit(1)
    elif args.cmd == "reindex":
        print(store.rebuild_index())
    elif args.cmd == "validate":
        problems = store.validate_notes()
        print("\n".join(problems) or "All notes valid")
        if problems:
            sys.exit(1)


if __name__ == "__main__":
    main()
