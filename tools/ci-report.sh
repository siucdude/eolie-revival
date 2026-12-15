#!/bin/sh
# What did not pass in a GitHub Actions CI run, a few lines per job.
#
#   tools/ci-report.sh            latest run of the current branch
#   tools/ci-report.sh <run-id>   a given run (gh run list)
#
# Reads job logs through the API: "gh run view --log" prints nothing with
# Ubuntu 24.04's gh 2.45.
set -eu
branch=$(git branch --show-current)
run="${1:-$(gh run list --branch "$branch" --workflow ci.yml --limit 1 \
    --json databaseId -q '.[0].databaseId')}"
repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)
gh run view "$run" --json status,headSha,displayTitle \
    -q '"run '"$run"': \(.status), \(.headSha[0:7]) \(.displayTitle)"'
gh run view "$run" --json jobs \
    -q '.jobs[] | "\(.databaseId) \(.conclusion // "running") \(.name)"' |
while read -r id conclusion name; do
    echo "== $name: $conclusion"
    [ "$conclusion" = running ] && continue
    gh api "repos/$repo/actions/jobs/$id/logs" | sed 's/^[^ ]* //' |
        grep -E '^(FAIL|ERROR|WARN) |^[0-9]+ problem\(s\)|^== FAILED|Fatal Python|^Traceback|^ *File "|^[A-Za-z.]*Error: |core dumped|^Mutter terminated' |
        grep -v '^0 problem' | head -40 || true
done
