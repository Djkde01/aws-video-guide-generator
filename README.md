# AWS Video Guide Generator

Turn a document (PDF, TXT or MD) into 1 to 5 short narrated explainer videos in Spanish, on AWS. The stack is AWS first: a tool outside AWS enters only when a measured proof of concept shows it beats the current one in quality or cost, and its data and secrets are reviewed ([docs/SECURITY.md](docs/SECURITY.md#tools-outside-aws)).

It was built as a demo for AWS User Group Pereira (November 30, 2026). A 4-minute video takes about 5 minutes to generate and costs about 0.16 USD.

## How it works

A Step Functions workflow runs one Lambda per stage. Every stage reads its inputs from S3 by id and leaves an artifact and a metadata fragment.

1. **Ingest and Sanitize** read the document's text.
2. **Plan** splits it into a series of videos and picks a setting for each (Amazon Bedrock, Mistral Large 3).
3. For each video: **Script** writes it in cycles of situation, concept and consequence; **Narrate** records the voice (Amazon Polly) beside **Map layout**; **Assemble** plans the frames; **Render** draws them with Remotion in parallel chunks; **Concat** joins them.

An evaluator scores the plan and each script, one criterion at a time. Quotes are copied from the document and checked in code. Scenes are vector drawings, so no image is generated.

The web app (React, served by CloudFront) uploads a document, shows the progress of the generation and plays the videos.

## Repository layout

| Folder | What it holds |
|---|---|
| `pipeline/` | Python Lambdas, prompts and their tests |
| `video/` | The Remotion composition and the render Lambdas |
| `infra/` | The CDK stack |
| `web/` | The web app and its Playwright tests |
| `docs/` | Product, architecture, standards, security and performance |

## Run the checks

You need Python with [uv](https://docs.astral.sh/uv/), Node with pnpm, ffmpeg and Graphviz.

```bash
uv run --directory pipeline pytest
pnpm install
pnpm --filter infra exec vitest run && pnpm --filter web exec vitest run && pnpm --filter video exec vitest run
pnpm --filter infra exec cdk synth
```

`bash scripts/ci.sh` runs every check. The tests never call AWS.

## Deploy it in your own account

Deploying creates resources that cost money. Read these first:

- [docs/roadmap.md](docs/roadmap.md#before-m1-aws-account-setup): what the account needs (model access in `us-west-2`, a budget, the bootstrap).
- [docs/DEVELOPMENT_COMMANDS.md](docs/DEVELOPMENT_COMMANDS.md#commands-that-change-aws): the deploy commands.
- [docs/SECURITY.md](docs/SECURITY.md): roles, the access code and the spend limit.

The app is protected by one shared access code and a daily cap of generations. A spend limit in code stops model and voice calls before a monthly amount is passed.

## Documentation

Start at [docs/README.md](docs/README.md). [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains the pipeline, [docs/PERFORMANCE.md](docs/PERFORMANCE.md) records every measurement, and [docs/TUNING.md](docs/TUNING.md) says where each tuned value comes from.

`AGENTS.md` and `.agents/` describe how AI coding agents work in this repository. You can ignore them to use or read the project.

## Security

See [docs/SECURITY.md](docs/SECURITY.md#reporting) to report a vulnerability in private.

## License

[MIT](LICENSE).
