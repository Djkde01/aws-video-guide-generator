# Testing guide

Use this guide to turn a task's touched surface into a validation gate. The first commands ran on 2026-11-04, with one smoke test per package; the rows added since then (the video checks, the workflow and role tests) were not all rerun on one date. The quick commands in [AGENTS.md](../AGENTS.md#quick-commands) record which commands are verified. Replace the example paths with real ones as modules appear.

## Layers

| Layer | Tool | Location | Naming |
|-------|------|----------|--------|
| Pipeline unit | pytest, managed with uv | `pipeline/tests/`, mirroring `pipeline/src/video_guide/` | `test_<module>.py` |
| Pipeline lint | ruff | `pipeline/` | Project-wide |
| Infrastructure | Vitest with CDK `Template` assertions | `infra/test/` | `*.test.ts` |
| Web unit | Vitest | Next to the component | `*.test.tsx` |
| Video | Vitest on presentational components, rendered to markup at chosen frames | `video/tests/` | `*.test.ts(x)` |
| Video render | Remotion render of a recorded props fixture, checked with ffprobe | `video/scripts/check-fixture.mjs` | `check:fixture` |
| End to end | Playwright with video | `web/e2e/` | `*.spec.ts`, title starts with `AC-*` |

### Commands

| Check | Full | Scoped | Working directory | Expected evidence |
|-------|------|--------|-------------------|-------------------|
| Harness | `bash .agents/skills/deepworkplan/verify/conformance.sh --repo-only .` | None | Repository root | Exit code 0 and `CONFORMANT` |
| Pipeline tests | `uv run --directory pipeline pytest` | `uv run --directory pipeline pytest tests/test_smoke.py` | Repository root | A non-empty `collected` count; pytest exits 5 when it selects nothing |
| Pipeline by name | Not applicable | `uv run --directory pipeline pytest -k smoke` | Repository root | Selected tests above zero |
| Pipeline lint | `uv run --directory pipeline ruff check .` | `uv run --directory pipeline ruff check tests/test_smoke.py` | Repository root | Exit code 0 |
| TypeScript tests | `pnpm --filter infra exec vitest run && pnpm --filter web exec vitest run && pnpm --filter video exec vitest run` | `pnpm --filter web exec vitest run src/App.test.tsx` | Repository root | A non-empty test count; Vitest fails when it selects nothing |
| Lint and types | `pnpm -r lint && pnpm -r typecheck` | `pnpm --filter infra typecheck` | Repository root | Exit code 0. Type-checking is project-wide per package |
| Infrastructure | `pnpm --filter infra exec cdk synth` | None; the stack synthesizes as a whole | Repository root | Template written, no AWS call |
| End to end | `bash scripts/e2e-gate.sh --all` | `bash scripts/e2e-gate.sh AC-toolchain-runs` | Repository root | Tests pass and each has its video |
| Evidence gate | `bash scripts/test-e2e-gate.sh` | None | Repository root | Eight `ok` lines |
| Video render | `pnpm --filter video run check:fixture` | None | Repository root | `OK:` with the fixture's frame count; the first run downloads Chrome Headless Shell |
| Render in chunks | `pnpm --filter video run check:chunks` | None | Repository root | The fixture rendered as video-only chunks and joined, with the narration added, as Render and Concat do |
| Workflow shape | `pnpm --filter infra exec vitest run test/workflow.test.ts` | None | Repository root | The states in order, the Choice, the Parallel, both Maps and their concurrency, and the retry rules |
| Workflow state | `pnpm --filter infra exec vitest run test/workflow-state.test.ts` | None | Repository root | Every path of the definition reads only ids, keys and chunk ranges |
| Stack roles | `pnpm --filter infra exec vitest run test/iam-policies.test.ts` | None | Repository root | Each role's exact S3 keys and prefixes, and the boundary's room for them |

Do not use `pnpm -r test` as a gate. It exits 0 when a package has no test script.

### End-to-end evidence

