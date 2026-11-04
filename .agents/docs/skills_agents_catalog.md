# Skills and agents catalog

Everything listed here exists in this repository, or is installed by the pinned commands in `docs/DEVELOPMENT_COMMANDS.md`. Update this page whenever a skill or persona changes.

## Personas (`.agents/agents/`)

| Persona | Use for | Writes |
|---------|---------|--------|
| `architect` | Design and service decisions, with cost | No |
| `executor` | One bounded plan task, test first | Yes |
| `debugger` | Root cause of a failure | Yes |
| `qa` | Playwright evidence and test quality | Yes |
| `reviewer` | A diff against criteria and standards | No |
| `security-auditor` | IAM, S3 exposure, secrets, untrusted output | No |
| `cost-auditor` | Cost tracking and the 1 USD target | No |
| `perf-optimizer` | Measured generation time | Yes |

## Repository skills (`.agents/skills/`)

| Skill | Use for |
|-------|---------|
| `pipeline-step` | Adding or changing a pipeline step |
| `e2e-evidence` | Proving a behavior criterion with video |

## Third-party skills (gitignored, pinned in `skills-lock.json`)

| Skill | Version | Use for |
|-------|---------|---------|
| `deepworkplan` | 7.9.0 | Plans, execution and conformance |
| `ai-diff-reviewer` | 3.3.16 | Local review in the Final Review |

The owner's machine also provides `grilling` and `tdd` as global skills. They are not part of this repository.
