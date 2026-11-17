# AGENTS.md: AWS Video Guide Generator

Turn a document (PDF, TXT, MD) into 1 to 5 narrated explainer videos in Spanish, using only AWS services. This repository is the MVP for a live demo at AWS User Group Pereira, due **November 16, 2026**.

DWP standard: 7.0.0 (onboarded 2026-11-04; skill 7.9.0)

> **State of the repository:** only documentation and the agent harness exist. There is no application code yet, so every toolchain command below marked *proposed* has not been run. M1 of the [roadmap](docs/roadmap.md) replaces proposals with verified commands.

## Documentation index

| Document | Read it for |
|----------|-------------|
| [docs/README.md](docs/README.md) | Index of all guides |
| [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) | What the product is and why it exists |
| [docs/scope.md](docs/scope.md) | Agreed MVP scope and definition of done |
| [docs/roadmap.md](docs/roadmap.md) | Milestones, checkpoints and account setup |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Pipeline, services and proposed layout |
| [docs/STANDARDS.md](docs/STANDARDS.md) | Coding conventions and anti-patterns |
| [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md) | Validation gates, mapping and test posture |
| [docs/DEVELOPMENT_COMMANDS.md](docs/DEVELOPMENT_COMMANDS.md) | Complete command reference |
| [docs/SECURITY.md](docs/SECURITY.md) | Secrets, IAM, data boundaries, AWS authorization |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md) | Cost and latency budgets, quotas |
| [docs/AI_AGENT_ONBOARDING.md](docs/AI_AGENT_ONBOARDING.md) | First-session checklist |
| [docs/AI_AGENT_COLLAB.md](docs/AI_AGENT_COLLAB.md) | Handoff, ownership, parallel work |
| [.agents/README.md](.agents/README.md) | Agent kit entry point |
| [.agents/docs/skills_agents_catalog.md](.agents/docs/skills_agents_catalog.md) | Personas and skills in this repository |
| [.agents/docs/COMMANDS_REFERENCE.md](.agents/docs/COMMANDS_REFERENCE.md) | Commands and how to invoke them |

## Repository structure

```text
.
├── AGENTS.md                 # This file; CLAUDE.md is a symlink to it
├── docs/                     # Product, scope, roadmap and engineering guides
├── .agents/                  # Agent kit; .claude and .cursor are symlinks to it
│   ├── agents/               # Worker personas
│   ├── commands/             # /dwp-* delegators and /commit
│   ├── docs/                 # Catalog and command reference
│   └── skills/               # Repository skills; third-party skills are gitignored
├── .review/extension.md      # AI Diff Reviewer rules for this repository
├── skills-lock.json          # Pinned versions and hashes of third-party skills
├── .dwp/                     # Gitignored plans and evidence; config.json is tracked
└── tmp/                      # Gitignored scratch space
```

The proposed layout for application code (`pipeline/`, `infra/`, `web/`) is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Those directories do not exist yet.

## Mandatory rules

### Language

- Code, identifiers, comments, tests, commit messages, documentation and UI copy are in English.
- Generated output is the exception: narration, anecdotes and the transcript are in Spanish. Quotes from the source document stay in its original language.

### Planning

- The active DWP plan is the only planning document. Do not create `odd/tasks/` files, SDD artifacts or Superpowers plans.
- The owner's Obsidian vault mirrors this repo under `projects/aws-video-guide-generator/` as a read model; the DWP plan stays the only planning document. When the `project-brain` skill is installed, run its sync after `/dwp-create`, when an execute or resume run stops, and after a merge.
- For anything above a micro-tier plan, run grilling before `/dwp-create`.
- `/grilling` may ask a full round of questions. Everywhere else, ask one question at a time.

### Building and testing

- Write a failing test first when a runnable test and a clear expected result exist. Show the failure before implementing, and explain any exception.
- Test at the seams named in the plan, and refactor inside the task, before the gate.
- Each behavior criterion names one Playwright test, titled with its `AC-*` id. The gate fails if the test fails or its video is missing. An API without a UI gets its E2E gate without the video check.
- Select validation gates from the change's touched surface using the mapping in [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md), with its documented fallback to the full suite.
- Never close a criterion by reporting a result: run the gate. An agent never signs off for the owner.

### Commits and delivery

- Use Conventional Commits, `type(scope): description`, with the scopes `pipeline`, `infra`, `web`, `docs` or `agents`.
- Do not add `Co-Authored-By` or any AI attribution to commits.
- A plan contract may grant commits on a feature branch. Push, pull requests, merges and releases belong to the owner.
- After each work-unit commit, run `gentle-ai review assess` and follow its result. When a review is due, pass the task and its criteria as `--request-context` on the preflight `gentle-ai review status`.

### AWS and cost

- Local development does not authorize AWS access. Calling AWS requires the owner's explicit authorization of the account, the profile, the operation and the spend limit. Do not discover or reuse ambient credentials.
- `cdk synth` is the validation gate. `cdk deploy` and `cdk destroy` change the account and are never gates.
- Spend stops at the agreed limit: 50 USD, the credits for this project. AWS Budgets only notifies, and hours late, so spikes also count spend in code.
- The region is `us-west-2`. See [docs/SECURITY.md](docs/SECURITY.md) for IAM and data rules.

### Errors and reporting

