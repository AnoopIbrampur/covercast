#!/usr/bin/env bash
# Publishes main's site/ and waits until the live farm page shows the data that is on main.
# Stops at once if it already does, unless this is a rehearsal.
set -euo pipefail

owner=${GITHUB_REPOSITORY%%/*}
url="https://${owner,,}.github.io/${GITHUB_REPOSITORY#*/}/harvest/data.json"
week_in() { python -c 'import json, sys; print(json.load(sys.stdin)["meta"]["data_to"])'; }
live_week() { curl -sf "$url?at=$(date +%s)" | week_in 2>/dev/null || true; }

git fetch -q origin main
want=$(git show origin/main:site/harvest/data.json | week_in)
if [ -z "${REHEARSE:-}" ] && [ "$(live_week)" = "$want" ]; then
  echo "The live page already shows the week ending $want." | tee -a "$GITHUB_STEP_SUMMARY"
  exit 0
fi
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
gh workflow run pages.yml --ref main

run=""
for _ in $(seq 20); do
  sleep 3
  run=$(gh run list --workflow pages.yml --event workflow_dispatch --created ">=$since" --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$run" ] && break
done
[ -n "$run" ] || { echo "::error::The Dashboard workflow did not start."; exit 1; }

for _ in $(seq 60); do
  state=$(gh run view "$run" --json status,conclusion --jq '.status + " " + .conclusion')
  [[ $state == completed* ]] && break
  sleep 5
done
[ "$state" = "completed success" ] || { echo "::error::Publishing ended as: $state"; exit 1; }

for _ in $(seq 20); do
  live=$(live_week)
  if [ "$live" = "$want" ]; then
    echo "The live page shows the week ending $live${REHEARSE:+ (rehearsal: main was not changed)}" | tee -a "$GITHUB_STEP_SUMMARY"
    exit 0
  fi
  sleep 10
done
echo "::error::The live page shows ${live:-nothing}, not $want."
exit 1
