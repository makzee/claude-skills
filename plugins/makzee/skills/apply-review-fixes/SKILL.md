---
name: apply-review-fixes
description: Use when a code review has already produced findings and the user wants them fixed rather than just reported — "fix the review findings", "fix what the review found and commit", "apply the review fixes", "fix these one by one and push", or hands off review output for automated fixing. Runs after /makzee:review, /makzee:final-review, /code-review, or any review whose findings sit in the session context. Fixes each finding with a separate fixer and reviewer agent, verifies against a lint/typecheck baseline, commits one fix per finding, pushes, and posts a ledger comment. Do NOT use to produce a review (that's a review skill), to check whether feedback was already addressed (that's /makzee:recheck-pr), or for feature development.
---

# Apply Review Fixes

Take findings a review already produced and drive each one to a committed fix:
triage the low-confidence ones, fix / review / verify / commit each surviving
issue **one at a time**, push, then post a ledger comment recording what was
reported and what happened to it.

**This skill only fixes findings that already exist.** It does not review code
and it does not develop features. If no findings are in context, it stops.

Generic across languages and ecosystems — nothing here is project-specific.

Requires `git`, `gh` (for the ledger comment) and `python3` 3.9+ (for the comparator script).

**Unattended mode** (CI, `CI=true` / `GITHUB_ACTIONS=true`, or the session says so): this skill commits and pushes by design, and the plugin's unattended rules forbid pushing (`${CLAUDE_PLUGIN_ROOT}/references/unattended.md`). Do not run. Say that fixes need an interactive session, and leave the findings as they are.

## Defaults

- **Confidence split at 80** (0–100 scale). `>= 80` → fix directly, no re-litigation. `< 80` → validity triage first; only survivors get fixed.
- **Triage runs in parallel** (read-only, cannot conflict), overlapped with the baseline check. **Everything touching the working tree runs serially, one issue at a time.**
- **Judgment and editing never share an agent.** Fixer edits; a separate reviewer judges.
- **Retry cap 2.** Third failure → revert that issue, mark `unresolved`, continue. The run never stalls on one issue.
- **Verification:** auto-detected static check, gated on a **baseline diff** — only *newly introduced* failures block a commit.
- **Dirty tree:** stash before, pop before pushing.
- **Refuse to run on the repo's default branch.**
- **Push, then post the ledger comment.**

## Arguments

- Nothing → use the findings in context, resolve the PR from the current branch.
- A PR number / URL → target that PR for the ledger comment.
- `--check '<cmd>'` → override the auto-detected verification command.

## Confidence normalization

Reviews report confidence differently. Normalize every finding to 0–100:

| Source format | Rule |
|---|---|
| `Confidence: 0.0–1.0` (/makzee:final-review and similar) | multiply by 100 |
| Bare `0`–`100` score (code-review plugin) | use as-is |
| `verdict: CONFIRMED` (built-in ReportFindings) | treat as 100 |
| `verdict: PLAUSIBLE` | treat as 50 |
| **No confidence at all** | **treat as sub-80 → triage it** |

Never invent a confidence number for a finding that lacks one. Absent evidence
is not high confidence; it routes to triage, which is what triage is for.

> Note: the `/code-review` plugin command already discards everything under 80
> before it reports. After that command, expect zero sub-80 findings — that is
> correct, not a bug. Reviews that report all findings, with their confidence
> (e.g. `/makzee:final-review`), are where the triage path earns its keep.

## Workflow

Announce that you're applying N review findings, then:

### Step 0 — Ingest and guard

1. **Collect findings** from the review in context: title, `file:line`, confidence, body. If there are none, say so and stop. Do **not** run a review to manufacture them.
   Give each a stable `#` (ledger row number) and keep one compact record per finding for the whole run: `#, title, file:line, conf, body, disposition, commit, reason`. Agents receive only the fields their prompt names.
