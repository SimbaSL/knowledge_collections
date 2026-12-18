#!/usr/bin/env bash
# Commit any changes and push, rebasing on top of concurrent pushes.
set -euo pipefail
msg="${1:-bot: update}"
git config user.name "knowledge-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A notes INDEX.md state topics wiki
if git diff --cached --quiet; then
  echo "Nothing to commit"; exit 0
fi
git commit -m "$msg"
for i in 1 2 3 4 5; do
  if git push; then exit 0; fi
  git pull --rebase
  sleep $((i * 3))
done
echo "Push failed after retries" >&2; exit 1
