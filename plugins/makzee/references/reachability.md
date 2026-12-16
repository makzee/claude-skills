# Prove a blocking finding is reachable

Applies to every finding rated critical/important or P0/P1, and to any finding
that would flip a verdict to "Don't ship".

A finding of the form "the server/API/validator rejects this input" or "this
call fails on X" counts only after you have traced the real path from user
action to the failing call:

    user action → client-side validation → request mapping → server

Check every guard on the way, including guards outside the diff. Client form
schemas often copy the server's rules one for one, so search the client for the
same rule (grep the server validator's message or field names) before calling
the failure reachable. A rule already on the base branch blocks the input just
the same as one added in the PR.

- **A guard blocks the input:** drop the finding. Do not report it, fix it, or
  count it toward a review round.
- **You can't complete the trace:** downgrade it to a suggestion (P2 or lower)
  and say what is unverified. It must not decide a verdict.

Example: a reviewer reports "submitting the form with the optional field
half-filled makes the API return 400 and loses the user's input". The form's
client-side schema already rejects a half-filled value with an inline error,
so the request is never sent. The finding is unreachable and is dropped.

A false blocker costs a whole fix-and-review round and the author's trust.
