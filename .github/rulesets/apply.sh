#!/bin/sh
# Apply Job Radar's GitHub rules (maintainer only; needs a public repository or GitHub Pro, and `gh auth login`).
#   main:          only repository admins (the maintainer) push directly; everyone else opens a pull request that
#                  needs the code owner's approval and green checks.
#   tags:          only the maintainer creates, moves or deletes any tag, so no one else can make a new
#                  release (people's Job Radar updates only forward, to the latest release).
#   secret scanning with push protection: GitHub refuses pushes that contain keys.
#   squash merges only: a file added and removed inside a pull request never enters main's history.
# Running it again replaces the rules with the same name.
set -e
cd "$(dirname "$0")"
repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)
for f in main.json release-tags.json; do
  name=$(python3 -c "import json,sys; print(json.load(open('$f'))['name'])")
  id=$(gh api "repos/$repo/rulesets" -q ".[] | select(.name == \"$name\") | .id")
  if [ -n "$id" ]; then gh api -X PUT "repos/$repo/rulesets/$id" --input "$f" >/dev/null; echo "updated: $name"
  else gh api -X POST "repos/$repo/rulesets" --input "$f" >/dev/null; echo "created: $name"; fi
done
gh api -X PATCH "repos/$repo" --input - >/dev/null <<'JSON'
{"security_and_analysis": {"secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "enabled"}},
 "allow_squash_merge": true, "allow_merge_commit": false, "allow_rebase_merge": false, "delete_branch_on_merge": true}
JSON
echo "secret scanning with push protection: on; pull requests merge as one squashed commit; merged branches are deleted"
