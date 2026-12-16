# Output Format

Print a markdown report. No file is written. Nothing is posted, except the one comment in unattended mode.

## Header

```
# Re-check: <PR title> (#<number>)
Round reviewed: <date> by <reviewer(s)> · baseline <short-sha> → head <short-sha>
Scoping: <one line on how "most recent round" was determined>
New commits since review: <N>
```

## Summary line

A single tally:

```
✅ Addressed: 3   🟡 Partially: 1   ❌ Not addressed: 2   ❔ Unclear: 1
```

## Per-item findings

One block per actionable feedback item, ordered worst-first
(Not addressed → Partially → Unclear → Addressed):

```
### ❌ Not addressed — src/orders/export.ts:42
> <original reviewer comment, quoted> — @reviewer

No change at this location since the review. Hint: thread unresolved.
```

```
### ✅ Addressed — src/orders/list.ts:88
> <original reviewer comment, quoted> — @reviewer

Fixed in a1b2c3d — the null guard was added:
`if (!order) return;`
```

Verdict icons: ✅ Addressed · 🟡 Partially · ❌ Not addressed · ❔ Unclear.

Each block must include: the reviewer, the quoted original comment, and the
evidence (commit short-SHA + `file:line` + a ≤3-line snippet where helpful).

## Skipped

If any comments were skipped as non-actionable, list them in one line:

```
Skipped (non-actionable): 2 — "LGTM", "thanks for the quick turnaround"
```
