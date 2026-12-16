#!/usr/bin/env bash
# List a PR's review threads with the data needed to map a Copilot comment to
# its thread node id (required for resolving / replying). Read-only.
#
# Usage: list-threads.sh --host H --owner O --repo R --pr N
# Emits a JSON array of:
#   {threadId, isResolved, isOutdated, author, path, line, commentDbId, body}
# (path/line/body come from the FIRST comment in each thread.)
# Fetches up to 100 threads — ample for a single PR's Copilot feedback.
set -euo pipefail
HOST="" OWNER="" REPO="" PR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="$2"; shift 2;;
    --owner) OWNER="$2"; shift 2;;
    --repo) REPO="$2"; shift 2;;
    --pr) PR="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
for v in HOST OWNER REPO PR; do
  if [ -z "${!v}" ]; then echo "missing --$(printf %s "$v" | tr "[:upper:]_" "[:lower:]-")" >&2; exit 2; fi
done
export GH_HOST="$HOST"

gh api graphql -f query='
query($o:String!,$r:String!,$n:Int!){
  repository(owner:$o,name:$r){
    pullRequest(number:$n){
      reviewThreads(first:100){
        nodes{
          id isResolved isOutdated
          comments(first:1){ nodes{ databaseId path line originalLine body author{ login } } }
        }
      }
    }
  }
}' -F o="$OWNER" -F r="$REPO" -F n="$PR" \
  | python3 -c '
import sys, json
d = json.load(sys.stdin)
threads = d["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
out = []
for t in threads:
    nodes = (t.get("comments") or {}).get("nodes") or []
    c = nodes[0] if nodes else {}
    out.append({
      "threadId": t["id"], "isResolved": t["isResolved"], "isOutdated": t["isOutdated"],
      "author": (c.get("author") or {}).get("login"),
      "path": c.get("path"), "line": c.get("line") or c.get("originalLine"),
      "commentDbId": c.get("databaseId"), "body": c.get("body"),
    })
print(json.dumps(out, indent=2))
'
