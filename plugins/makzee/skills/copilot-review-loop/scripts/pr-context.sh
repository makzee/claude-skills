#!/usr/bin/env bash
# Resolve everything the review loop needs about a PR, as one JSON blob.
# Read-only. Run from inside the repo checkout.
#
# Usage: pr-context.sh [PR-number-or-url]   (blank => current branch)
#
# Emits JSON:
# {
#   "host","owner","repo","number","url","headRefName","headSha",
#   "prNodeId",                 # GraphQL id for the pullRequest
#   "copilotBotId",             # GraphQL Bot id (null if Copilot never reviewed)
#   "copilotLogin",
#   "latestCopilotReview": {id,state,commit_id,submitted_at} | null,
#   "latestCopilotReviewedHead": bool   # did Copilot review the current head?
# }
set -euo pipefail

ARG="${1:-}"

# gh auto-detects the enterprise host from the repo remote for `pr`/`repo`,
# but `gh api` needs GH_HOST. Derive it from the resolved PR/repo url.
URL="$(gh pr view ${ARG:+"$ARG"} --json url -q .url || true)"
if [ -z "$URL" ]; then
  echo '{"error":"could not resolve PR; pass a PR number/url or check out the PR branch"}' >&2
  exit 1
fi
HOST="$(printf '%s' "$URL" | sed -E 's#https?://([^/]+)/.*#\1#')"
export GH_HOST="$HOST"

read -r OWNER REPO NUMBER HEADREF HEADSHA <<<"$(
  gh pr view ${ARG:+"$ARG"} --json number,headRefName,headRefOid,url \
    -q '[(.url|capture("https?://[^/]+/(?<o>[^/]+)/(?<r>[^/]+)/").o),
         (.url|capture("https?://[^/]+/(?<o>[^/]+)/(?<r>[^/]+)/").r),
         (.number|tostring), .headRefName, .headRefOid] | @tsv'
)"

# pullRequest node id
PR_NODE="$(gh api graphql -f query='query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){id}}}' \
  -F o="$OWNER" -F r="$REPO" -F n="$NUMBER" -q '.data.repository.pullRequest.id')"

# Copilot identity + latest Copilot review, from the PR's own reviews
# (host-agnostic: once Copilot has reviewed the PR, its bot node_id is present).
gh api "repos/$OWNER/$REPO/pulls/$NUMBER/reviews" --paginate \
  | HOST="$HOST" OWNER="$OWNER" REPO="$REPO" NUMBER="$NUMBER" URL="$URL" \
    HEADREF="$HEADREF" HEADSHA="$HEADSHA" PR_NODE="$PR_NODE" \
    python3 -c '
import sys, json, os
reviews = json.load(sys.stdin)
cop = [r for r in reviews if "copilot" in ((r.get("user") or {}).get("login","") or "").lower()]
bot_id = None; login = None; latest = None
if cop:
    login = cop[0]["user"]["login"]
    bot_id = cop[0]["user"].get("node_id")
    latest = sorted(cop, key=lambda r: r.get("submitted_at") or "")[-1]
head = os.environ["HEADSHA"]
out = {
  "host": os.environ["HOST"], "owner": os.environ["OWNER"], "repo": os.environ["REPO"],
  "number": int(os.environ["NUMBER"]), "url": os.environ["URL"],
  "headRefName": os.environ["HEADREF"], "headSha": head,
  "prNodeId": os.environ["PR_NODE"] or None,
  "copilotBotId": bot_id, "copilotLogin": login,
  "latestCopilotReview": ({"id": latest.get("id"), "state": latest.get("state"),
                            "commit_id": latest.get("commit_id"),
                            "submitted_at": latest.get("submitted_at")} if latest else None),
  "latestCopilotReviewedHead": bool(latest and latest.get("commit_id")==head),
}
print(json.dumps(out, indent=2))
'
