---
name: copilot-review-loop
description: Automate the iterative GitHub Copilot PR review cycle end-to-end — request a Copilot review, wait for it, assess which findings are real, fix them in a separate agent, push, re-request, and repeat until Copilot has no actionable feedback. Use when the user wants the loop: run/drive/loop Copilot review on a PR, auto-fix Copilot feedback until clean, "fix what copilot finds and repeat", "do the copilot review cycle", "keep re-requesting copilot until it's happy", or hands off a PR for automated Copilot back-and-forth. The defining signal is repetition / until-clean / fix-and-re-request. Do NOT use for a single one-off review request with no fixing loop, for checking whether feedback was already addressed (that's /makzee:recheck-pr), or for producing a one-shot code review (that's /makzee:review). Review/fix automation only — feature development is done separately. Interactive Claude Code sessions only, not CI.
---

# Copilot Review Loop

Drive the full Copilot review iteration on a PR without the human babysitting it:
request a review, wait for Copilot, judge the feedback, fix the real items, push,
re-request, repeat — stopping when Copilot has nothing actionable left or the
round cap is reached.

**This skill only reviews and fixes.** It does not develop features. It assumes
the PR already exists and Copilot is configured to review PRs in the repo.

Requires `gh` (authenticated with a user token that can request reviews and resolve threads), `python3`, and bash. Copilot code review must be enabled for the repo, and Copilot must already have reviewed the PR once.

**Not for unattended/CI runs.** The loop waits minutes per round, ends its turn while a background poller runs, and pushes fixes, which the plugin's unattended rules forbid. If the run is unattended (`CI=true` / `GITHUB_ACTIONS=true`, or the session says so), stop and say so.

## Defaults

- **Fully autonomous** until clean: assess → fix → commit → push → re-request → repeat, no per-round approval.
- **Nitpick policy:** keep fixing *real* nitpicks on every round **except the last**. Every round before the cap fixes every real finding (substantive + nitpick); the final round (round `MAX_ROUNDS`) fixes only *real + substantive* findings and skips real nitpicks — there is no further review round to validate nitpick polish, so the last pass spends effort only on what actually matters. False positives are always rejected, never fixed.
- **Threads:** resolve the Copilot threads that were addressed (with a short reply saying what changed); leave skipped/false-positive threads open with a one-line reply explaining why.
- **Safety cap:** `MAX_ROUNDS` = **5**. Stop after that many rounds even if not clean, and report. The user may set a different cap in the request.
- **Review and fixing run in separate subagents** (see `references/agent-prompts.md`).

## Arguments

- A PR number (`123`), `#123`, or PR URL → that PR.
- Nothing → resolve from the current branch.
- An optional wait time (e.g. "wait 6 minutes", "initial wait 180s") overrides the **240s** default initial wait. Poll interval after that is **60s**.

## Scripts (in `${CLAUDE_SKILL_DIR}/scripts/`, all read-only except where noted)

Call them by that full path; the working directory is the repo checkout.

| Script | Purpose |
|---|---|
| `pr-context.sh [PR]` | Resolve host/owner/repo/number/headSha, PR node id, Copilot bot node id, and the latest Copilot review (+ whether it already reviewed the current head). Run from the repo. |
| `request-review.sh --host --pr-node --bot-id` | Re-request a Copilot review via GraphQL (`requestReviews` + `botIds`, `union:true`). Prints the request epoch. **Mutates.** |
| `poll-for-review.sh --host --owner --repo --pr --since --head [--initial 240] [--interval 60] [--max 1800]` | Sleep, then poll until Copilot submits a review newer than `--since` (preferring one whose `commit_id == --head`). Exit 0 + JSON on success, 3 on timeout. Launch **in the background**. |
| `list-threads.sh --host --owner --repo --pr` | Map Copilot comments → thread node ids (needed to resolve/reply). |
| `resolve-thread.sh --host --thread [--reply TXT] [--no-resolve]` | Reply to and resolve (or, with `--no-resolve`, just reply to) a thread. **Mutates.** |

`gh api` needs `GH_HOST` for GitHub Enterprise hosts. Every script sets it from
`--host`, so always pass `--host` from the `pr-context.sh` output.

## Workflow

Announce that you're starting the Copilot review loop on PR #N, then:

### Step 0 — Resolve context

```bash
"${CLAUDE_SKILL_DIR}/scripts/pr-context.sh" <PR-or-blank>   # run from the repo checkout
```

Capture `host, owner, repo, number, headSha, prNodeId, copilotBotId,
latestCopilotReview, latestCopilotReviewedHead`. If `copilotBotId` is null,
Copilot has never reviewed this PR. Report that and stop: there is no bot id to re-request against. The user should request the first Copilot review from the PR's Reviewers menu, or enable automatic Copilot review for the repo. Initialize `round = 1`.

### Step 1 — Get a review to work from

Decide whether a review is already waiting:

