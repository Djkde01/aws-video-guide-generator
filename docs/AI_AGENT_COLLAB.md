# Agent collaboration

One owner supervises, validates and approves, and agents do the implementation, sometimes unattended. The active DWP plan is the shared record, so agents hand off through it rather than through chat.

## Who owns what

| Job | Owner |
|-----|-------|
| Product decisions, plan approval, sign-off on videos | The owner |
| Push, pull requests, merges, releases, AWS authorization | The owner |
| Plan authoring and task execution | Agents, within the plan contract |
| Closing a criterion | The gate runner or the owner's sign-off, never an agent's report |
| Reviewing each commit | Gentle AI receipt-driven review, when its assessment says it is due |
| Reviewing the whole plan | AI Diff Reviewer, in the Final Review |
| Long-term decisions and discoveries | Engram memory; task state stays in the plan journal |

## Handoff

- `/dwp-resume` recovers an interrupted plan from its journal, so no separate handoff document is needed.
- Before stopping, leave the working tree in a state the journal describes, and commit finished work units on the feature branch.
- Record decisions in the plan, with the options, the choice and how to reverse it.

## Unattended runs

The owner allows agents to work while away. An unattended run stops at the points listed under Authority in `AGENTS.md`. Review consents can stall a run, so the owner answers them during supervision windows.

## Parallel work

Start with one lane. When parallel work is needed:

- Each writer declares its files, and two writers never touch the same file.
- A shared file has one owner, or gets edited at the end.
- Writers do not run repository-wide formatters, generators or installs.
- Check whether plan state in `.dwp/` survives across worktrees before relying on it. This is an open question in this pilot.

## Avoiding conflicts

- Preserve changes you did not make, and ask before overwriting them.
- Reuse existing helpers for shared state, such as cost tracking and model configuration.
- Keep scratch files in `tmp/` and plan artifacts in the plan's `analysis_results/`.