2. **Set aside findings a prior triage already routed to a ticket** — a `TICKET` verdict from `/makzee:triage-review-followups` (it hands these over already marked `ticketed`), or any finding the user has said belongs in a follow-up. Record each as `ticketed` with the ticket reference (or "draft pending"); never queue it. Ticketed is not "not worth fixing" — it is worth fixing, elsewhere. Don't re-triage it here, and don't resolve it in step 3: the ticket owns it now, and a stale path must not turn it into `invalid`.
3. **Resolve each remaining finding to real code.** Confirm the file exists and the cited lines plausibly match the description. A finding whose file or symbol doesn't exist is `invalid` — record it, never fix it. (Reviews do hallucinate findings against files that don't exist; a high confidence number on a nonexistent file is a number attached to nothing.)
   Do this for all findings in **one** Bash call: `test -f` each file and print a window around each cited range (e.g. `sed -n '<start-10>,<end+10>p'`) rather than reading whole files into your context; widen or read more when the window is too narrow to judge. If the cited lines don't match the description, `grep -n` the file for the symbol the finding names before judging — lines drift, and a symbol that exists elsewhere in the file still exists. Only a missing file or missing symbol makes a finding `invalid`.
4. **Branch guard:** `git rev-parse --abbrev-ref HEAD` (batch it with the default-branch lookup and `git status --porcelain` in one call). If it equals the repo's default branch, stop and tell the user. Review fixes do not go straight to the default branch.
5. **Stash if dirty:** if `git status --porcelain` shows tracked modifications:
   ```bash
   git stash push -m "apply-review-fixes: pre-fix stash"
   ```
   Do **not** pass `-u`. Untracked files can't be swept into an explicit-path commit, and stashing them risks burying local-only files. Remember that you stashed.

### Step 1 — Detect the verification command

Resolve in priority order, stopping at the first hit:

1. `--check` argument.
2. An explicit check/lint/typecheck command in `CLAUDE.md` / `AGENTS.md` (look under a Commands section).
3. Ecosystem default from the manifest present:

| Manifest | Command |
|---|---|
| `pubspec.yaml` | `flutter analyze` |
| `package.json` | `npm run lint`, else `npx tsc --noEmit --pretty false` |
| `Cargo.toml` | `cargo check` |
| `go.mod` | `go build ./...` |
| `pyproject.toml` | `ruff check .`, else `mypy .` |

Read the conventions files and list the manifests in one call. Remember which
conventions files exist (`CLAUDE.md`, `AGENTS.md`, …) — the agent prompts are
handed these paths so they don't each search for them.

Run it once **before any fix lands** and keep the output as the **baseline**.
Write check output to a scratch directory outside the working tree
(`mktemp -d`; note the literal path — shell variables don't persist between
calls), not into your context. Step 3 compares against the file.

**Overlap with Step 2.** A check normally doesn't touch source, so start the
baseline in the background and spawn the triage agents in the same turn. To
prove it didn't change what triage read, fingerprint the tree immediately
before and after the check, in the same background command:

```bash
d=<scratch dir>
fp() { { git status --porcelain; git diff HEAD; git ls-files -o --exclude-standard -z | xargs -0 cat; } | git hash-object --stdin; }
fp > "$d/fp.before"; <cmd> > "$d/baseline.txt" 2>&1; echo "exit=$?" >> "$d/baseline.txt"; fp > "$d/fp.after"
```

If `fp.before` and `fp.after` differ, the check mutated the tree (e.g. a lint
script with `--fix`): **stop** and tell the user, leaving the check's edits in
place for them to inspect. The baseline now describes the mutated tree, not
`HEAD`, which the Step 3 comparator requires — and every later run would mutate
it again — so no fix can be verified. Drop the triage verdicts and ask for a
non-mutating check command (e.g. the same linter without `--fix`). If you
stashed in Step 0, don't pop it yourself (it may conflict with the check's
edits). Say the user's changes are still stashed, name the entry
(`git stash list | grep 'apply-review-fixes: pre-fix stash'`), and tell them
to keep or discard the check's edits first and then `git stash pop`. The next
run's Step 0 re-stashes them. Step 3 never starts until the baseline has
finished.

