# Architecture

An AWS Step Functions workflow turns an uploaded document into MP4 videos stored in a private S3 bucket, and a small web application starts generations and plays the results. **None of this exists yet.** It describes the agreed design, and milestones M1 to M3 of the [roadmap](roadmap.md) will build and correct it.

## Pipeline

```mermaid
flowchart TD
    A[Upload document to S3] --> B[Extract text with pypdf]
    B --> C[Plan series: topics, video count, durations]
    C --> D[Write script for each video]
    D --> E[Verify literal quotes, numbers and quotes on cards in code]
    E --> H[Synthesize narration per zone]
    H --> F[Generate the illustrations the timed plan shows]
    F --> G[Render cards and visual stages: map, steps or table]
    G --> I[Render MP4 with ffmpeg]
    I --> J[Store video, transcript and real cost]
```

| Step | Input | Output | Service or tool |
|------|-------|--------|-----------------|
| Extract text | Document in S3 | Plain text | pypdf on Lambda |
| Plan series | Text | Topics, count, durations | Mistral Large 3 on Bedrock |
| Write script | Topic | Structured script with narrative beats | Mistral Large 3, structured output |
| Verify quotes | Script and text | Accepted script, or one retry; cards checked against their templates and the text | Code on Lambda |
| Narration | Script zones | Audio in S3, duration per zone | Amazon Polly generative |
| Illustrations | Scene prompts of the anecdote and connection beats, and the timing | One image per scene the timed plan shows, in S3 | Stable Image Core on Bedrock |
| Beat visuals | Map, steps or table JSON from the script | One image per reveal stage and per marked node or row | Graphviz on Lambda |
| Cards | Cards of the anecdote and connection beats, the opener and the closing, and the timing | One full-frame image per reveal step of each card the timed plan shows | Graphviz on Lambda |
| Render | Keys of images and audio, and the timing | MP4 | ffmpeg on a container-image Lambda |

The workflow runs Script, Narrate, Illustrate, Maps and Render in that order. Narration only needs each zone's text, so it is recorded first, and the later steps plan the screen from its real durations.

Audio duration sets the timing: narration is synthesized one zone at a time, and each zone's length decides how long its image, card or map stage stays on screen.

- **Map stages.** A map's narration is split by sentences into one segment per stage, so each stage appears when its audio starts. The script does not tie a stage to specific words.
- **Zones.** Each beat is read in zones of at most 20 words, under 10 seconds even for a zone full of acronyms, and each zone has its own audio and shows something new. Short sentences share a zone, and a long one breaks at its commas.
- **Frames.** The anecdote and connection beats change the full frame every 7 to 10 seconds of real narration. Their zones are split, in order and never inside one, into frames that keep as much of the narration as possible inside that window; real zones last up to 7.5 seconds, so some frames fall a little outside it.
- **Illustrations and cards.** A scene opens each of those beats with a slow zoom, then cards follow, and a new scene comes after every 2 cards. A sections card shows one more section per frame and finishes its sections before the next scene. The other parts of a card, a hierarchy's bullets or a comparison's second number, reveal over the zones of its one frame without moving, as the steps of a beat visual do. When the cards run out a frame shows the next scene, and when the scenes run out too, it holds the frame before it. Cards past the beat's frames are not shown, and no text is drawn over an image. Only the scenes the plan shows are drawn. The script step rewrites every scene prompt in one call so they hold nothing written, because which scenes show is known only once the narration is recorded; it is the only step allowed to call the script model.
- **Card templates.** The script model picks one of six templates per card and fills its fields: statement, hierarchy (title, subtitle, text, bullets), sections, number, comparison of two numbers, and quote. Code checks each card in the script step: a card that breaks its template becomes a statement, a number or quote not found verbatim in the document drops its card, and two cards in a row never share a template. The opener and the closing are statement cards. Every text on screen, cards and beat visuals, uses Atkinson Hyperlegible, installed in the Lambda image.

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
