# Agent kit

Personas, commands and skills for agents working in this repository. `.claude` and `.cursor` are symlinks to this directory, so every tool reads the same kit. Start with `AGENTS.md` at the repository root.

| Path | Contents |
|------|----------|
| `agents/` | Worker personas |
| `commands/` | `/dwp-*` delegators, `/skill-create`, `/agent-create`, `/commit` |
| `skills/` | Repository skills; third-party skills are gitignored and pinned in `skills-lock.json` |
| `docs/` | [Catalog](docs/skills_agents_catalog.md) and [command reference](docs/COMMANDS_REFERENCE.md) |
| `settings.json` | Harness permissions: asks before push and deploy, denies reading local secrets |