If nothing resolves, say so once — *"No verification command detected; the fix
reviewer is the only gate for this run"* — and skip the check in Step 3. Do not
invent a command or run a full build.

### Step 2 — Triage sub-80 (parallel)

Spawn one triage agent per sub-80 finding, **all concurrently** and alongside the Step 1 baseline (`references/agent-prompts.md §1`). Each returns `valid`, `worth_fixing`, and reasoning.

A finding enters the fix queue only if `valid && worth_fixing`. The other outcomes are recorded, not discarded:

- `valid: false` → `invalid`
- `valid: true, worth_fixing: false` → `not-worth-fixing`

Queue = all `>= 80` findings not set aside as `ticketed` (which resolved to real code in Step 0) + sub-80 survivors. From here they are treated identically.

Empty queue is a valid outcome: skip to Step 5, post the ledger, no push.

### Step 3 — Per-issue cycle (serial, one issue at a time)

For each queued issue, in confidence order (highest first):

```
fixer agent (§2) edits
  → reviewer agent (§3) judges the diff against the original finding
  → reject? feed the objection to a FRESH fixer (the check can't change that outcome, so skip it)
  → approve? re-run check command, diff against baseline
  → pass? commit. fail? feed the new failures to a FRESH fixer.
```

- **Attempt cap 2 retries** (3 attempts total). Each retry gets a *new* fixer agent carrying the specific objection — never the same agent arguing with itself.
- **Only new failures block.** Compare check output to the baseline; pre-existing lints and unrelated breakage never block a commit. On the last passing fix, the baseline becomes the current output — so a later issue isn't blamed for an earlier one's noise.
- **Compare via files, not context.** Write the run to `$d/current.txt` the same way as the baseline (output, then `exit=$?`), then run this skill's comparator from the directory the check ran in:
  ```bash
  python3 "${CLAUDE_SKILL_DIR}/scripts/new_failures.py" "$d/baseline.txt" "$d/current.txt"
  ```
  Exit `0` → pass: `cp "$d/current.txt" "$d/baseline.txt"`. Exit `1` → each printed line is a new failure, and those lines are the objection for the fresh fixer. Exit `2` → a capture is malformed (missing `exit=` line); re-run the check, don't guess. Don't second-guess its verdict by reading the raw output.
  It treats the baseline as the output for `HEAD`. That holds because Step 0 leaves the tree clean, Step 1 stops if the check itself changes it, and every passing fix is committed before the next check. A current diagnostic counts as pre-existing only if the same file and message sat on the same source line before the fix, followed through shifts, re-indents, edits and moves. Lines naming no file (`Found 3 errors.`) are status, not failures. How it matches, which output formats it reads, and its known blind spots are documented at the top of `scripts/new_failures.py`. For a check that reports locations some other way, extend the script's patterns and its tests (`tests/` next to this skill) rather than comparing by hand.
- **Third failure:** revert just this issue's files (`git checkout -- <paths>`), mark `unresolved`, move to the next issue. Do not stall, do not ask.

**Commit each fix on its own, with explicit paths:**

```bash
git add <the specific files this fix touched> \
  && git commit -m "fix: <short description of the finding>" \
  && git rev-parse --short HEAD   # the ledger's Commit column
```

**Never `git add -A` / `git add .`** — the tree may hold unrelated work, and a blanket add silently ships it inside a review-fix commit. Name the paths.

Match the repo's existing commit style and attribution conventions.

### Step 4 — Pop the stash, then push

If you stashed in Step 0:

```bash
git stash pop
```

On conflict: **stop.** Leave the stash intact (a popped-and-dropped stash is
unrecoverable), report the conflicting paths, and let the user resolve. The
fixes are already committed, so nothing is lost by stopping here.

Then push the fix commits:

```bash
git push
```

If push fails because the branch moved, pull/rebase and retry once; otherwise
report and stop before commenting.

### Step 5 — Post the ledger

One comment on the PR for the current branch, listing **every finding the review
reported** — including the ones never fixed. That is the history: what was
reported, what was done, and why anything wasn't.

```bash
gh pr comment <N> --body-file <file>
```