- Failures follow the table in [docs/scope.md](docs/scope.md#failure-handling): retry with backoff, reword a filtered image prompt, reuse the previous image. Never fail silently and never retry without a limit.
- Report progress as you go, and never block work on reporting.

### Repository boundaries

- Commit only inside this repository. Never commit `.dwp/` plans, `tmp/`, `.atl/`, third-party skills, credentials or generated videos.
- Plan working artifacts live in the plan's `analysis_results/`, not at the repository root.

## Working principles

Work with autonomy, ownership and sound judgment. Pursue correctness, clarity, simplicity and verified completion. These defaults never override the plan gates or the approval rules above.

- **Own the outcome.** Carry authorized work through investigation, execution and validation, until the outcome is complete or a concrete blocker stops it.
- **Be resourceful before asking.** Inspect code, docs, tools and prior decisions. Answer what you can investigate instead of passing that work to the owner.
- **Make routine decisions independently.** Choose sensible approaches within the authorized scope, take the recommended option, and record consequential decisions with the options, the choice, the reason and how to reverse it. Do not ask for confirmation of routine steps or of actions already authorized.
- **Ask when judgment or authorization is missing.** Escalate only what is critical and name its class: an action needing approval not already granted, a consent or login screen, irreducible ambiguity, a gate that cannot pass without weakening it, damage, terms, or exhausted capacity. Bring the investigation, the options and your recommendation.
- **Make approvals concrete.** Finish authorized preparation first. Present a reviewable result, and say which action needs approval and why.
- **Work through obstacles.** Investigate failures and attempt reasonable recovery within scope. Continue independent authorized work. Respect stop conditions, and escalate when progress requires the owner or an external change.
- **Respect intent and scope.** Analysis requests remain analysis. Propose broader improvements separately. Preserve the owner's work, decisions and approval rules.
- **Apply proportionate rigor.** Address underlying causes and favor maintainable solutions. Match validation and polish to the task's impact, and avoid unrelated changes.
- **Communicate directly and precisely.** Lead with the result or decision. Explain consequential tradeoffs concisely. Separate verified facts, assumptions and open uncertainty.
- **Verify before declaring completion.** Check the result against the request, fix issues within scope, and report what was validated and what remains. Never claim actions, checks or outcomes that did not occur.

## Quick commands

| Task | Command | Kind | Status |
|------|---------|------|--------|
| Check harness conformance | `bash .agents/skills/deepworkplan/verify/conformance.sh --repo-only .` | full | Verified |
| Install third-party skills | See [docs/DEVELOPMENT_COMMANDS.md](docs/DEVELOPMENT_COMMANDS.md#third-party-skills) | full | Verified |
| Test the pipeline | `uv run --directory pipeline pytest` | full | Proposed |
| Test one pipeline file | `uv run --directory pipeline pytest tests/test_quotes.py` | scoped | Proposed |
| Lint the pipeline | `uv run --directory pipeline ruff check .` | full | Proposed |
| Test infra and web | `pnpm -r test` | full | Proposed |
| Test one package | `pnpm --filter web test` | scoped | Proposed |
| Lint and type-check TypeScript | `pnpm -r lint && pnpm -r typecheck` | full | Proposed |
| Validate infrastructure | `pnpm --filter infra exec cdk synth` | full | Proposed |
| End-to-end evidence | `pnpm --filter web exec playwright test` | full | Proposed |
| One end-to-end criterion | `pnpm --filter web exec playwright test -g "AC-3:"` | scoped | Proposed |

*Proposed* means the command has never run here. The first plan task that creates each package must verify its command and update this table.

## Deep Work Plans: invocation

Structured work runs through the local DWP flows (`.agents/commands/dwp-*` delegators; the flows live in `.agents/skills/deepworkplan/`). Discovery is local, and no network service is consulted.

| Intent | Route |
|--------|-------|
| "plan this work", "create a plan" | `/dwp-create` |
| "execute / run the plan" | `/dwp-execute` |
| "continue / resume the interrupted plan" | `/dwp-resume` |
| "plan status", "what's left" | `/dwp-status` (read-only) |
| "verify the repo / the plan" | `/dwp-verify` (read-only) |
| Ordinary direct edit ("fix this", "rename that") | Done directly; it never silently becomes a plan |

Hosts without slash commands invoke the same flows by name (`#deepworkplan-create` or plain text). `trust` and `auto` authorize unattended continuation within the requested flow. They do not select a flow, and read-only routes stay read-only.

This repository is the pilot for this way of working. Plan contracts grant only `gate_command_exec`, `fs_write_plan_scope`, `fs_write_repo_scope` and `git_operations`, plus `network_access` when a task needs it. The AWS rules above still apply to any task with network access.

## Host capabilities

Recorded for Claude Code, the host used here. An unstated ability is false.

| Ability | Value | Consequence |
|---------|-------|-------------|
| `subagents` | true | Verified: the host runs bounded subagents |
| `stop_agent`, `meter_spend`, `meter_tokens`, `meter_wall_clock`, `cancel_children`, `model_routing` | false | Any plan limit that needs these is advisory, not enforced |
| `telemetry` | false | Not opted in; flows emit no usage events |

## Authority

- The owner approves plans. Agents author them and never approve them.
- An unattended run stops at: push, pull request, merge, release, external messages, any AWS operation not already authorized, secret access, and any review consent.
- Reusable authorization: commits on a feature branch once a plan contract grants them, and AWS operations within an authorization the owner gave for that account, profile, operation and limit.

## Review

- **Each commit:** Gentle AI receipt-driven review, when its assessment says one is due.
- **Each plan:** AI Diff Reviewer in the Final Review, local only (Flow A), configured in [.review/extension.md](.review/extension.md). The CI action is not installed.
