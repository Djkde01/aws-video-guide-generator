# Review overrides for aws-video-guide-generator

A Step Functions workflow on AWS (`us-west-2`) turns an uploaded PDF, TXT or MD into 1 to 5 narrated Spanish videos. Python 3.12 Lambdas in `pipeline/` (boto3, pypdf, jsonschema, Graphviz `dot`), Node Lambdas in `video/lambda/` that render with Remotion 4.0.529 and its bundled ffmpeg, a CDK stack in `infra/lib/video-guide-stack.ts`, and a React and Vite app in `web/` with Playwright evidence. Every paid call counts against a hard 50 USD limit, and a live demo depends on one run finishing, so spend, retries and the stage contract matter more than style.

## Severity overrides for this codebase

- **Always `critical`:**
  - A Bedrock or Polly call that bypasses `CostLedger.guarded` and its `record_*` (`pipeline/src/video_guide/cost.py`), or a Node step not wrapped in `guarded` (`video/lambda/guarded.mjs`): spend would pass the limit unseen.
  - A workflow retry with no `maxAttempts`, or a handler loop that retries a paid call, in `infra/lib/video-guide-stack.ts` or `pipeline/src/video_guide/`.
  - IAM in `workflowTask` or `allowApi` widened past the key patterns a step names (`reads`, `writes`, `lists`), an `s3:ListBucket` without an `s3:prefix` condition, or any `Action: "*"`/`Resource: "*"`.
  - Model output reaching a shell or the DOT source unescaped: node ids must stay out of DOT and labels go through `maps._escaped`; `subprocess.run` keeps a list argv with no `shell=True`.
  - An S3 key built from event or model data without `stage.meta_key` validation (`STAGE_NAME`, `OWNER_ID`), or an API signed URL that can point outside `videos/<id>/video.mp4` (`api._from_fragments`).
  - Credentials, account ids, profile names or the access code in any tracked file.

- **Escalate to `warning`:**
  - A stage raising `StageError` after a paid call, or wrapping a transient error in it: `StageError` is in `FINAL_ERRORS`, so the workflow never retries it (`docs/STANDARDS.md` stage contract, `docs/scope.md` failure table).
  - A new final error name in Python or Node that is not added to `FINAL_ERRORS`, or one added there that a retry could fix. Lambda reports a Python error by its class name, so a subclass of `StageError` is not matched as `StageError`.
  - A stage that writes another stage's fragment, writes its fragment before its artifact, or passes media, script or document text through workflow state instead of S3 keys (`VIDEO_STATE` in `handlers/steps.py`).
  - A prompt string inlined in Python instead of a file in `pipeline/prompts/<name>.md` loaded with `prompts.load_prompt`/`fill`, or a prompt not hashed in `step_config.py`.
  - Untrusted text (document, evaluator feedback) put into a prompt without `model_call.data_block`/`document_block`.
  - A change to the render chunk contract (`render_props.chunk_ranges`, inclusive `to`, `CHUNK_OPTIONS` in `video/lambda/chunks.mjs`) without the matching change on the other side.
  - A concurrency or quota constant (`NARRATE_WORKERS`, `MAX_CONCURRENT_VIDEOS`, `MAX_CONCURRENT_CHUNKS`, `CHUNK_FRAMES`, `MAX_VIDEO_FRAMES`) changed without `docs/PERFORMANCE.md`.
  - A model id hard-coded outside `pipeline/src/video_guide/config.py`.

- **De-escalate to `info`:**
  - Style that ruff (`E, F, I, B, UP`, line length 100) or the TypeScript linter would catch.

## Don't comment on

- Spanish in `pipeline/prompts/`, fixtures or generated narration: narration and transcripts are Spanish by design; code and docs are English.
- Prompt wording in `pipeline/prompts/*.md`: the owner approves each text, and tests never assert wording.
- Simplifications marked with a `ponytail:` comment that names their ceiling, such as the per-video reads in `api.list_videos`.
- The shared access code being weaker than real auth, and the missing delete or expiry: accepted for the single-tenant demo.
- Recorded fixtures under `pipeline/tests/fixtures/` and `video/fixtures/`: they are model output captured as data.
- Handler names that differ from stage names (`maps` is Map layout, `render_props` is Assemble): kept so state and log names stay stable.

## Repo-specific conventions

- A stage follows `pipeline/src/video_guide/stage.py`: reads by key with its helpers, checks `meta_key` before any paid call, and writes only its own fragment with `write_meta` once its artifact is stored. Concat's `meta/concat.json` is written last, because its existence lists the video.
- The API merges fragments as untrusted data (`api._from_fragments`): every field is type-checked and a malformed fragment hides the video rather than failing the list.
- Narrate shares one `CostLedger` across threads: records go through `_record` under its lock, and an error the workflow matches by name (`NAMED_FOR_THE_WORKFLOW`) must be re-raised unchanged.
- Render draws video-only chunks; Concat joins them with `combineChunks` and adds the narration once. `RenderInternals.callFf` is internal to the pinned Remotion version: bumping it must rerun `check:chunks`.
- Commits are Conventional Commits with scopes `pipeline`, `infra`, `web`, `docs`, `agents` (`docs/STANDARDS.md`; no scope is documented for `video/`), with no AI attribution. The active DWP plan is the only planning document; flag any `odd/tasks/` file.

## Test-strategy expectations

- A seam change (stage input or output, S3 key layout, fragment fields, workflow state, IAM pattern, chunk ranges) comes with a test at that seam: `pipeline/tests/test_handlers.py`, `test_stage.py`, `test_api.py`, `infra/test/workflow*.test.ts`, `infra/test/iam-policies.test.ts`, `video/tests/*.test.ts`.
- Tests never call AWS; they use the fakes in `pipeline/tests/conftest.py` and recorded model responses.
- A new final error has a workflow test that it is not retried, and a handler test that it is raised before spending.
- A behavior criterion has a Playwright test in `web/e2e/` titled with its `AC-*` id.
