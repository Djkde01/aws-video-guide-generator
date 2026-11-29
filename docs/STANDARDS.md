# Coding standards

When this page and the linter configuration disagree, the configuration wins and this page gets updated.

## Language and naming

| Area | Convention |
|------|------------|
| Python | `snake_case` functions and modules, `PascalCase` classes, type hints on public functions |
| TypeScript | `camelCase` values, `PascalCase` types and React components, strict mode on |
| Tests | `test_*.py` in Python, `*.test.ts` or `*.test.tsx` in TypeScript |
| End-to-end tests | The title starts with the criterion id, and `test.step` follows the use case |
| AWS resources | Let CDK generate physical names, unless a name has to be stable |

## Structure

- One Lambda handler per pipeline step. The handler parses the event and calls a plain function, so the logic can be tested without AWS.
- Pass S3 keys between steps, never media.
- Reuse the shared helper when one exists. In particular, every Bedrock and Polly call goes through a single path that records cost, because the real cost per video is a product feature.
- Do not add an abstraction for a single implementation. Add it when the second use appears.
- A stage follows the contract in `pipeline/src/video_guide/stage.py`: it reads its inputs by key with the helpers there, raises `StageError(stage, reason)` before any paid call when its input cannot work, and writes only its own fragment with `write_meta(s3, owner_id, stage, data)` after its artifact is stored. A new field the API returns gets an owner in the [field table](ARCHITECTURE.md#stage-contract-and-metadata-fragments) first.

## Errors and logging

- Let Step Functions own retries through its retry configuration. Handlers raise typed errors rather than sleeping and looping.
- Follow the [failure handling table](scope.md#failure-handling). Every retry has a limit.
- A stage's prompts, examples and rubrics live in `pipeline/prompts/<stage>.md`, load with `prompts.load_prompt` and `prompts.fill`, and are hashed in `step_config.py`. Tests assert on loading, placeholders and behaviour, never on wording. A prompt file is committed only after the owner approves its text.
- Every file in `pipeline/prompts/` starts with its header (`name`, `description`, `inputs`, `outputs`, `version`), and its `inputs` name every `{placeholder}` of its body. Number `version` as A.B.C (owner, 2026-11-28: "A= Breaking change  B= Major change  C= Minor change or bugfix"): raise A when the prompt's contract with the code changes, that is, its `inputs` placeholders or the JSON shape its `outputs` asks for; raise B when what the prompt asks changes without that, such as a rule or a criterion's Do and Don't list added, removed or restructured; raise C for wording, a typo or an example fix that changes no rule; a raise resets the numbers to its right, and a file whose body did not change keeps its version. A base prompt never names a model or holds a rule for one family: such a rule goes in `pipeline/prompts/models/<family>.md`. Tuned numbers follow `docs/TUNING.md`: a new constant gets its row, with its source and evidence, in the same change.
- Log JSON lines to CloudWatch with the document id, video id and step. Do not log document text, prompts in full, or signed URLs.

## Generated content

- Technical facts come only from the document. Anecdotes are fictional, and they are never attributed to real people or companies.
- Model output is untrusted input. Each output is a Pydantic model in `schemas.py`, the only source of the schema sent and of its validation (`model_call.call_structured`); a limit Bedrock refuses is a validator, left out of the schema sent. Then verify quotes in code.

## Commits

Conventional Commits with the scopes `pipeline`, `infra`, `web`, `video`, `docs` and `agents`. Keep tests and docs in the same commit as the behavior they cover. Do not add AI attribution.

## Anti-patterns

- `Action: "*"` or `Resource: "*"` in IAM, except where a service gives no narrower option, with a comment saying so.
- A public S3 bucket or a non-expiring URL.
- Credentials or account IDs in code, tests or docs.
- Hard-coded model IDs outside one configuration module.
- A retry loop inside a handler, or a retry with no limit.
- A second planning document next to the DWP plan.
- Tests that assert internal call sequences instead of observable behavior.
