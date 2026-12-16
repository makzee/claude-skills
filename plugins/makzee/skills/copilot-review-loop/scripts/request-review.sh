#!/usr/bin/env bash
# Request (or re-request) a GitHub Copilot review on a PR via GraphQL.
# This is the API equivalent of clicking "Re-request review" on Copilot
# in the PR UI. Prints the request epoch (seconds) on success so the
# poller can detect reviews submitted after this moment.
#
# Usage: request-review.sh --host H --pr-node ID --bot-id BOT_ID
set -euo pipefail
HOST="" PR_NODE="" BOT_ID=""
while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="$2"; shift 2;;
    --pr-node) PR_NODE="$2"; shift 2;;
    --bot-id) BOT_ID="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
for v in HOST PR_NODE BOT_ID; do
  if [ -z "${!v}" ]; then echo "missing --$(printf %s "$v" | tr "[:upper:]_" "[:lower:]-")" >&2; exit 2; fi
done
export GH_HOST="$HOST"

# union:true so we add Copilot without dropping any human reviewers already
# requested on the PR.
gh api graphql -f query='
mutation($prId:ID!, $botIds:[ID!]) {
  requestReviews(input:{pullRequestId:$prId, botIds:$botIds, union:true}) {
    pullRequest { id }
  }
}' -F prId="$PR_NODE" -F botIds="$BOT_ID" >/dev/null

# Request timestamp (epoch). The poller treats reviews at/after this as new.
date +%s
