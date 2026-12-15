"""CLI: python -m kcbot {discover,comment,add,reindex}"""
from __future__ import annotations

import argparse
import os
import re
import sys
import traceback

from . import discover, gh, store
from .config import ROOT
from .process import Item, process


def parse_command(body: str, count: int) -> tuple[str, list[int] | list[str]]:
    """Parse the first line of a comment.

    Returns ("approve", [numbers]), ("reject", []), ("add", [urls]) or ("none", []).
    """
    first = (body or "").strip().splitlines()[0].strip() if (body or "").strip() else ""
    m = re.match(r"^/(approve|reject|add)\b(.*)$", first, re.I)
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
    return "reject", []


def _why_after_urls(body: str) -> str:
    """Text after the /add line is used as the 'why I saved it' reason."""
    lines = body.strip().splitlines()
    return "\n".join(lines[1:]).strip()


def run_items(items: list[Item]) -> tuple[list[str], list[str]]:
    saved, failed = [], []
    for it in items:
        try:
            path = process(it)
            if path:
                saved.append(f"- [{it.title or it.url}]({it.url}) → `{path.relative_to(ROOT).as_posix()}`")
            else:
                saved.append(f"- {it.url} (already in the collection)")
        except Exception as e:
            traceback.print_exc()
            failed.append(f"- {it.url}: `{type(e).__name__}: {e}`")
    store.rebuild_index()
    return saved, failed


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
        items = [Item(url=d["url"], type=d["type"], title=d["title"], why=d["why"], tags=d["tags"],
                      source=d.get("source", "daily")) for d in chosen]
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
    sub.add_parser("reindex", help="rebuild INDEX.md from the notes")
    sub.add_parser("validate", help="check every note has the required frontmatter")
    args = p.parse_args(argv)

    if args.cmd == "discover":
        discover.run(dry_run=args.dry_run)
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
