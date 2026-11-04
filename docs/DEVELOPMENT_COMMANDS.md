# Development commands

Run these from the repository root. **Verified** commands have run here. **Proposed** commands have not, because their packages do not exist yet. The task that creates each package verifies its commands and updates this page.

## Harness

| Command | Kind | Status |
|---------|------|--------|
| `bash .agents/skills/deepworkplan/verify/conformance.sh --repo-only .` | full | Verified |
| `git check-ignore .dwp/plans/.probe tmp/.gitkeep` | full | Verified |

## Third-party skills

Third-party skills are gitignored, and `skills-lock.json` records their pinned versions and hashes. Install them on a fresh clone with:

```bash
npx --yes skills add https://github.com/DailybotHQ/deepworkplan-skill/tree/v7.9.0 --skill deepworkplan -y
```

```bash
npx --yes skills add https://github.com/DailybotHQ/ai-diff-reviewer/tree/v3.3.16 --skill ai-diff-reviewer -y
```

Then confirm the versions. On a clean clone `.claude` is already a symlink to `.agents`, so the installer writes through it:

```bash
grep -m1 '^version:' .agents/skills/deepworkplan/SKILL.md .agents/skills/ai-diff-reviewer/SKILL.md
```

Status: verified on 2026-11-04 with skills CLI through npx. The installed files matched the owner's global copies byte for byte.

## Pipeline (proposed)

| Task | Command | Kind |
|------|---------|------|
| Install | `uv sync --directory pipeline` | full |
| Test | `uv run --directory pipeline pytest` | full |
| Test one file | `uv run --directory pipeline pytest tests/test_quotes.py` | scoped |
| Test by name | `uv run --directory pipeline pytest -k quote` | scoped |
| Lint | `uv run --directory pipeline ruff check .` | full |
| Lint one file | `uv run --directory pipeline ruff check src/video_guide/quotes.py` | scoped |
| Format | `uv run --directory pipeline ruff format .` | full |

## Infrastructure and web (proposed)

| Task | Command | Kind |
|------|---------|------|
| Install | `pnpm install` | full |
| Test everything | `pnpm -r test` | full |
| Test one package | `pnpm --filter web test` | scoped |
| Test one file | `pnpm --filter web exec vitest run src/Player.test.tsx` | scoped |
| Lint and type-check | `pnpm -r lint && pnpm -r typecheck` | full |
| Type-check one package | `pnpm --filter infra typecheck` | scoped |
| Synthesize the stack | `pnpm --filter infra exec cdk synth` | full |
| Run the web app | `pnpm --filter web dev` | full |
| End to end | `pnpm --filter web exec playwright test` | full |
| One end-to-end criterion | `pnpm --filter web exec playwright test -g "AC-3:"` | scoped |

## Commands that change AWS

These require the owner's explicit authorization, and are never validation gates. They are proposed, and `cdk` is not installed globally here.

| Task | Command |
|------|---------|
| Bootstrap the account | `pnpm --filter infra exec cdk bootstrap --profile "$AWS_PROFILE"` |
| Deploy | `pnpm --filter infra exec cdk deploy --profile "$AWS_PROFILE"` |

`AWS_PROFILE` holds the named profile the owner authorizes. No profile name belongs in this repository.

## Local tools

| Tool | State on the development machine |
|------|----------------------------------|
| Node 24, pnpm 11, uv 0.12, Python 3.12, Docker 29, ffmpeg 6.1, AWS CLI 2.38 | Installed |
| Graphviz (`dot`) | Not installed; it is needed in the Lambda image, and optionally locally |
| AWS CDK | Not installed; it comes in as an `infra/` dependency |
