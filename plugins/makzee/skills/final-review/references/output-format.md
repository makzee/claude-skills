# Output Format

Print the review as markdown. In unattended mode, the same markdown is the PR comment.

## Structure

### Header

# Final Review

> **Reviewing:** <what was reviewed>
> **Files changed:** <count>
> **Prior pass:** <which review this audits and where it came from, e.g. "/makzee:review round 1 (this session)" or "/makzee:review at a1b2c3d (review.json)"> — omit if none

### Disposition of prior findings

A compact table auditing the first pass — one row per prior finding:

| Prior finding | Status | Note |
|---------------|--------|------|
| <title> | Resolved / Resolved-but-flawed / Not addressed / Wrong call / Severity mis-rated | <one line> |

Omit this section entirely when there was no prior review (standalone fallback).

### New findings (gaps)

### [P<n>] <imperative title, ≤80 chars>

**File:** `<path>:<start>-<end>` | **Confidence:** <0.0–1.0>

<one-paragraph description>

When a concrete fix applies, append a suggestion block (≤3 lines, preserve exact whitespace):

```suggestion
<replacement lines>
```

Separate findings with `---`.

### Verdict

## Verdict

**Ship:** ✅ Ship | ❌ Don't ship | **Confidence:** <0.0–1.0>

<1–3 sentence justification — account for any unresolved prior findings and new gaps>

## Rules

- Order findings P0 → P3. Same priority: higher confidence first.
- Disposition table: omit when there was no prior review.
- New findings = gaps the first pass missed or mis-handled only. Never restate a correctly-resolved prior finding.
- Zero new findings → omit the New findings section; still emit the Disposition table (if any) and the Verdict.
- Omit suggestion block when no concrete fix applies.
- Separate findings with `---`.
- File paths: relative to repo root.
- Line ranges: must overlap the diff, ≤10 lines.
- Confidence: 0.0–1.0 reflecting certainty the issue is real.
