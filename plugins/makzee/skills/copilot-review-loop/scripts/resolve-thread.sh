#!/usr/bin/env bash
# Reply to and/or resolve a single PR review thread. Use after a Copilot
# finding has been handled, so each round's open-thread view stays clean.
#
# Usage:
#   resolve-thread.sh --host H --thread THREAD_ID [--reply "text"] [--no-resolve]
#
# Default: post the reply (if given) then resolve the thread.
# --no-resolve: post the reply but leave the thread OPEN (use for skipped /
#               rejected items so the rationale is visible and nothing is hidden).
set -euo pipefail
HOST="" THREAD="" REPLY="" RESOLVE=1
while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="$2"; shift 2;;
    --thread) THREAD="$2"; shift 2;;
    --reply) REPLY="$2"; shift 2;;
    --no-resolve) RESOLVE=0; shift;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
for v in HOST THREAD; do
  if [ -z "${!v}" ]; then echo "missing --$(printf %s "$v" | tr "[:upper:]_" "[:lower:]-")" >&2; exit 2; fi
done
export GH_HOST="$HOST"

if [ -n "$REPLY" ]; then
  gh api graphql -f query='
  mutation($tid:ID!, $body:String!){
    addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$tid, body:$body}){
      comment{ id }
    }
  }' -F tid="$THREAD" -F body="$REPLY" >/dev/null
fi

if [ "$RESOLVE" -eq 1 ]; then
  gh api graphql -f query='
  mutation($tid:ID!){ resolveReviewThread(input:{threadId:$tid}){ thread{ isResolved } } }' \
    -F tid="$THREAD" >/dev/null
  echo "resolved $THREAD"
else
  echo "replied (left open) $THREAD"
fi
