# Development commands

Run these from the repository root. **Verified** commands have run here. **Proposed** commands have not.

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

## Pipeline

Verified on 2026-11-04 with one smoke test.

| Task | Command | Kind |
|------|---------|------|
| Install | `uv sync --directory pipeline` | full |
| Test | `uv run --directory pipeline pytest` | full |
| Test one file | `uv run --directory pipeline pytest tests/test_smoke.py` | scoped |
| Test by name | `uv run --directory pipeline pytest -k smoke` | scoped |
| Lint | `uv run --directory pipeline ruff check .` | full |
| Lint one file | `uv run --directory pipeline ruff check tests/test_smoke.py` | scoped |
| Format | `uv run --directory pipeline ruff format .` | full |
| Check a stored bench report | `uv run --directory pipeline python scripts/check_bench.py --report ../tmp/bench/report.json --max-usd 0.5 --min-runs 10 --min-accepted 6` | scoped |

## Infrastructure and web

Verified on 2026-11-04 with one test per package and one end-to-end test.

| Task | Command | Kind |
|------|---------|------|
| Install | `pnpm install` | full |
| Install the browser | `pnpm --filter web exec playwright install chromium` | full |
| Test one package | `pnpm --filter web exec vitest run` | scoped |
| Test one file | `pnpm --filter web exec vitest run src/App.test.tsx` | scoped |
| Lint and type-check | `pnpm -r lint && pnpm -r typecheck` | full |
| Type-check one package | `pnpm --filter infra typecheck` | scoped |
| Synthesize the stack | `pnpm --filter infra exec cdk synth` | full |
| Test the workflow definition, its states and the ids it passes | `pnpm --filter infra exec vitest run test/workflow.test.ts test/workflow-state.test.ts` | scoped |
| Test the stack roles' grants | `pnpm --filter infra exec vitest run test/iam-policies.test.ts` | scoped |
| Run the web app | `pnpm --filter web dev` | full |
| Test the video package | `pnpm --filter video exec vitest run` | scoped |
| Render the video fixture and check it | `pnpm --filter video run check:fixture` | scoped |
| Render the fixture in chunks, join them and add the narration, as Render and Concat do | `pnpm --filter video run check:chunks` | scoped |
| Preview compositions in Remotion Studio | `pnpm --filter video run studio` | full |
| Render the scene review images and strip (stills, montages, `strip.mp4`) into `.dwp/plans/PLAN_004_review_feedback_and_close/analysis_results/scenes/`, or a folder you pass | `pnpm --filter video exec node scripts/scene-strip.mjs [folder]` | scoped |
| Build the Render and Concat Lambda image locally (downloads the packages and Chrome Headless Shell, about 92 MB, so it needs the owner's approval) | `docker build -f video/Dockerfile -t video-guide-render .` | full |
| End to end | `bash scripts/e2e-gate.sh --all` | full |
| One end-to-end criterion | `bash scripts/e2e-gate.sh AC-toolchain-runs` | scoped |
| Test the evidence gate | `bash scripts/test-e2e-gate.sh` | full |
| Every check, as CI runs it | `bash scripts/ci.sh` | full |
| Test the CI workflow | `bash scripts/test-ci.sh` | scoped |

`pnpm -r test` exits 0 even when a package has no test script, so gates call Vitest directly, which fails when it selects no tests. Only `esbuild` may run install scripts, through `allowBuilds` in `pnpm-workspace.yaml`.

`.github/workflows/ci.yml` runs `scripts/ci.sh` on every push and pull request, with a read-only token and no AWS credentials. Deploys stay manual: each one needs the owner's AWS authorization.

## Commands that change AWS

These require the owner's explicit authorization, and are never validation gates.

| Task | Command |
|------|---------|
| Bootstrap the account, once and with an administrator | `pnpm --filter infra exec cdk bootstrap "aws://$ACCOUNT_ID/us-west-2" --qualifier videoguide --toolkit-stack-name CDKToolkit-videoguide --cloudformation-execution-policies arn:aws:iam::aws:policy/ReadOnlyAccess --profile "$AWS_PROFILE"` |
| Deploy | `pnpm --filter infra exec cdk deploy --profile "$AWS_PROFILE" --parameters AlertEmail="$ALERT_EMAIL"` |
| Deploy with the live demo limits | Add `-c limits=demo` to the deploy command |
| Publish the web app, after a deploy | `AWS_PROFILE="$AWS_PROFILE" bash scripts/deploy-web.sh` |
| Run the flow on the deployed site | `E2E_BASE_URL="$SITE_URL" E2E_ACCESS_CODE="$ACCESS_CODE" bash scripts/e2e-gate.sh AC-web-real-flow`, which generates one real video |
| Bench the script step: 5 runs on each document in `samples/bench.json`, report in `tmp/bench/` (spends about 1 to 2 cents a call, and refuses any call past `--max-usd`, 0.50 USD by default; an error stops it and keeps the finished runs). The report is rewritten after every run, and a bench of 10 runs takes more than 10 minutes, so run it detached from any tool time limit. | `AWS_PROFILE="$AWS_PROFILE" AWS_DEFAULT_REGION=us-west-2 uv run --directory pipeline python scripts/bench_script.py --bucket "$BUCKET"` |
| Replay one step of a run, under a new video id, leaving the run untouched (script and narrate spend) | `AWS_PROFILE="$AWS_PROFILE" uv run --directory pipeline python scripts/replay_step.py --bucket "$BUCKET" --step render --video-id "$VIDEO_ID" --execution-arn "$EXECUTION_ARN" --out ../tmp/replay.json`; feed a replayed narration to a replayed render with `--state-file ../tmp/replay.json` |
| Read the access code, with an administrator | `aws secretsmanager get-secret-value --secret-id VideoGuide-AccessCode --query SecretString --output text --region us-west-2 --profile "$ADMIN_PROFILE"` |
| Deploy the render spike | `pnpm --filter infra exec cdk deploy --app "pnpm exec tsx spike/render-app.ts" --profile "$AWS_PROFILE"` |
| Destroy the render spike | `pnpm --filter infra exec cdk destroy --app "pnpm exec tsx spike/render-app.ts" --profile "$AWS_PROFILE"` |

`AWS_PROFILE` holds the named profile the owner authorizes. No profile name belongs in this repository.

A deploy builds the Render Lambda image from `video/Dockerfile`, which downloads the video package's dependencies and Chrome Headless Shell during the build.

Set `AWS_REGION=us-west-2` when deploying: a profile from `aws login` needs it to renew its token during a deploy. If `docker login` cannot store the ECR token, point `DOCKER_CONFIG` at a temporary directory with no `credsStore`, and delete it afterwards, because it holds the token in plain text.

## Local tools

| Tool | State on the development machine |
|------|----------------------------------|
| Node 24, pnpm 11, uv 0.12, Python 3.12, Docker 29, ffmpeg 6.1, AWS CLI 2.38 | Installed |
| Playwright browser | Installed in the user cache by the command above |
| Graphviz (`dot`) 2.43 and DejaVu fonts | Installed; the map tests need them: `sudo apt-get install graphviz fonts-dejavu-core` |
| AWS CDK | An `infra/` dependency, with no global install |
