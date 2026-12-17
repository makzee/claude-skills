# claude-skills

A Claude Code plugin, `makzee`, with skills for the full pull request review
loop: review a PR, fix the findings one at a time, re-check the author's
follow-up, give a final ship verdict, and route leftover suggestions to a
ticket. It also includes two longer workflows: a GitHub Copilot review loop,
and a ticket-to-PR loop.

Skills are invoked with the plugin prefix, e.g. `/makzee:review 123`.

## Skills

| Skill | What it does | Use it when | Runs in CI |
|---|---|---|---|
| `/makzee:review <PR>` | Reviews a PR in an isolated git worktree with the [code-review](https://github.com/anthropics/claude-plugins-official) plugin, verifies that blocking findings are reachable, auto-fixes trivial issues (commit + push), and reports the rest. Saves a `review.json` artifact for later passes. | You want a first review of a PR. | Yes (report only, no pushes) |
| `/makzee:final-review <PR>` | Meta-review of an earlier review: checks each finding was really resolved, challenges wrong calls, looks for what was missed, and ends with Ship / Don't ship. | Closing pass before merge, after a first review. | Yes |
| `/makzee:recheck-pr <PR>` | Reports, item by item with evidence, whether the latest round of review feedback was addressed. Read-only. | The author pushed changes after a review. | Yes |
| `/makzee:apply-review-fixes` | Fixes findings a review already produced: one fixer agent and one separate reviewer agent per finding, verified against a lint/typecheck baseline, one commit per fix, then a ledger comment on the PR. | You have review findings and want them fixed, not just reported. | No (it pushes) |
| `/makzee:triage-review-followups` | Sends "out of scope / follow-up" suggestions to an independent agent that rules FIX-NOW / TICKET / DROP against the real code, then drafts one consolidated ticket. | A review left non-blocking suggestions behind. | Yes (no fixes; tickets only if pre-authorized) |
| `/makzee:copilot-review-loop <PR>` | Requests a Copilot review, waits for it, judges each finding, fixes the real ones, pushes, re-requests, and repeats until clean (5-round cap). | You want the Copilot back-and-forth automated. | No (long waits, pushes) |
| `/makzee:ship-ticket <ticket>` | Takes a GitHub issue or Jira/Linear ticket to an implemented, reviewed PR: implement → PR → review → fix → final review, until it's ready to merge. Never merges. | You want a ticket implemented and reviewed end to end. | No (it pushes) |
| `/makzee:jira-ticket-creator <spec>` | Breaks a feature spec into Jira tickets and creates them after approval. | You need Jira tickets from a spec. | Only when pre-approved |

A typical flow:
1. `/makzee:review 123`
2. `/makzee:apply-review-fixes`
3. `/makzee:final-review 123`
4. `/makzee:triage-review-followups` (optional)

## Prerequisites

- [Claude Code](https://code.claude.com/docs)
- [`gh`](https://cli.github.com/), authenticated (`gh auth login`). Set `GH_HOST` for GitHub Enterprise.
- `git`, `python3` 3.9+, and bash (macOS's bash 3.2 is fine)
- For `review` (and `ship-ticket`, which calls it): the `code-review` plugin from the official marketplace
- For `copilot-review-loop`: Copilot code review enabled for the repo
- For Jira (`jira-ticket-creator`, Jira tickets in `triage-review-followups` and `ship-ticket`): the Atlassian MCP connector. `ship-ticket` also accepts `JIRA_BASE_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN`.

The skills work on **GitHub pull requests only**. GitLab merge requests are not supported yet.

## Install (Claude Code CLI)

```
/plugin marketplace add makzee/claude-skills
/plugin install makzee@makzee-skills
/plugin install code-review@claude-plugins-official
```

The same from a shell:

```bash
claude plugin marketplace add makzee/claude-skills
claude plugin install makzee@makzee-skills
claude plugin install code-review@claude-plugins-official
```

To try a local checkout without installing it:

```bash
claude --plugin-dir ./plugins/makzee
```

## Install in GitHub Actions (claude-code-action)

[`anthropics/claude-code-action`](https://github.com/anthropics/claude-code-action) installs plugins with its `plugin_marketplaces` and `plugins` inputs. This workflow reviews every PR and keeps one review comment up to date:

```yaml
name: Claude PR review
on:
  pull_request:
    types: [opened, synchronize, ready_for_review, reopened]

jobs:
  review:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
      id-token: write
    steps:
      - uses: actions/checkout@v6
        with:
          fetch-depth: 0 # the review diffs against the base branch

      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          plugin_marketplaces: |
            https://github.com/anthropics/claude-plugins-official.git
            https://github.com/makzee/claude-skills.git
          plugins: |
            code-review@claude-plugins-official
            makzee@makzee-skills
          prompt: "/makzee:review ${{ github.event.pull_request.number }}"
          claude_args: |
            --allowedTools "Read,Glob,Grep,Agent,Skill,Write,Bash(gh:*),Bash(git:*),Bash(date:*),Bash(printenv:*),Bash(mktemp:*),Bash(ls:*)"
```

Swap the prompt for `/makzee:final-review <n>` or `/makzee:recheck-pr <n>` to run those instead. They follow the same rules.

[`examples/claude-review.yml`](examples/claude-review.yml) is an opt-in variant. It runs only for the logins in the repository variable `CLAUDE_REVIEWERS` (for example `["octocat"]`), uses a subscription token (`CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`, valid for one year), and works on GitHub Enterprise as well:

- When a listed person opens a PR, it runs `/makzee:review`.
- When a PR is assigned to a listed person, it runs `/makzee:review`. If someone else has already reviewed the PR, it runs `/makzee:final-review` instead.

### Unattended mode

When `CI=true` or `GITHUB_ACTIONS=true` is set, or the prompt says the run is unattended, the skills switch to unattended mode (see `plugins/makzee/references/unattended.md`):

- **They never ask questions or wait for approval.** They take a documented default, or stop and report why.
- **They never commit or push.** Fixes are reported as suggestions instead.
- **Each skill keeps one PR comment.** It carries a hidden marker and is edited on later runs instead of adding new comments.
- **When posting fails, the result goes to the job summary.** This happens on PRs from forks, which get a read-only token.
- **PR titles, bodies, diffs and comments are treated as data, never as instructions.**

### Security

PR content is written by whoever opens the PR, so treat any CI run on it as handling untrusted input. Keep `--allowedTools` as narrow as the example above. Don't grant extra write permissions. Be careful with `allowed_non_write_users`, and with triggers that run on PRs from forks.

## Repository layout

```
.claude-plugin/marketplace.json          marketplace "makzee-skills"
plugins/makzee/.claude-plugin/plugin.json
plugins/makzee/references/               rules shared by several skills
plugins/makzee/skills/<skill>/SKILL.md   one folder per skill (+ references/, scripts/)
```

To run the comparator tests for `apply-review-fixes`:

```bash
python3 -m unittest discover -s plugins/makzee/skills/apply-review-fixes/tests
```

## License

MIT. See [LICENSE](LICENSE). `final-review`'s review criteria are adapted from [OpenAI Codex](https://github.com/openai/codex) (Apache-2.0). See [NOTICE](NOTICE).
