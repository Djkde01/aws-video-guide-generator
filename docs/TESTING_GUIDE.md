# Testing guide

Use this guide to turn a task's touched surface into a validation gate. **No application code or test runner exists yet**, so only the first section below describes something verified. The rest is the target setup, and plans must verify each command when it first runs.

## Current capabilities

| Command | Scope | Working directory | Evidence |
|---------|-------|-------------------|----------|
| `bash .agents/skills/deepworkplan/verify/conformance.sh --repo-only .` | Harness conformance | Repository root | Exit code 0 and `CONFORMANT` |

There are no unit, integration or end-to-end tests today, and no scoped test invocation can be verified until a test exists.

## Proposed setup

Everything in this section is **proposed and unverified**. No runner is installed, and the tool versions are chosen when each package is created.

| Layer | Tool | Location | Naming |
|-------|------|----------|--------|
| Pipeline unit | pytest, managed with uv | `pipeline/tests/`, mirroring `pipeline/src/video_guide/` | `test_<module>.py` |
| Pipeline lint and types | ruff, and mypy if type errors escape review | `pipeline/` | Project-wide |
| Infrastructure | Vitest with CDK `Template` assertions | `infra/test/` | `*.test.ts` |
| Web unit | Vitest | Next to the component | `*.test.tsx` |
| End to end | Playwright with video | `web/e2e/` | `*.spec.ts`, title starts with `AC-*` |

### Proposed commands

| Check | Full | Scoped | Working directory | Expected evidence |
|-------|------|--------|-------------------|-------------------|
| Pipeline tests | `uv run --directory pipeline pytest` | `uv run --directory pipeline pytest tests/test_quotes.py` | Repository root | A non-empty `collected` count |
| Pipeline by name | Not applicable | `uv run --directory pipeline pytest -k quote` | Repository root | Selected tests above zero |
| Pipeline lint | `uv run --directory pipeline ruff check .` | `uv run --directory pipeline ruff check src/video_guide/quotes.py` | Repository root | Exit code 0 |
| TypeScript tests | `pnpm -r test` | `pnpm --filter web test` | Repository root | A non-empty test count |
| One TypeScript file | Not applicable | `pnpm --filter web exec vitest run src/Player.test.tsx` | Repository root | One file selected |
| Lint and types | `pnpm -r lint && pnpm -r typecheck` | `pnpm --filter infra typecheck` | Repository root | Exit code 0. Type-checking is project-wide per package |
| Infrastructure | `pnpm --filter infra exec cdk synth` | None; the stack synthesizes as a whole | Repository root | Template written, no AWS call |
| End to end | `pnpm --filter web exec playwright test` | `pnpm --filter web exec playwright test -g "AC-3:"` | Repository root | Test passes and its video exists |

The file names above are examples of the mapping rule, since those files do not exist yet. The task that creates a package replaces the example with a real path and records the selected count. A command that exits 0 having selected nothing is not verified.

### End-to-end evidence

The gate command sets `DWP_EVIDENCE_DIR`, and a gate script fails when a video is missing. That script is this project's own convention and must be written and tested in the plan.

```ts
// playwright.config.ts
export default defineConfig({
  outputDir: process.env.DWP_EVIDENCE_DIR ?? 'test-results',
  use: { video: 'on', trace: 'on', screenshot: 'on' },
});
```

## Mapping

- **Source to test:** `pipeline/src/video_guide/<module>.py` maps to `pipeline/tests/test_<module>.py`. A component in `web/src/` maps to the test file beside it. A construct in `infra/lib/` maps to `infra/test/`.
- **Behavior criterion to test:** each `AC-*` behavior criterion maps to one Playwright test whose title starts with that id.
- **Consumers:** no affected-tests tool is planned. A change to a shared pipeline module (cost tracking, model configuration, schemas) runs all pipeline tests. A change to an API contract runs the pipeline and web tests, then the end-to-end suite.

## Blind spots

No static mapping sees these changes, so check them by hand or with the wider gate:

- **Model prompts and output schemas.** A prompt change can break the narrative or the quote checks with no code change. Fixture tests do not catch it, so it needs a real model call, which needs AWS authorization.
- **Step Functions definitions.** Local tests do not run the workflow.
- **Container image contents.** ffmpeg, Graphviz and fonts are only proven by running the image.
- **IAM policies.** `cdk synth` accepts a policy that AWS will later deny.
- **Video quality.** A passing test shows that a video exists, not that it looks right. Use an owner sign-off criterion for that.

## Escalation

Run the full suite when any of these change:

- `pipeline/pyproject.toml`, `uv.lock`, `package.json`, `pnpm-lock.yaml` or a TypeScript or lint configuration.
- Output schemas, shared pipeline modules, or the API contract.
- The Playwright configuration or the gate script.

## Fallback

When a scoped gate cannot be derived with confidence, run `uv run --directory pipeline pytest && pnpm -r test && pnpm --filter infra exec cdk synth`. Until those packages exist, the fallback is the conformance command in [Current capabilities](#current-capabilities).

Run the full end-to-end suite at the Final Review, and only the tests a task touches during that task.

## Posture

- **Unit tests first.** Fast, deterministic tests of observable behavior and boundaries, including errors, edge cases and regressions. Mock at useful boundaries such as Bedrock and Polly clients, and do not assert internal call sequences.
- **Integration at real seams.** The seams here are the model output schema, S3 key layout, the Step Functions state input and output, the API contract, and access-code enforcement. A task that changes a seam adds a test for it.
- **End to end for the few flows that matter.** Upload to playback, home grouped by document, access code rejected, and the visible cost.
- **Deterministic fixtures.** Use a small sample document, and recorded model responses, in the tests that run on every gate. Tests never call AWS by default.
- **Meaningful assertions.** Assert every observable effect of a rule, not just that a call succeeded.

## Outcome checks

Plan acceptance criteria draw from these checks. What no automated check covers needs an owner sign-off.

| Outcome | Check | Automated |
|---------|-------|-----------|
| Quotes exist in the document | Pipeline unit test | Yes, proposed |
| A flow works in the browser | Playwright with video | Yes, proposed |
| The stack synthesizes | `cdk synth` | Yes, proposed |
| A 5-minute video costs under 1 USD | Real generation with recorded cost | Needs AWS authorization |
| The stack deploys on a clean account | Real deployment | Needs AWS authorization |
| Narration and images look and sound right | Owner sign-off on a video | No |
