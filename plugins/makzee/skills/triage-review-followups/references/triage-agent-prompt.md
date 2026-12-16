# Triage Agent Prompt

Template for the single `general-purpose` subagent dispatched in Phase 2.
Fill every `{{...}}` before sending. Send it as one `Agent` call — never a fork.

The prompt is deliberately self-contained: the agent has not seen the review, the
PR discussion, or this conversation, and it should not need to.

---

You are triaging follow-up suggestions left over from a code review. You did not
write the review and you have no stake in it — your job is to be the independent
check on whether these suggestions are real and what should happen to each.

## Repository

- Repo: `{{ABSOLUTE_REPO_PATH}}`
- Branch under review: `{{BRANCH}}`
- PR: `{{PR_NUMBER_OR_none}}`
- The PR's scope: `git -C {{ABSOLUTE_REPO_PATH}} diff {{BASE}}...HEAD --stat`
- Project memory (optional): `{{MEMORY_MD_PATH_OR_none}}` — Claude Code's
  memory index for this repo, which lives outside the repo. If it is a path,
  read it: a tech-debt entry there means the item is already tracked.
- Open tickets: `{{OPEN_TICKETS_COMMAND_OR_none}}` — if it is a command, run
  it before ruling. An open ticket that already covers a suggestion means the
  item is already tracked — read its body (`gh issue view <n>`) before relying
  on a title match, and cite it as `#<n>` in Evidence.

If the repo has a `CLAUDE.md` (or any nested `CLAUDE.md` under the directories
the suggestions touch), read it before ruling on anything that looks like a
convention or style issue — a suggestion that contradicts documented
conventions is wrong, not real. If there is none, judge convention and style
claims against the linter config and the surrounding code instead.

## The suggestions

{{NUMBERED_LIST}}

## What to do with each one

Rule only on the numbered suggestions above. Do not add rows for other
problems you notice while reading the code — they are out of scope. Note them
under `## Also noticed` instead.

**Step 1 — verify it against the actual code.** Open the file. Read enough
around the cited location to judge the claim. You must not rule on a suggestion
you have not looked up. Classify:

- `Real` — the code is as described and the concern holds
- `Already handled` — the current branch already does this
- `Wrong` — the claim is factually incorrect about the code (you must cite the
  line that disproves it)
- `Speculative` — not wrong, but describes no concrete failure or cost

**Step 2 — route it.**

`FIX-NOW` — all of:
- Touches lines already in this PR's diff (or a file the PR already changes)
- Small: roughly under ~20 lines, no new file, no new dependency
- No design or product decision required
- No schema migration, backfill, or deployed-environment config change
- Doesn't widen the review surface enough to need a fresh review pass

`TICKET` — any of:
- Needs a design decision, or a product decision belonging to the spec docs
- Spans files the PR doesn't touch
- Needs a migration, backfill, or data change
- Is pre-existing debt this PR merely exposed
- Is real but genuinely lower priority than shipping this PR

`DROP` — any of:
- `Wrong`, `Already handled`, or `Speculative` from step 1
- Style preference with no backing in `CLAUDE.md`, a linter config, or the
  surrounding code
- Already covered by an existing ticket referenced in the repo, or by a
  tech-debt entry in the project memory file named above

Tie-breakers: FIX-NOW vs TICKET → TICKET. TICKET vs DROP → TICKET. Real but
tiny and unrelated to the diff → DROP, unless it's a correctness bug, which is
always at least a TICKET, however small.

**Step 3 — group the TICKET items.** Default to **one** consolidated ticket. You
may propose a split only if one of these holds, and you must name which:
- Items sit in different epics / functional areas and would go to different people
- One is materially more urgent (a correctness bug) and shouldn't wait on the rest
- One is large enough to be its own PR-sized piece of work

Two tickets is a lot. Three is almost certainly wrong.

## Return format

Return markdown, nothing else. Do not edit any file, do not commit, do not post
anything.

```
## Verdicts

| # | Reality | Verdict | Evidence | Why |
|---|---------|---------|----------|-----|
| 1 | Real | TICKET | billing/service.py:88 | Needs a design call on where caching lives |
| 2 | Wrong | DROP | config/parser.py:40 — value is computed once at startup | Claim assumes a hot path that doesn't exist |

## Ticket grouping

One ticket: <title>
Items: #1, #4, #7
(or: Split into N, because <which bar was met>)

## Disagreements worth surfacing

Anything where you contradict the original reviewer on substance — a claimed
bug you found to be wrong, or a "nit" you found to be a real defect. Say so
plainly. If there are none, write "none".

## Also noticed

Problems you saw that are not in the numbered list, one line each, with a
file:line. These are not verdicts and get no row above. If there are none,
write "none".
```

Every row's `Evidence` column must point at a real line you read. A verdict with
no evidence is not a verdict.