- **A Copilot review already exists for the current head** (`latestCopilotReviewedHead == true`) → use it; go straight to Step 2. (This is the "existing review already" case — don't wait.)
- **No review for the current head** → request one and wait:
  ```bash
  SINCE=$("${CLAUDE_SKILL_DIR}/scripts/request-review.sh" --host <host> --pr-node <prNodeId> --bot-id <copilotBotId>)
  ```
  Then launch the poller **in the background** (it sleeps for minutes; Claude Code re-invokes you when a background command exits):
  ```bash
  "${CLAUDE_SKILL_DIR}/scripts/poll-for-review.sh" --host <host> --owner <owner> --repo <repo> \
    --pr <number> --since "$SINCE" --head <headSha> --initial <wait> --interval 60
  ```
  Use `run_in_background: true`. When it exits 0, a new review is ready → Step 2. On exit 3 (timeout), report that Copilot didn't respond and stop.

> While the poller runs you may end your turn; you'll be re-invoked on exit.
> Keep the round number and head SHA in mind across the wait (optionally jot
> them to a scratch note) so you resume in the right round.

### Step 2 — Assess (subagent #1)

Spawn the **assessment agent** per `references/agent-prompts.md §1`, passing the
round number, `MAX_ROUNDS`, the review id, and the full path of `list-threads.sh` — the agent needs to know
whether this is the last round to apply the nitpick policy. It returns structured
findings with verdicts.

- If `clean == true` (no real, in-policy findings) → the loop is **done**. Go to Step 6 (success).
- Otherwise keep the findings; split into `to_fix` (`action=="fix"`), `to_skip` (`"skip"`), `to_reject` (`"reject"`).

### Step 3 — Fix (subagent #2)

If `to_fix` is non-empty, spawn the **fix agent** per `§2` with only the
`to_fix` items. It edits code and returns `applied` / `not_applied`. It does not
commit or push.

If `to_fix` is empty (everything was skip/reject this round), skip to Step 5 —
there's nothing to push, so re-requesting would just reproduce the same review.
In that case the loop has effectively converged: report and stop (Step 6),
noting the skipped/rejected items.

### Step 4 — Commit & push

Commit the fixer's changes to the PR branch with a conventional message and push. Stage only the files the fixer reported under `applied[].path`. Never use `git add -A`: the tree may hold unrelated work.

```bash
git add -- <paths from applied[].path>
git commit -m "fix: address Copilot review feedback (round <K>)"
git push
```

Match the repo's commit style. If `git push` fails because the branch moved,
pull/rebase and retry, or report the conflict and stop.

Follow the repo's commit and attribution conventions.

### Step 5 — Tidy threads, then re-request

For each handled finding (use `list-threads.sh` to get thread ids if the
assessment didn't carry them):

- `applied` items → `resolve-thread.sh --host <host> --thread <id> --reply "Addressed in <short-sha>: <what changed>"`
- `to_skip` nitpicks → `resolve-thread.sh ... --no-resolve --reply "Acknowledged — minor nitpick; skipping on this final review round."` (skips only happen on the last round)
- `to_reject` / `not_applied` → `resolve-thread.sh ... --no-resolve --reply "<why this doesn't apply>"`

Then re-request and wait for the next round:

```bash
SINCE=$("${CLAUDE_SKILL_DIR}/scripts/request-review.sh" --host <host> --pr-node <prNodeId> --bot-id <copilotBotId>)
```

Update `headSha` to the just-pushed commit (`git rev-parse HEAD`), increment
`round`, and if `round <= MAX_ROUNDS` launch `poll-for-review.sh` in the background again
(Step 1's wait path) → back to Step 2 when it fires. If `round > MAX_ROUNDS`, stop and
report (Step 6).

### Step 6 — Report

End with a concise per-round summary the user can scan:

```
Copilot review loop — PR #<N> (<url>)
Rounds: <K> | Final status: CLEAN | CAP REACHED | TIMED OUT

Round 1: <f> fixed, <s> skipped, <r> rejected  → pushed <sha>
Round 2: ...
Open items left: <list skipped/rejected with reasons, or "none">
```

State plainly whether Copilot ended with no actionable feedback (clean) or the
loop stopped on the round cap / a timeout.

## Stop conditions (any one ends the loop)

1. Assessment returns `clean == true` (no real, in-policy findings). ✅ success
2. A round produces nothing to fix (all skip/reject) → converged. ✅ report
3. `round > MAX_ROUNDS` (safety cap). ⚠️ report as cap-reached.
4. Poller times out (Copilot didn't respond within `--max`). ⚠️ report.
5. A push conflict or API error that can't be safely auto-resolved. ⚠️ report.

## Core rules

- **Never** silently apply a Copilot suggestion the assessor judged a false
  positive — false positives are rejected with a reply, not fixed.
- The fixer makes the *minimal correct* change; it fixes the real problem, not
  just whatever phrasing Copilot used.
- Keep judgment (assessor) and editing (fixer) in separate subagents — don't
  collapse them.
- Everything that mutates GitHub (`request-review.sh`, `resolve-thread.sh`) or
  the branch (commit/push) happens in the orchestrator, not the subagents.
- Don't loop forever: respect the cap and the converged/timeout exits.
