# Architecture

An AWS Step Functions workflow turns an uploaded document into MP4 videos stored in a private S3 bucket, and a small web application starts generations and plays the results. **None of this exists yet.** It describes the agreed design, and milestones M1 to M3 of the [roadmap](roadmap.md) will build and correct it.

## Pipeline

```mermaid
flowchart TD
    A[Upload document to S3] --> B[Extract text with pypdf]
    B --> C[Plan series: topics, video count, durations]
    C --> D[Write script for each video]
    D --> E[Verify literal quotes in code]
    E --> F[Generate illustrations]
    E --> G[Render visual stages: map, steps or table]
    E --> H[Synthesize narration per segment]
    F --> I[Render MP4 with ffmpeg]
    G --> I
    H --> I
    I --> J[Store video, transcript and real cost]
```

| Step | Input | Output | Service or tool |
|------|-------|--------|-----------------|
| Extract text | Document in S3 | Plain text | pypdf on Lambda |
| Plan series | Text | Topics, count, durations | Mistral Large 3 on Bedrock |
| Write script | Topic | Structured script with narrative beats | Mistral Large 3, structured output |
| Verify quotes | Script and text | Accepted script, or one retry | Code on Lambda |
| Illustrations | Scene prompts of the anecdote and connection beats | One image per scene the narration needs, in S3 | Stable Image Core on Bedrock |
| Beat visuals | Map, steps or table JSON from the script | One image per reveal stage and per marked node or row | Graphviz on Lambda |
| Cards | Lines of the anecdote and connection beats, the opener and the closing | One full-frame card per stage of lines, and one for the opener and the closing | Graphviz on Lambda |
| Narration | Script segments | Audio in S3, duration per segment | Amazon Polly generative |
| Render | Keys of images and audio | MP4 | ffmpeg on a container-image Lambda |

Audio duration sets the timing: narration is synthesized one segment at a time, and each segment's length decides how long its image or map stage stays on screen.

- **Map stages.** A map's narration is split by sentences into one segment per stage, so each stage appears when its audio starts. The script does not tie a stage to specific words.
- **Zones.** Each beat is read in zones of at most 20 words, under 10 seconds even for a zone full of acronyms, and each zone has its own audio and shows something new. Short sentences share a zone, and a long one breaks at its commas.
- **Illustrations and cards.** The anecdote and connection beats work in groups of 3 zones, about 20 seconds: a new scene shows alone for one zone with a slow zoom, then a card shows its lines for the next two, revealed in stages without moving, as the steps of a beat visual are. Only the scenes the narration needs are drawn, and no text is drawn over an image. Before they are drawn, the script step rewrites those scenes in one call so they hold nothing written; it is the only step allowed to call the script model.

## Orchestration

- A Step Functions Standard workflow with an inline Map per scene, limited concurrency (about 5) and retries with backoff.
- Lambdas pass S3 keys between steps, never media, because state payloads are limited in size.
- Rendering uses a container-image Lambda, with up to 10 GB of memory and of `/tmp`, and a 15-minute limit.

## Web application

React with Vite, served from a private S3 bucket behind CloudFront. The browser polls progress every 5 seconds, and plays videos through S3 signed URLs. Pages live in the URL's hash, such as `#/videos/<id>`, so a reload needs no rewrite rule on the server. Polling stops after a minute of failures in a row, and a reload picks it up again. `VITE_API_URL` sets the API's address at build time.

The API is one Lambda behind a function URL, and every route needs the `x-access-code` header:

| Route | Does |
|-------|------|
| `POST /uploads` | Checks the file's name and size, and signs a post straight to S3 |
| `POST /generations` | Applies the daily cap and starts the workflow for an uploaded document |
| `GET /generations/{id}` | Status, current step, and the videos finished so far |
| `GET /videos` | Stored videos, newest first, with their cost |
| `GET /videos/{id}` | One video with its transcript, real cost and a signed URL |

A generation is named after its document, so starting one twice while it runs keeps one execution. A finished document gets 409, and generating it again means uploading it again.

## Deployment

Single-tenant CDK stack in TypeScript, deployed to `us-west-2`. All Lambdas share one container image and differ in their entry point.

| What | Where | Why |
|------|-------|-----|
| Workflow state | The Step Functions execution, holding only S3 keys | No store to run |
| Video metadata | `videos/<video id>/metadata.json` in the media bucket | One tenant and a handful of videos need no database. Move to DynamoDB if listing by prefix gets slow |
| Spend records | Empty objects at `costs/<owner>/<step>/<attempt>/<usd>` | Listing them gives the total in one call, and retries add to it instead of replacing it |

Steps running at once can read the same spend total, so the limit can be passed by a few cents. The code stops at 49 USD, and the 1 USD left covers the spikes, which spent before these records existed.

## Layout

```text
pipeline/           # Python Lambdas, managed with uv
  src/video_guide/  # One module per pipeline step
  tests/            # pytest, mirrors src/video_guide/
infra/              # CDK stack in TypeScript
web/                # React with Vite
  e2e/              # Playwright tests with video evidence
scripts/            # Evidence gate and its test
```

`pipeline/` is a Python project. `infra/` and `web/` form a pnpm workspace at the repository root.

## Design choices

| Choice | Why | Alternative rejected |
|--------|-----|---------------------|
| Graphviz for maps, steps and tables | About 0.06 s per stage and 50 MB, no browser, native 16:9, stable layout when hiding nodes | Mermaid: about 1.26 s per stage, 730 MB with a headless browser |
| Mistral Large 3 for scripts | Answered on this account, supports structured output, kept to the word target and verified its quotes in trials on 2026-11-04 | Claude Sonnet 5.5: account restriction returns 403. DeepSeek V3.2: 355 of 750 words, one quote not found |
| Images with zoom | Keeps a 5-minute video near the 1 USD target | Generative video: cost |
| Polly generative | AWS native, no endpoint to run | SageMaker speech models: endpoint cost |
| Function URL for the API | One Lambda, no new service, and the access code is checked in code anyway | API Gateway: throttling and usage plans this demo does not need |
| Secrets Manager for the access code | The stack generates the value, so nobody types it into a command. Costs about 0.40 USD a month | SSM SecureString: free, but CloudFormation cannot create one |
| pypdf | Text PDFs need no paid extraction | Textract: unnecessary cost, and OCR is out of scope |

The Graphviz figures come from a local test with 7 colored nodes. The render spike also ran Graphviz and ffmpeg on a container-image Lambda; its timings are in [PERFORMANCE.md](PERFORMANCE.md).
