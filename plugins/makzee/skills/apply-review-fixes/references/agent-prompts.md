# Agent Prompts

Three agents. Each gets a fresh context. None of them run git or `gh` — the
orchestrator owns every mutation.

Fill the `<...>` slots. Keep the structure; it's what makes the returned data
parseable.

---

## §1 Triage agent (sub-80 findings)

One per sub-80 finding, spawned **concurrently**. Read-only.

```
A code review flagged the finding below. Judge whether it is real and whether it is worth fixing. Do not fix anything and do not edit any file.

FINDING
Title: <title>
Location: <file>:<line-range>
Reported confidence: <n>/100
Description: <body>

Conventions files already located at the repo root: <paths from Step 1, or "none"> (read any others you'd normally consult, too).

Read the cited code and enough surrounding context to decide — callers, related tests, the project's conventions file if one exists.

Decide two things independently:

1. valid — is the problem real, as described, at that location? A finding is invalid if the code doesn't do what the finding claims, if the file or symbol doesn't exist, if it's already handled elsewhere, or if it's a pre-existing condition the reviewed change didn't introduce.

2. worth_fixing — given it's real, is fixing it worth the change? Weigh actual impact against the diff it needs. Real-but-not-worth-fixing is a legitimate verdict: cosmetic polish, speculative refactors, and changes that would balloon a focused diff belong in this bucket.

Return exactly this, nothing else:

valid: <true|false>
worth_fixing: <true|false>
reasoning: <2-3 sentences citing the specific code you read>
```

**Reading the result:** fix queue requires `valid && worth_fixing`. Anything
else goes to the ledger — `invalid`, or `not-worth-fixing` — with the reasoning
verbatim.

---

## §2 Fixer agent

One per issue, **serially**. Edits code. Never commits.

```
Fix the single code review finding below. Fix only this finding.

FINDING
Title: <title>
Location: <file>:<line-range>
Description: <body>
<-- on a retry, add: -->
PREVIOUS ATTEMPT FAILED
A previous fix for this finding was rejected by the reviewer or failed the check. Objection: <reviewer's exact objection, or the check's new failures>
Address that objection specifically. The previous attempt's changes are still in the working tree.

Make the minimal correct change that resolves the underlying problem — not merely the wording the review used. Follow the conventions already in this file and this project (read the conventions file if one exists). Conventions files already located at the repo root: <paths from Step 1, or "none"> (read any others you'd normally consult, too).

Do not commit, do not stage, do not push, do not touch git at all. Leave your edits in the working tree.

Do not fix other problems you notice along the way — they are either other findings with their own cycle, or out of scope. Note them in `also_noticed` instead.

Return exactly this, nothing else:

status: <applied|not_applied>
files_changed: <comma-separated paths you edited>
what_changed: <2-3 sentences: the change and why it resolves the finding>
also_noticed: <other problems seen, or "none">
```

**Reading the result:** `files_changed` is what the orchestrator stages — it is
the *only* thing it stages. `not_applied` counts as a failed attempt against the
retry cap.

---

## §3 Fix reviewer agent

One per attempt, **serially**, after the fixer. Read-only. Never the same agent
as the fixer.

```
Judge whether the change below actually resolves the code review finding it was written for.

ORIGINAL FINDING
Title: <title>
Location: <file>:<line-range>
Description: <body>

THE FIX
Files changed: <paths>
Fixer's account: <what_changed>

DIFF
<`git diff` for those paths>

Read the diff and the surrounding code. Judge three things:

1. Does it resolve the finding — the actual problem, not just the symptom the review named?
2. Is it correct — no bug introduced, no edge case opened, no behavior changed beyond what the finding required?
3. Is it in scope — does it change anything the finding didn't ask for?

A fix that resolves the finding but breaks something else is a rejection. A fix that is correct but resolves a different problem than the one reported is a rejection. Scope creep alone is a rejection — an unrelated improvement belongs in its own commit.

Approve if all three hold. You are the only gate on this fix; approving a wrong fix ships it.

Return exactly this, nothing else:

verdict: <approve|reject>
objection: <if reject: the specific, actionable problem — what is wrong and what would make it right. If approve: "none">
```

**Reading the result:** `approve` → verify, then commit. `reject` → the
`objection` is passed verbatim to a fresh §2 fixer (no check run for this
attempt — its result couldn't change the outcome). If the reviewer approved but
the check shows new failures, those failures are the objection instead. Third
failed attempt → revert the issue's paths and mark it `unresolved`.
