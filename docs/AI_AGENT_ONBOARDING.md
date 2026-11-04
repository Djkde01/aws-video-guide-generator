# Agent onboarding

Follow this checklist in your first session. It takes a few minutes, and it does not need AWS access.

1. **Read the entry point.** Read `AGENTS.md`, including the rules on planning, AWS access and commits.
2. **Learn the goal.** Read [PRODUCT_SPEC.md](PRODUCT_SPEC.md), then [scope.md](scope.md) and [roadmap.md](roadmap.md).
3. **Install the third-party skills** if `.agents/skills/deepworkplan/` is missing, using the commands in [DEVELOPMENT_COMMANDS.md](DEVELOPMENT_COMMANDS.md#third-party-skills).
4. **Check the harness.** Run the conformance command. It should exit 0.

   ```bash
   bash .agents/skills/deepworkplan/verify/conformance.sh --repo-only .
   ```

5. **Check for a plan in progress.** Run `/dwp-status`, and resume with `/dwp-resume` if a plan is open. The active plan is the only planning document.
6. **Install the toolchain**, once the packages exist, with the commands in [DEVELOPMENT_COMMANDS.md](DEVELOPMENT_COMMANDS.md). Today there is nothing to install.
7. **Find your gates** in [TESTING_GUIDE.md](TESTING_GUIDE.md). Treat any command marked *proposed* as unverified until you have run it.

## Where things live

| You need | Look in |
|----------|---------|
| Agreed scope and limits | [scope.md](scope.md) |
| Current plan and evidence | `.dwp/plans/`, which is gitignored and local |
| Design and services | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Secrets, IAM and AWS rules | [SECURITY.md](SECURITY.md) |
| Cost and quotas | [PERFORMANCE.md](PERFORMANCE.md) |
| Personas and skills | `.agents/docs/skills_agents_catalog.md` |
| Scratch files | `tmp/`, which is gitignored |

## Before you call AWS

Stop and check [SECURITY.md](SECURITY.md#aws-authorization-for-agents). You need the owner's explicit authorization. Having credentials on the machine is not authorization.
