"""Minimal GitHub REST client."""
from __future__ import annotations

import os

import httpx

API = "https://api.github.com"


def _headers(token_env: str = "GITHUB_TOKEN") -> dict:
    token = os.environ.get(token_env) or os.environ.get("GITHUB_TOKEN")
    h = {"Accept": "application/vnd.github+json", "User-Agent": "knowledge-collections-bot",
         "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def request(method: str, path: str, token_env: str = "GITHUB_TOKEN", **kw) -> httpx.Response:
    r = httpx.request(method, f"{API}{path}", headers=_headers(token_env), timeout=60, **kw)
    r.raise_for_status()
    return r


def repo_slug() -> str:
    slug = os.environ.get("GITHUB_REPOSITORY")
    if not slug:
        raise SystemExit("GITHUB_REPOSITORY is not set (owner/name of the knowledge repo)")
    return slug


def create_issue(title: str, body: str, labels: list[str]) -> dict:
    return request("POST", f"/repos/{repo_slug()}/issues", json={"title": title, "body": body, "labels": labels}).json()


def get_issue(number: int) -> dict:
    return request("GET", f"/repos/{repo_slug()}/issues/{number}").json()


def comment(number: int, body: str) -> None:
    request("POST", f"/repos/{repo_slug()}/issues/{number}/comments", json={"body": body})


def react(comment_id: int, content: str = "+1") -> None:
    request("POST", f"/repos/{repo_slug()}/issues/comments/{comment_id}/reactions", json={"content": content})


def close_issue(number: int) -> None:
    request("PATCH", f"/repos/{repo_slug()}/issues/{number}", json={"state": "closed"})


def fork(owner: str, name: str) -> str:
    """Fork into the token owner's account. Returns the fork's URL (existing fork is reused)."""
    r = request("POST", f"/repos/{owner}/{name}/forks", token_env="FORK_TOKEN", json={"default_branch_only": True})
    return r.json()["html_url"]


def repo_info(owner: str, name: str) -> dict:
    return request("GET", f"/repos/{owner}/{name}").json()


def readme(owner: str, name: str) -> str:
    try:
        r = httpx.get(f"{API}/repos/{owner}/{name}/readme",
                      headers=dict(_headers(), Accept="application/vnd.github.raw"), timeout=60)
        r.raise_for_status()
        return r.text
    except httpx.HTTPError:
        return ""


def tree(owner: str, name: str, branch: str, limit: int = 400) -> list[str]:
    try:
        t = request("GET", f"/repos/{owner}/{name}/git/trees/{branch}", params={"recursive": "1"}).json()
    except httpx.HTTPError:
        return []
    return [e["path"] for e in t.get("tree", []) if e.get("type") == "blob"][:limit]
