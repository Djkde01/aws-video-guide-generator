# Review overrides for aws-video-guide-generator

Application code does not exist yet, so these rules come from `docs/scope.md`, `docs/SECURITY.md` and `docs/STANDARDS.md`, not from existing code. Paths are the proposed layout. Regenerate this file with `generate-extension` once `pipeline/`, `infra/` and `web/` exist.

## Severity overrides for this codebase

- **Always `critical`:**
  - An S3 bucket in `infra/` without public access blocked, or a URL that does not expire.
  - An IAM `Action: "*"` or `Resource: "*"` in `infra/`, unless a comment names why no narrower option exists.
  - Credentials, account IDs, access codes or profile names in any tracked file.
  - Model output or document text reaching a shell, an ffmpeg argument, or raw DOT without escaping, in `pipeline/`.
  - An API route in `pipeline/` that skips the access code or the daily cap.
  - A retry with no limit, in a handler or a workflow state: it can spend money without bound.

- **Escalate to `warning`:**
  - A Bedrock or Polly call that does not record its cost, because the real cost per video is a product feature.
  - A concept segment accepted without code verifying its quote against the document.
  - A technical claim in generated content that does not come from the document.
  - A retry loop inside a handler instead of the workflow's retry policy.
  - Media passed through Step Functions state instead of S3 keys.
  - A model ID hard-coded outside the configuration module.
  - A behavior criterion with no Playwright test titled with its `AC-*` id.

- **De-escalate to `info`:**
  - Style that ruff or the TypeScript linter would catch.

## Don't comment on

- Spanish text in prompts, fixtures or generated narration. Spanish output is required, and only code and docs must be in English.
- The missing delete feature and missing automatic expiry. Both are out of scope.
- The shared access code being weaker than real authentication. It is accepted for a single-tenant demo.

## Repo-specific conventions

- Pipeline handlers stay thin and call plain functions.
- Commits use the scopes `pipeline`, `infra`, `web`, `docs` and `agents`, with no AI attribution.
- The DWP plan is the only planning document, so flag any `odd/tasks/` or similar file.

## Test-strategy expectations

- A change to a seam (output schema, S3 key layout, state input and output, API contract, access code) comes with a test for that seam.
- Tests do not call AWS by default, and use recorded model responses.
- Tests assert observable behavior, not internal call sequences.