`scripts/e2e-gate.sh` sets `DWP_EVIDENCE_DIR`, defaulting to `tmp/e2e-evidence/<id>`. It fails when a test fails, when no test is selected, or when a video is missing. `--all` runs every test not tagged `@aws`. A test tagged `@aws` runs only by its own id, because it reaches the deployed stack and spends money. It needs the owner's authorization.

```ts
// playwright.config.ts
export default defineConfig({
  outputDir: process.env.DWP_EVIDENCE_DIR ?? 'test-results',
  use: { video: 'on', trace: 'on', screenshot: 'on' },
});
```

## Mapping

- **Source to test:** `pipeline/src/video_guide/<module>.py` maps to `pipeline/tests/test_<module>.py`. A component in `web/src/` maps to the test file beside it. A construct in `infra/lib/` maps to `infra/test/`: a change to the state machine runs `workflow.test.ts` and `workflow-state.test.ts`, and a change to a role runs `iam-policies.test.ts`, `security.test.ts` and `api.test.ts`. A component in `video/src/` maps to `video/tests/`; a change to the composition or to `pipeline/src/video_guide/render_props.py` also runs `check:fixture`, and a change to `video/lambda/chunks.mjs`, the render options or the Remotion version runs `check:chunks`. `video/lambda/render.mjs` maps to `video/tests/render.test.ts`, `video/lambda/concat.mjs` to `video/tests/concat.test.ts`, and `pipeline/prompts/*.md` to `pipeline/tests/test_prompts.py`. A change to a tuned constant in `pipeline/src/video_guide/`, `video/lambda/*.mjs` or `infra/lib/video-guide-stack.ts`, or to `docs/TUNING.md`, also runs `uv run --directory pipeline pytest tests/test_tuning_doc.py`.
- **Behavior criterion to test:** each `AC-*` behavior criterion maps to one Playwright test whose title starts with that id.
- **Consumers:** no affected-tests tool is planned. A change to a shared pipeline module (cost tracking, model configuration, schemas) runs all pipeline tests. A change to an API contract runs the pipeline and web tests, then the end-to-end suite.

## Blind spots

No static mapping sees these changes, so check them by hand or with the wider gate:

- **Model prompts and output schemas.** A prompt change can break the narrative or the quote checks with no code change. Fixture tests do not catch it, so it needs a real model call, which needs AWS authorization.
- **Step Functions definitions.** Local tests do not run the workflow. `infra/test/workflow.test.ts` and `workflow-state.test.ts` check the synthesized definition, not how Step Functions evaluates it: the JSONata Choice, the Parallel's `ResultSelector` and the Maps' item selectors are first proven by a real run.
- **Container image contents.** ffmpeg, Graphviz and fonts are only proven by running the image.
- **IAM policies.** `cdk synth` accepts a policy that AWS will later deny.
- **Video quality.** A passing test shows that a video exists, not that it looks right. Use an owner sign-off criterion for that.

## Escalation

Run the full suite when any of these change:

- `pipeline/pyproject.toml`, `uv.lock`, `package.json`, `pnpm-lock.yaml` or a TypeScript or lint configuration.
- Output schemas, shared pipeline modules, or the API contract.
- The Playwright configuration or the gate script.
- `scripts/ci.sh` or `.github/workflows/ci.yml`. Run `bash scripts/test-ci.sh`, and `bash scripts/ci.sh` for the full run CI makes.

## Fallback

When a scoped gate cannot be derived with confidence, run `uv run --directory pipeline pytest && pnpm --filter infra exec vitest run && pnpm --filter web exec vitest run && pnpm --filter video exec vitest run && pnpm --filter infra exec cdk synth`.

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
| Quotes exist in the document | Pipeline unit test | Yes |
| A flow works in the browser | Playwright with video | Yes |
| The stack synthesizes | `cdk synth` | Yes |
| A 5-minute video costs under 1 USD | Real generation with recorded cost | Needs AWS authorization |
| The stack deploys on a clean account | Real deployment | Needs AWS authorization |
| Narration, scenes, cards and maps look and sound right | Owner sign-off on a video | No |
