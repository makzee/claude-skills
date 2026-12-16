# Subagent prompts & schemas

The loop uses **two separate subagents per round** so that judgment and
editing stay isolated — the assessor never touches code, the fixer never
re-litigates whether a finding is real. The orchestrator passes structured
data between them.

## 1. Assessment agent

Spawn with `subagent_type: general-purpose` (or `Explore` if read-only is
enforceable). Its job: fetch the latest Copilot review, judge each finding,
and return a verdict per item. It must NOT edit code.

Pass it: the repo path, host, owner, repo, PR number, the latest Copilot
review id, the current **round number**, `MAX_ROUNDS`, the nitpick policy for
this round, and the full path of `list-threads.sh` (the skill's `scripts/` dir).

Prompt template:

```
You are assessing a GitHub Copilot review on PR #<N> of <owner>/<repo>
(host <host>). Repo checkout: <repo-path>. This is review round <K> of at
most <MAX> (the loop stops after round <MAX>).

Read-only task — do NOT modify any files.

1. Set GH_HOST=<host>. Fetch the Copilot review and its inline comments:
   - gh api repos/<owner>/<repo>/pulls/<N>/reviews          (find review id <review_id>, read its body)
   - gh api repos/<owner>/<repo>/pulls/<N>/comments --paginate   (inline comments; filter user.login containing "copilot")
   Also run <list-threads.sh path> --host <host> --owner <owner> --repo <repo> --pr <N>
   to get each comment's threadId.

2. For EACH actionable Copilot finding, verify it against the real code at
   its path/line (read the file; don't trust the comment blindly). Classify:
   - verdict: "real" | "false_positive"  (false_positive = Copilot is wrong /
     the concern doesn't apply / already handled)
   - severity: "substantive" (bug, correctness, security, data-loss, broken
     contract, missing error handling) | "nitpick" (style, naming, wording,
     subjective preference, micro-optimization, doc phrasing)
   - action: decide using the round policy below.

3. Round policy (this is round <K> of at most <MAX>):
   - If K < MAX (not the last round): action="fix" for every real finding —
     substantive AND nitpick. Keep polishing real nitpicks while there are
     still review rounds left to validate them.
   - If K == MAX (the last round): action="fix" only for real + substantive
     findings; real nitpicks -> action="skip" (no further Copilot round will
     see them, so don't spend the final pass on cosmetic changes).
   - False positives -> action="reject" in every round.

4. Return ONLY this JSON (no prose):
   {
     "review_id": <id>,
     "round": <K>,
     "clean": <true if there are zero real+actionable findings this round>,
     "findings": [
       {
         "thread_id": "<node id or null>",
         "comment_db_id": <int or null>,
         "path": "<file>",
         "line": <int or null>,
         "summary": "<one line: what Copilot wants>",
         "verdict": "real" | "false_positive",
         "severity": "substantive" | "nitpick",
         "action": "fix" | "skip" | "reject",
         "rationale": "<why this verdict/action, citing the code you read>",
         "fix_hint": "<concrete change to make, for the fixer; empty if not fixing>"
       }
     ]
   }

Skip non-actionable chatter (the PR-overview summary, "LGTM", praise) — do not
emit findings for those.
```

`clean: true` means the loop is done — no real, in-policy findings remain.

## 2. Fix agent

Spawn only if at least one finding has `action == "fix"`. Pass it ONLY the
to-fix findings (filter the assessment output) plus the repo path. It edits
code; it does not push, commit, or call the GitHub API.

Prompt template:

```
You are fixing confirmed GitHub Copilot review findings in the checkout at
<repo-path>. Apply ONLY these changes — do not push, commit, or touch git.

Findings to fix (JSON):
<filtered findings array — items with action=="fix">

For each: open the file at path/line, make the minimal correct change that
satisfies the finding (use fix_hint as a starting point but apply your own
judgment — fix the real problem, not just the symptom). Match surrounding
style and the repo's conventions. If a finding turns out to be wrong or unsafe
to apply once you see the code, do NOT force it — record it as not-applied.

After editing, if the repo has an obvious fast check for the files you touched
(build/lint/test), run it and fix what you broke.

Return ONLY this JSON:
{
  "applied": [ {"path","line","comment_db_id","thread_id","what_changed"} ],
  "not_applied": [ {"path","comment_db_id","thread_id","why"} ]
}
```

The orchestrator commits + pushes the fixer's work, then resolves the threads
the fixer reports under `applied`.
