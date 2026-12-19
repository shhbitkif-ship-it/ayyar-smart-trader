# Claude Code + OpenCode pairing guide

This repository can be worked on locally with Claude Code and OpenCode. ChatGPT's GitHub/Cloudflare connections do not themselves launch either local CLI; install and authenticate those tools on the developer machine first.

## 1. Prepare a clean local checkout

```bash
git clone https://github.com/shhbitkif-ship-it/ayyar-smart-trader.git
cd ayyar-smart-trader
git switch main
git pull --ff-only
git status --short
```

Use a clean working tree. Never paste API keys or tokens into either agent's chat.

## 2. Install and authenticate the coding agents

Install Claude Code using Anthropic's official instructions: https://docs.anthropic.com/en/docs/claude-code/overview

Install OpenCode using its official instructions: https://opencode.ai/docs/

Authenticate each tool using its own supported login flow. Do not place credentials in the repository, shell history, prompts, or source files.

## 3. Safe collaboration pattern

Use separate worktrees so the agents cannot overwrite each other's changes:

```bash
git worktree add ../ayyar-claude -b ai/claude-<task> main
git worktree add ../ayyar-opencode -b ai/opencode-review-<task> main
```

- Claude Code: implement one small, explicitly scoped task in its worktree.
- OpenCode: independently inspect the resulting diff from a separate checkout/worktree and report bugs, missing tests, and safety regressions. Keep the review worktree read-only unless a separate task is assigned.
- Alternatively, reverse the roles for a task where OpenCode is the implementer.
- Never ask both agents to edit the same branch or working tree concurrently.

## 4. Starter prompts

### Claude Code — implementer

```text
Read AGENTS.md and CLAUDE.md first. Inspect the current code and tests before changing anything.
Task: [paste one narrowly scoped issue].
Work only on your current feature branch. Preserve all market-data safety gates:
AYAR-only Iranian trading scope, source timestamps, strict freshness and instrument identity,
fail-closed NO_TRADE behavior, and execution_enabled=false.
Add regression tests. Do not change production settings, secrets, bindings, or deployment.
Run relevant tests and report exact commands/results. Do not merge or deploy.
```

### OpenCode — independent reviewer

```text
Read AGENTS.md first. Perform a read-only review of branch [branch name] compared with main.
Focus on correctness, stale or fabricated market data, AYAR identity and units, timestamp/freshness,
timeouts, partial snapshots, signal eligibility, security, and missing regression tests.
Do not edit files, merge, or deploy. Return findings ordered by severity with file/line references.
If no issues are found, say so and list the tests you independently ran.
```

## 5. Review and handoff

1. Inspect `git diff --check` and `git diff main...HEAD`.
2. Run the repository's relevant tests and CI.
3. Ask the reviewer agent to inspect the exact implementation commit.
4. Resolve findings and open a pull request.
5. Human maintainer reviews and explicitly approves merge/deploy.

## 6. Project-specific stop conditions

Stop and report instead of guessing if:
- TSETMC or another source returns ambiguous instrument identity or undocumented units.
- The source timestamp is missing, malformed, or stale.
- Quote, NAV, order book, or market-session data disagree.
- A timeout or partial response would otherwise make a signal appear eligible.
- A task requires a paid provider, new credential, production setting, or live order permission.

A green build or API health check does not prove that AYAR market data is live or signal-eligible.