If no PR exists for the branch, print the ledger and say it wasn't
posted. Do not open a PR to have somewhere to put it.

**Every reported finding gets exactly one row. No finding is omitted.**

```markdown
### Review fixes applied

| # | Finding | Conf | Disposition | Commit |
|---|---------|------|-------------|--------|
| 1 | <title> | 95 | fixed | `abc1234` |
| 2 | <title> | 88 | fixed | `def5678` |
| 3 | <title> | 72 | not-worth-fixing | — |
| 4 | <title> | 55 | invalid | — |
| 5 | <title> | 84 | unresolved | — |
| 6 | <title> | 80 | ticketed | — |

**Not fixed:**
- #3 <title> — <why triage judged it not worth fixing>
- #4 <title> — <why triage judged it invalid>
- #5 <title> — attempted 3x, reviewer kept rejecting: <last objection>
- #6 <title> — routed to <PROJ-123 / follow-up ticket draft> by triage
```

Dispositions are exactly: `fixed`, `invalid`, `not-worth-fixing`, `unresolved`, `ticketed`.

Close with a one-line summary: `N reported → X fixed, Y skipped, Z unresolved, T ticketed → pushed <sha>`, where skipped is `invalid` + `not-worth-fixing`.

## Red Flags — STOP

If you catch yourself thinking any of these, you are collapsing the cycle:

- "Reviewing this one-line fix is a waste of an agent"
- "These two findings are in the same file, I'll do them in one commit"
- "This fix is trivial, I'll skip the reviewer"
- "I'll batch the fixes and review them together at the end"
- "This finding isn't worth doing in this PR, I'll just leave it out"
- "`git add -A` is fine, the tree looks clean"
- "The review said 0.95, so I don't need to check the file exists"

**All of these mean: stop and follow the cycle as written.**

## Rationalizations

| Excuse | Reality |
|---|---|
| "One review agent for all the fixes is more efficient" | The reviewer's job is to catch *this* fix being wrong. Batched review reads a combined diff and misses per-fix errors. One fixer, one reviewer, one commit, per issue. |
| "A one-line rename / missing-import fix doesn't need review" | Triviality is judged *after* the fix exists, by the reviewer — not before it, by you. Cheap fixes get cheap reviews, not no reviews. |
| "Same file, so one commit is cleaner" | The commit is the unit of history for one finding. Two findings in one commit can't be reverted independently or traced back to their ledger row. |
| "This finding isn't worth fixing, I'll skip it" | That judgment belongs to triage (Step 2) and must land in the ledger as `not-worth-fixing`. A finding dropped at fix time is invisible to the user. |
| ">= 80 means the reviewer verified it, so it's real" | It means it's real *if the code it describes exists*. Step 0's resolve check is not re-litigation — it's confirming the finding has a referent. |
| "Sub-80 is low confidence, I'll just fix them all anyway" | Fixing an invalid finding writes code to solve a nonexistent problem. Triage is cheaper than a wrong fix. |
| "The check command has pre-existing failures, so I'll skip verification" | That's what the baseline diff is for. Pre-existing noise never blocks; new failures always do. |
| "I'll push first and comment later if it works" | Push then comment is the order. But both happen — a push with no ledger loses the history that justified the run. |
| "It's going in a ticket anyway, it doesn't need a row" | `ticketed` is a disposition. The ledger is where a reader learns *where* it went; a missing row reads as forgotten. |

## Core rules

- **Serial for anything touching the tree.** Parallel only for read-only triage (and the baseline check it overlaps with, behind the fingerprint guard — a check that changes the tree stops the run).
- **Judgment and editing never share an agent.** Fixer edits, reviewer judges, no collapsing.
- **One finding → one fix → one review → one commit.** No batching, ever.
- All git and `gh` mutation happens in the orchestrator, never in a subagent.
- The fixer makes the *minimal correct* change — it fixes the real problem, not just the phrasing the review used.
- Never fix a finding triage judged invalid.
- Every reported finding appears in the ledger, whatever its outcome.
- Don't loop forever: 2 retries, then park the issue and move on.
