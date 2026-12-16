#!/usr/bin/env bash
# Wait for a NEW GitHub Copilot review to land on a PR, then exit.
#
# Designed to be launched as a background command: it sleeps INITIAL_WAIT
# seconds (Copilot rarely posts sooner), then polls every INTERVAL seconds
# until Copilot submits a review against HEAD_SHA that is newer than
# SINCE_EPOCH. On success it prints a one-line JSON summary and exits 0.
# On timeout it exits 3. Any usage error exits 2.
#
# Usage:
#   poll-for-review.sh --host H --owner O --repo R --pr N \
#       --since EPOCH_OR_ISO --head SHA [--initial 240] [--interval 60] [--max 1800]
#
# All GitHub calls are read-only.
set -euo pipefail

HOST="" OWNER="" REPO="" PR="" SINCE="" HEAD="" INITIAL=240 INTERVAL=60 MAX=1800
while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="$2"; shift 2;;
    --owner) OWNER="$2"; shift 2;;
    --repo) REPO="$2"; shift 2;;
    --pr) PR="$2"; shift 2;;
    --since) SINCE="$2"; shift 2;;
    --head) HEAD="$2"; shift 2;;
    --initial) INITIAL="$2"; shift 2;;
    --interval) INTERVAL="$2"; shift 2;;
    --max) MAX="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
for v in HOST OWNER REPO PR SINCE HEAD; do
  if [ -z "${!v}" ]; then echo "missing --$(printf %s "$v" | tr "[:upper:]_" "[:lower:]-")" >&2; exit 2; fi
done
export GH_HOST="$HOST"

# Returns the matching review as JSON on stdout (and exits 0) if found, else nothing.
check_once() {
  gh api "repos/$OWNER/$REPO/pulls/$PR/reviews" --paginate 2>/dev/null \
    | SINCE="$SINCE" HEAD="$HEAD" python3 -c '
import sys, json, os
from datetime import datetime, timezone
head = os.environ["HEAD"]
def epoch(s):
    if not s: return 0
    return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
# --since accepts either an epoch int or an ISO-8601 timestamp (e.g. the
# value `date -u +%Y-%m-%dT%H:%M:%SZ` prints).
def parse_since(s):
    s = (s or "").strip()
    try:
        return int(s)
    except ValueError:
        return epoch(s)
since = parse_since(os.environ["SINCE"])
try:
    reviews = json.load(sys.stdin)
except Exception:
    sys.exit(0)
hits = []
for r in reviews:
    u = (r.get("user") or {}).get("login","") or ""
    if "copilot" not in u.lower():
        continue
    sub = epoch(r.get("submitted_at"))
    cid = r.get("commit_id") or ""
    # A genuinely new review: submitted after we requested it, and ideally
    # against the head we pushed. Accept head match first; fall back to time.
    if cid == head and sub >= since:
        hits.append((2, sub, r))
    elif sub > since:
        hits.append((1, sub, r))
if not hits:
    sys.exit(0)
hits.sort(key=lambda x:(x[0],x[1]))
_,_,r = hits[-1]
print(json.dumps({"review_id": r.get("id"), "state": r.get("state"),
                  "commit_id": r.get("commit_id"), "submitted_at": r.get("submitted_at"),
                  "head_match": (r.get("commit_id")==head)}))
'
}

echo "[poller] sleeping initial ${INITIAL}s before first check (PR #$PR, head ${HEAD:0:8})" >&2
sleep "$INITIAL"

elapsed="$INITIAL"
while :; do
  out="$(check_once || true)"
  if [ -n "$out" ]; then
    echo "$out"
    exit 0
  fi
  if [ "$elapsed" -ge "$MAX" ]; then
    echo '{"timeout": true, "waited_seconds": '"$elapsed"'}'
    exit 3
  fi
  echo "[poller] no new review yet (waited ${elapsed}s); checking again in ${INTERVAL}s" >&2
  sleep "$INTERVAL"
  elapsed=$((elapsed + INTERVAL))
done
