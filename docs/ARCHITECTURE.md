# Architecture

An AWS Step Functions workflow turns an uploaded document into MP4 videos stored in a private S3 bucket, and a small web application starts generations and plays the results. **None of this exists yet.** It describes the agreed design, and milestones M1 to M3 of the [roadmap](roadmap.md) will build and correct it.

## Pipeline

```mermaid
flowchart TD
    A[Upload document to S3] --> X{Ingest: extension, any case}
    X -->|txt, md| T[IngestText: decode UTF-8]
    X -->|pdf| F[IngestPdf with pypdf]
    X -->|docx| W[IngestDocx: rejects, not supported yet]
    X -->|other| R[Fail: DocumentRejected]
    T --> B[Sanitize the text]
    F --> B
    W --> B
    B --> C[Plan series: topics, video count, durations]
    C --> V[[Videos: Map over video_ids, 2 at once]]
    V --> D[Script: generate, check in code, evaluate, rewrite]
    D --> H[Narrate: Polly per zone]
    D --> M[Map layout: Graphviz]
    H --> P[Assemble: render props and chunk ranges]
    M --> P
    P --> I[[Chunks: Map over chunks, 4 at once, Render with Remotion]]
    I --> J[Concat: join, add the narration, store video.mp4 and its fragment]
```

| Step | Input | Output | Service or tool |
|------|-------|--------|-----------------|
| Ingest, a Choice on the extension, one branch each | `uploads/<doc>/<file>` | Raw text at `documents/<doc>/raw.txt` | A UTF-8 decode, or pypdf, on Lambda |
| Sanitize | `documents/<doc>/raw.txt` | `documents/<doc>/text.txt` and the ingest fragment | Code on Lambda |
| Plan series | `documents/<doc>/text.txt` | `documents/<doc>/plan.json` and the plan fragment | Mistral Large 3 on Bedrock, then an evaluator call |
| Write script | `text.txt` and the video's entry in `plan.json`, by id | `videos/<id>/script.json` and the script fragment | Mistral Large 3, structured output, then an evaluator call; quotes, cards, names and terms checked in code |
| Narrate | `videos/<id>/script.json`, by key | `videos/<id>/audio/<zone>.mp3`, `timing.json` and the narrate fragment | Amazon Polly generative, 4 zones at once |
| Map layout (the `maps` handler) | `videos/<id>/script.json`, by key | `videos/<id>/layout.json` and the layout fragment | Graphviz on Lambda |
| Assemble (the `render_props` handler) | `script.json`, `timing.json` and `layout.json`, by key | `videos/<id>/render-props.json`, the assemble fragment and the chunk ranges | Code on Lambda, no Graphviz |
| Render, one chunk per invocation | The render props and a frame range | `videos/<id>/chunks/<index>.ts`, video only | Remotion and Chrome Headless Shell on a Node container-image Lambda |
| Concat | The chunks and the render props | `videos/<id>/video.mp4` and `meta/concat.json` | Remotion's `combineChunks` and its bundled ffmpeg, on the Render image |

For each video the workflow runs Script, then Narrate and Map layout as the two branches of one Parallel (`NarrateAndMaps`), then Assemble, a Map of Render over the chunk ranges (`Chunks`), and Concat. Map layout and Assemble are deployed as the states and handlers `Maps` and `RenderProps`, the names `replay.step_input` and the web app's progress labels know. Narrate and Map layout each return only their own keys; the Parallel's `ResultSelector` joins them into the one object Assemble reads: `video_id`, `script_key`, `timing_key` and `audio_prefix` from Narrate, `layout_key` from Map layout. The script already says what each beat shows, so the cards, scenes and maps do not depend on the narration; Assemble takes each frame's length from the recorded audio.

The Plan stage refuses an empty text or impossible limits with `StageError` before any model call. It plans, checks the plan in code (at least one video, each with a title and a summary; extra videos dropped and minutes clamped to the limits), and sends a plan that passes to an evaluator with the document. A failed check or the evaluator's remarks rerun the plan with that feedback, at most 2 reruns, so at most 3 plans and 3 evaluator calls; a plan that fails its checks is never evaluated. A check still failing after the last rerun fails the stage; open remarks do not: the last plan stands and the fragment keeps them. It stores `documents/<doc>/plan.json` with, per video, `video_id`, `title`, `summary`, `minutes`, `position` and `total`, then the plan fragment with `videos` and `evaluator` (`passed`, `rounds`, `remarks`). It returns `document_key`, `document_id`, `text_key`, `plan_key` and `video_ids`, nothing else. A Plan stage evaluator that fails a plan without remarks gives nothing to rerun on, so the plan stands with `passed` false and no remarks.

The Script stage reads its video from `plan.json` by id and the text by key, and refuses a replay id that cannot name its fragment before any model call. It runs one loop (`script.write_script`): it writes the script, runs the code checks, and sends a script that passes the blocking ones to an evaluator with the document. Every finding, the checks' and the evaluator's remarks together, goes in one feedback message (`script-feedback.md`), and the rewrite replaces only the parts the findings name (see Targeted rewrite). At most 2 rewrites, so at most 3 script calls and 3 evaluator calls; a script that fails a blocking check is never evaluated. The blocking checks are the script rules (see Code checks), every one a script breaks, a concept quote not in the document (`quote_not_found`) and a video with no quote (`quote_none`). A term said unexplained (`term_unexplained`) and the evaluator's remarks only ask for a rewrite, and never reject: turning clarity rules into rejections dropped the real bench from 9 of 10 to 3 of 10 on 2026-11-19. So the stage keeps the last script that passed the blocking checks, even when a later rewrite breaks one, and raises `ScriptRejected`, a `StageError` of the script stage, only when no script it wrote passed them. An evaluator or rewrite answer that does not match its schema keeps that script and is recorded (`evaluator_invalid`, `rewrite_invalid`). It stores `videos/<id>/script.json`, then the script fragment with `transcript`, `steps`, `evaluator` (`passed`, `rounds`, `remarks`) and `findings`, the rule and message of each code finding still open, and returns the per-video ids and keys with `script_key`, nothing else. A replay runs under `<id>-replay-<replay id>`, which `stage.meta_key` accepts, so its fragment lands beside its script.

Each per-video step takes `{document_key, document_id, text_key, plan_key, video_id, ...}`, the shape a Map over `video_ids` gives it, and reads the title, summary, minutes, position and total from `plan.json` with `stage.planned_video`, which raises `StageError` for an id the plan does not hold. A replay keeps the run's id in `replay_of` to read its plan entry; a run recorded before this change, whose state carries a `video` object, is refused.

Prompts live in `pipeline/prompts/<name>.md` and load with `prompts.load_prompt`; `prompts.fill` replaces only the named `{placeholders}`. The loader reads the `prompts/` directory beside `src/`, which the image copies to `/prompts/`. The Plan stage reads `plan.md`, `plan-feedback.md` and `plan-evaluator.md`. The Script stage reads `script.md`, which ends with one worked example of a two-cycle script, `script-feedback.md`, `script-evaluator.md`, and `script-opener.md` with `script-opener-series.md`, the hook rule and the sentence a video of a series adds to it. `script-findings.md` holds one `key: text` line per finding, what each feedback line asks after the facts the code writes; `prompts.load_keyed` reads it and fails on a missing key.

The Narrate stage reads only the script, by `script_key`. It refuses a script with no zone, or a zone with nothing to read, with `StageError` before any Polly call, and a replay id that cannot name its fragment. It synthesizes the zones (`render.narrated_zones`) with `narration.narrate_segment` on a thread pool of `config.NARRATE_WORKERS` workers, 4, sharing one Polly client, one S3 client and the step's `CostLedger`, whose records take a lock. The first zone that fails stops the stage: zones not started yet are dropped, those in flight finish and their spend is recorded, and the stage raises `StageError` naming the zone, chained to the original error. `ThrottlingException` and `SpendLimitExceeded` are raised as they are, so the workflow's retry rules still match them by name. It stores `videos/<id>/audio/<zone>.mp3` and `timing.json`, keyed in the script's order whatever order the workers finish in, so both are the same as one zone at a time; then the narrate fragment with `voice`, `zones` and `seconds`, the total length. It returns the per-video ids and keys with `script_key`, `timing_key` and `audio_prefix`, nothing else.

The Map layout stage (`steps.maps`) reads only the script, by `script_key`, and never the timing, so it can run beside Narrate. It refuses a replay id that cannot name its fragment before laying anything out. For each cycle whose concept shows a graph (`script.shows_map` and kind `graph`; steps and tables need no layout), it runs `maps.map_layout` on the concept's map with its quote as caption (`render.lay_out`), and stores every result once in `videos/<id>/layout.json`, an object keyed `c<cycle>-concept` (`c1-concept` for the first cycle), the prefix of that concept's zone keys. The same object always holds `chain`: the layout of the video's chain of concepts (see Render props), or `null` when there is none or its text would be smaller than 28 px. A video with no graph and no chain stores `{"chain": null}`. A graph Graphviz or the visual checks refuse raises `StageError` of the `layout` stage naming the cycle, chained to the `MapError`; a missing `dot` binary raises `FileNotFoundError` as it is, so a broken image never reads as a bad script. It then writes the layout fragment with `graphs`, the number of layouts stored, the chain's included, and returns the per-video ids and keys with `layout_key`, nothing else.

The Assemble stage (`steps.render_props`) reads `script_key`, `timing_key` and `layout_key` from the event, and `audio_prefix` when it is there. It never runs Graphviz: a graph shot takes its layout from `layout.json` by its concept's key, and one with no stored layout raises `StageError` of the `assemble` stage, as does a `layout.json` without its `chain` entry. A video longer than `config.MAX_VIDEO_FRAMES` (23,400 frames, 13 minutes; see `docs/PERFORMANCE.md`) raises `StageError` before anything for the render is written. It stores `videos/<id>/render-props.json`, then the assemble fragment with `frames`, `chunks` (their number) and `seconds`, and returns the per-video ids and keys with `render_props_key` and `chunks`: `[{index, from, to}]`, `to` inclusive, every frame covered once in order, each `config.CHUNK_FRAMES` (1,800) long but the last, which is what the Render handler takes as `chunk` and Concat's `combineChunks` needs. A replay runs it under the replay id, reading the run's script, timing, layout and audio.

Audio duration sets the timing: each zone's length decides how long its scene, card or map stage stays on screen.

- **Story shape.** Every video, single or in a series, opens with a hook: one Spanish line, a question or a surprising fact from the document, read first in one zone of at most 20 words. Then come short chained cycles, each a situation, a concept and a consequence, told to the viewer in the second person with no named character. The situation supposes something in plain words ("si enrollas un cable en un tubo..."); the concept gives it its name (`concept.name`) and explains it from the document; the consequence says what happens if it is left as it is. Each later situation mitigates or resolves the consequence before it, and the last consequence stays open for the call to action. A cycle reads in 10 to 20 seconds, 28 to 57 words at 170 words a minute, and up to 40 seconds, 113 words, when its concept is dense. The schema asks for between `ceil(W / 113)` and `W // 28` cycles, where W is the video's words less 80 for the opener and the closing: 4 to 15 cycles at 3 minutes, 6 to 21 at 4, 7 to 27 at 5, and 15 to 57 at 10. The closing is a summary of about 40 words naming the cycles' concepts, which `closing.concepts` lists, and the call to action, one sentence that answers the open consequence. The chain, each situation answering the consequence before it, is the evaluator's to judge; code checks only the shape. The prompt explains each acronym where the narration first says it, with its full name and that name's meaning in Spanish, and each English term with its Spanish meaning, taken from the document when it gives them. The script lists in `terms` every acronym and English term it says, and the checks find, in reading order through the beats, the sentence that first says each listed term or each all-capital acronym (except AWS, IA, PDF and USD, which the demo's audience knows) without a Spanish explanation: "es decir", "o sea", "significa" or "en español", or a run of words whose initials spell the acronym in any order (`terms.unexplained`). That finding never rejects a script, and one still open after the last rewrite is recorded in the fragment. The opener and the closing stay short, and the beats explain their terms.
- **Code checks.** Blocking: the word total within 30% of the target (`word_total`); an opener present, spoken and one zone; no blank narration or concept name; no text not meant to be read; each cycle's words within 28 to 113 (`cycle_length`); a valid map when the concept names 2 or more parts; a quote of at most 45 words, found in the document, and at least one quote in the video (`quote_none`); a spoken summary and call to action; summary concepts that name the cycles' concepts; and a call to action of one sentence in one zone. The cycle count outside the schema's range fails the answer's schema.
- **Targeted rewrite.** Each finding names the parts its rewrite replaces: a rule broken inside one beat its beat, a cycle's length or a blank beat the whole cycle, a quote not in the document that quote alone, an unexplained term its beat, an evaluator remark the beat, the opener or the closing it names. A rule of the whole script, or a remark that names no part, asks for the whole script. The feedback message lists every finding and the parts to rewrite, and the step keeps every other part of the answer before it; a rewrite with another number of cycles is taken whole. When the spliced script still breaks a blocking rule, the whole rewrite is checked instead, and when neither passes, the longer one is the answer the next rewrite starts from: the real model's rewrites stopped under the word floor in 4 of 10 bench runs on 2026-11-19.
- **Schema fields.** A sentence that opens with a schema field name, such as `consequence:`, is removed from the narration; the real model wrote one between two sentences in 2 bench runs. A field name inside a sentence is still rejected, since removing it would leave half a sentence.
- **Spoken text.** `narration.spoken` removes emphasis marks and passages in another language from every narration the model writes, every rewrite included, since each answer is cleaned before its checks; a run on 2026-11-19 read `**` aloud because the quote retry of the time skipped it.
- **Anchors.** Every map node and table row carries an anchor, a short phrase the concept's narration reads as it names that part, and every summary concept is anchored at the first place the summary says it. The script step aligns each anchor to the narration and never rejects a script for its anchors. A map's stages follow the reading order; a step or row keeps its order. The step also cuts a map to what its kind shows: at most 6 steps or table rows, one cell per column.
- **Map stages.** Each anchor opens a zone at the start of the clause that reads it, so a part appears with that clause, never in an earlier one. A stage shows once every part of it and of the stages before it is named; until the first part is named the map shows only its caption (stage 0). Zones left after the last stage mark the parts in turn.
- **Zones.** Each beat is read in zones of at most 20 words, under 10 seconds even for a zone full of acronyms, and each zone has its own audio and shows something new. A zone also starts at each anchor, moved back to the start of its clause (after the last `.`, `!`, `?`, `…`, `,`, `;` or `:`): each zone is its own audio, so a cut mid-clause paused the voice mid-phrase, as in the run of 2026-11-19. Between anchors, short sentences share a zone, and a long one breaks at its commas; only a clause over 20 words still breaks between words. Polly's generative voice gives no word timing, so a zone's start is the only point the video can sync to.
- **What each beat shows.** The opener reads over a statement card of its own text. A situation shows its vector scene for all its zones. A concept that names 2 or more parts shows its map, steps or table, with its quote as caption; any other concept shows a hierarchy card of its name (at most 8 words) and its `point` when that fits in 15 words, and its quote, when it has one and the concept reads in 2 or more zones, on a quote card over its last zone. A consequence shows its `statement`, one sentence cut to 14 words. The summary shows a hierarchy card listing up to 6 of its concepts, each from the zone its anchor opens, and the call to action a statement card of its own. Every card is built in code, so it fits its template, and the order of beats keeps two cards in a row from sharing one. Every text on screen uses Atkinson Hyperlegible, installed in the Lambda image. The script step is the only step allowed to call the script model.
- **Vector scenes.** Every scene shows the same neutral figure at the desk, the female character, since the script names no one. Each situation's scene picks a mood, an optional companion (the robot, or the other human as a teammate) and one panel of five kinds, filled within word limits (`scenes.py`). Code checks every scene in the script step: an unknown mood or companion becomes neutral or none, and a panel that breaks its kind becomes a task list of the situation's first sentence. `plan_segments` resolves the characters, and the render props carry each situation as a `scene` shot that `video/src/scenes.tsx` draws.

### Ingest

Each extension has its own handler in `handlers/steps.py`, and each reads the upload by its key and returns only keys and ids:

| Handler | Reads | Writes | Returns | Rejects |
|---------|-------|--------|---------|---------|
| `ingest_text` (`.txt`, `.md`) | `uploads/<doc>/<file>` | `documents/<doc>/raw.txt` | `document_key`, `document_id`, `raw_key` | Over the size limit, not UTF-8, empty |
| `ingest_pdf` | `uploads/<doc>/<file>` | `documents/<doc>/raw.txt` | the same | Over the size or page limit, encrypted, unreadable, no text layer |
| `ingest_docx` | nothing | nothing | raises `DocumentRejected` | Every Word file, until a docx branch is built |
| `sanitize` | `raw_key` | `documents/<doc>/text.txt`, `documents/<doc>/meta/ingest.json` | `document_key`, `document_id`, `text_key` | Empty once sanitized, over the character limit |

Sanitize (`extract.sanitize_text`) applies, in this order: `\r\n` and `\r` become `\n`; Unicode NFC; control characters other than tab and newline are removed; spaces that end a line are removed; 3 or more newlines in a row become 2. It changes nothing else: no case, punctuation, quote marks, hyphenation or spaces inside a line, so a quote found in the raw text is still found in the sanitized text. These rules await the owner's confirmation. The ingest fragment holds `source_document`, `extension` and `characters`. The workflow's `Ingest` Choice branches on the lowercased extension of `$.document_key`, so `NOTES.MD` is Markdown as `extract.extension_of` reads it, and sends any other extension to a Fail state with the error `DocumentRejected` and the cause `{"errorMessage": "Upload a PDF, TXT or MD file."}`, which the API shows. The upload API accepts only PDF, TXT and MD, so the docx branch is unreachable until it accepts docx.

## Orchestration

- A Step Functions Standard workflow, `VideoGuide-Workflow`, with a 2-hour limit: `Ingest` (Choice) → `IngestText`, `IngestPdf` or `IngestDocx` → `Sanitize` → `Plan` → `Videos`, an inline Map over `$.video_ids`, 2 videos at once. Each video runs `Script` → `NarrateAndMaps` (Parallel: `Narrate`, `Maps`) → `RenderProps` → `Chunks`, an inline Map over `$.chunks`, 4 renders at once → `Concat`. The concurrency numbers and why are in [PERFORMANCE.md](PERFORMANCE.md#workflow-concurrency).
- The state holds only ids, keys and chunk ranges, never the plan, a script or the document's text. `Videos` gives each video `document_key`, `document_id`, `text_key`, `plan_key` and its `video_id`; `Chunks` gives each render `{video_id, render_props_key, chunk: {index, from, to}}`; `Concat` takes `video_id`, `render_props_key` and the same `chunks`. Both Maps discard their results (`ResultPath: null`): a video's record is its fragments in S3, so the execution's output is the plan's ids. `infra/test/workflow-state.test.ts` holds every path of the definition to that list.
- Only the `Ingest` Choice is JSONata, because JSONPath string matching is case-sensitive; every other state is JSONPath.
- Every task stops at once, with no retry, on `SpendLimitExceeded`, `DocumentRejected`, `StageError` and `ChunkMissing`, which a retry cannot fix; Lambda reports a Python exception by its class name and a Node one by its `error.name`. `ThrottlingException` waits longer (30 s, 4 attempts, full jitter), and anything else retries 3 times from 5 s.
- The Render step does not retry when its Lambda times out (`Sandbox.Timedout`, per the Step Functions [error names](https://docs.aws.amazon.com/step-functions/latest/dg/concepts-error-handling.html)): a second attempt on the same input times out again and pays twice. Its other failures keep their retries.
- Render runs on a container-image Lambda with 3008 MB of memory (this account's cap), 4 GB of `/tmp` and a 15-minute limit. Concat runs on the same image with `video/lambda/concat.handler`, 1024 MB, 2 GB of `/tmp` and 5 minutes. Each Lambda has its own log group, kept a week.

## Web application

React with Vite, served from a private S3 bucket behind CloudFront. The browser polls progress every 5 seconds, and plays videos through S3 signed URLs. Pages live in the URL's hash, such as `#/videos/<id>`, so a reload needs no rewrite rule on the server. Polling stops after a minute of failures in a row, and a reload picks it up again. `VITE_API_URL` sets the API's address at build time, so `scripts/deploy-web.sh` builds the app after the stack deploys, with the stack's `ApiUrl`, and uploads it to the `SiteBucket`. `index.html` is never cached, and the built files, whose names carry a hash, are cached for a year, so no invalidation is needed.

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

Single-tenant CDK stack in TypeScript, deployed to `us-west-2`. The Python Lambdas share one container image and differ in their entry point. The Render and Concat Lambdas share their own Node image, built from `video/Dockerfile` with the repository root as context, which `.dockerignore` narrows to the workspace manifests and `video/`.

| What | Where | Why |
|------|-------|-----|
| Workflow state | The Step Functions execution, holding only S3 keys | No store to run |
| Video metadata | One fragment per stage at `videos/<video id>/meta/<stage>.json` or `documents/<document id>/meta/<stage>.json`; videos made before the stages, the legacy `videos/<video id>/metadata.json`, which nothing writes any more | One tenant and a handful of videos need no database. Move to DynamoDB if listing by prefix gets slow |
| Spend records | Empty objects at `costs/<owner>/<step>/<attempt>/<usd>` | Listing them gives the total in one call, and retries add to it instead of replacing it |

The Script fragment also holds `steps`: for the plan, script and narrate steps, the model or voice, its parameters and a SHA-256 hash of the step's prompt templates (`step_config.py`); for the plan, that hash covers its three prompt files. The hash names a configuration and holds no document text, so two runs can be compared step by step.

### Stage contract and metadata fragments

Every stage reads its inputs by key, fails early with `StageError(stage, reason)` before any paid call, and, once its artifact is stored, writes its own fragment with `stage.write_meta(s3, owner_id, stage, data)`: `{"stage", "status": "done", "written_at", "data"}`. A video id (`<document id>-<position>`) puts it under `videos/`, a document id under `documents/`. The stage name and the owner id become part of the key, so `write_meta` refuses anything but `[a-z][a-z_]*` and `<id>` or `<id>-<n>`. A stage never writes another stage's fragment, and S3 has no patch, so the API merges them on read. The S3 helpers every handler uses (`bucket`, `read`, `read_json`, `write_json`, `recorded_usd`) live in the same module, `stage.py`.

The API lists a video once `videos/<id>/meta/concat.json` exists, and builds the same record the legacy `metadata.json` holds from these fields:

| Field the API returns | Owner | Where it is read |
|-----------------------|-------|------------------|
| `source_document`, shown as `document_name` | Ingest | `documents/<doc>/meta/ingest.json`, `data.source_document` |
| `title`, `position`, `total` | Plan | `documents/<doc>/meta/plan.json`, the entry of `data.videos` whose `video_id` matches; one fragment per document, since one plan serves the whole series |
| `document_id` | Plan | The owner of that fragment: the video id without its `-<position>` |
| `transcript` (and `steps`, which the API does not return) | Script | `videos/<id>/meta/script.json`, `data.transcript` and `data.steps` |
| `video_key`, `duration_seconds` | Concat | `videos/<id>/meta/concat.json`, `data`; `video_key` must be `videos/<id>/video.mp4` |
| `created_at` | Concat | That fragment's own `written_at` |
| `cost_usd` | The API, on read | The video's `costs/<id>/` records plus its share of `costs/<doc>/`, added on read because Concat's cost record is written after its fragment |

Fragments are untrusted data: a missing, unreadable or malformed one, a field of the wrong type, or a `video_key` outside the video's own prefix leaves that video out of the listing (or falls back to its legacy file) and never breaks the others. A video with only the legacy `metadata.json` lists as before; with both, the fragments win. The workflow has no Store metadata step: every field above is written by the stage that owns it. To read fragments, the API role holds `s3:GetObject` on `videos/*/meta/*.json` and `documents/*/meta/*.json`, and `s3:ListBucket` with the prefix `costs/*`.

Steps running at once can read the same spend total, so the limit can be passed by a few cents. The code stops at 49 USD, and the 1 USD left covers the spikes, which spent before these records existed.

## Layout

```text
pipeline/           # Python Lambdas, managed with uv
  src/video_guide/  # One module per pipeline step
  tests/            # pytest, mirrors src/video_guide/
infra/              # CDK stack in TypeScript
web/                # React with Vite
video/              # Remotion compositions in React, drawn from render props
  e2e/              # Playwright tests with video evidence
scripts/            # Evidence gate and its test
```

`pipeline/` is a Python project. `infra/`, `web/` and `video/` form a pnpm workspace at the repository root.

### Render props

The Remotion migration (contract revision 11) splits the render at one seam. `pipeline/src/video_guide/render_props.py` turns the planned segments and their recorded durations into a JSON of frames at 30 fps: every shot with its start and length, every card part with its reveal frame, and the narration audio in order. It takes the stored layouts and draws no image: the `image` shot and the `visuals` state key are gone from `pipeline/`, while `ImageShot` stays in `video/src/props.ts` for the two old `image` shots of `video/fixtures/anecdote.props.json`, which `check:fixture` renders. `video/` only draws those props, with the six card templates as presentational React components that take the frame as a prop, so tests render them to markup at any frame. Assets are bundle files or URLs. The Assemble step stores the props at `videos/<id>/render-props.json`, and the Render Lambda (`video/lambda/render.mjs`) draws one chunk per invocation. Its event carries `video_id`, `render_props_key` and `chunk` `{index, from, to}`, with `to` inclusive as in Remotion's `frameRange`; it returns the event plus `chunk_key` and nothing else. It copies the bundle to `/tmp`, downloads only the images its frames show (a shot stays 12 frames past its end, under the next one's fade) and no audio, renders that range with `@remotion/renderer` as `h264-ts`, muted, with `compositionStart` 0 and the props' audio slots removed (Remotion fetches every `<Audio>` it mounts, even muted; the frames are the same), and stores `videos/<id>/chunks/<index>.ts` as `video/mp2t`. Each chunk checks the spend limit first, cancels itself 30 seconds before the Lambda timeout and records its own cost, even when it fails. Every chunk renders with the same options and length, except the last, so Concat can join them with Remotion's `combineChunks` without re-encoding and add the narration once (`docs/PERFORMANCE.md`, `pnpm --filter video run check:chunks`). The image bakes in the bundle and the Chrome Headless Shell that Remotion pins, both made by `video/lambda/build.mjs` while the image builds, so a render downloads nothing. The ffmpeg render is gone from `pipeline/`.

Each concept that names 2 or more parts is one `map` shot. It carries the script's visual as data, its quote as caption, the frame each node or table row shows from, and the parts marked in turn once all are shown. These frames are the starts of the zones the parts' anchors open, the same zones `plan_segments` plans. For a graph, the Map layout stage's `maps.map_layout` runs `dot -Tjson` on the map's DOT, every node shown and its caption below, and scales it to the frame, so node boxes, label lines, edge curves and the caption keep Graphviz's positions and text sizes. Steps and tables need no layout engine: `video/src/maps.tsx` draws them as flex boxes and an HTML table, with text of 32 px or more. React animates what Graphviz placed: nodes fade in, edges draw once both ends show, and a marked node or row lights up.

The map of the video's concepts grows cycle by cycle, built in code from the script (`render.chain_map`): one graph whose nodes are the cycles' `concept.name`, in order, each chained to the next. A concept with no map of its own shows that graph instead of its concept card, as an ordinary `map` shot with no caption and no marks: the earlier concepts' nodes reveal at frame -30, so they and their edges are already drawn when the shot starts; its own node reveals at 0, as its narration starts; later ones reveal at the shot's length, so they never show in it. Its quote, if it has one, still shows on a card on its last zone. A concept with its own map, steps or table keeps it. The chain needs 2 or more cycles and one concept without a map; and the whole video keeps its concept cards when the laid-out chain's smallest text is under 28 px (`maps.MIN_TEXT_PX`), the floor the map tests hold every label to. That floor is the limit on its length: the 9 concepts of the recorded script lay out at 28.8 px, and a tenth at 26.0 px. `video/fixtures/chain.props.json` holds one such shot, which `video/tests/maps.test.tsx` draws.

Concat (`video/lambda/concat.mjs`) receives `video_id`, `render_props_key` and the chunk ranges. It refuses with `ChunkMissing`, before any join, when a chunk is not stored. It joins the chunks in index order without re-encoding, mixes the narration slots once into one AAC track, stores `videos/<id>/video.mp4`, then writes `meta/concat.json`, which makes the API list the video. It records its cost under `concat`, even on failure.

## Design choices

| Choice | Why | Alternative rejected |
|--------|-----|---------------------|
| Graphviz to lay out maps, React to draw them | Graphviz takes about 0.06 s and 50 MB, needs no browser and keeps the layout stable when hiding nodes; React animates the positions it computes | Mermaid: about 1.26 s per stage, 730 MB with a headless browser. A JavaScript layout library: a new dependency for what Graphviz already solves |
| Mistral Large 3 for scripts | Answered on this account, supports structured output, kept to the word target and verified its quotes in trials on 2026-11-04 | Claude Sonnet 5.5: account restriction returns 403. DeepSeek V3.2: 355 of 750 words, one quote not found |
| Images with zoom | Keeps a 5-minute video near the 1 USD target | Generative video: cost |
| Polly generative | AWS native, no endpoint to run | SageMaker speech models: endpoint cost |
| Function URL for the API | One Lambda, no new service, and the access code is checked in code anyway | API Gateway: throttling and usage plans this demo does not need |
| Secrets Manager for the access code | The stack generates the value, so nobody types it into a command. Costs about 0.40 USD a month | SSM SecureString: free, but CloudFormation cannot create one |
| pypdf | Text PDFs need no paid extraction | Textract: unnecessary cost, and OCR is out of scope |
| Remotion for the render, in our own Lambda | Animated cards and smooth motion in React, from one props JSON; the Lambda stays in CDK with the current IAM and permissions boundary, and private outputs | Remotion Lambda: faster through many parallel functions, but deployed outside CDK, public renders by default, and more Lambda concurrency than a new account has. Switching later only changes the caller |
| The AWS Node 24 base image on x86_64 for the Render Lambda | The runtime client and the AWS SDK come with it, and the image builds natively on the owner's x86 machine. Remotion 4.0.529 downloads its own Amazon Linux 2023 build of Chrome Headless Shell, and its compositor needs glibc 2.31, below the 2.34 there | Debian with the runtime interface client: a native build step and an SDK to pin. ARM64: also supported by Remotion, but needs emulation to build here. Both are one line in the stack and the Dockerfile if x86 fails on Lambda |
| A plain loop for the script step | The bench shows the rejections come from the schema and the rewrite, which a few lines fix and the bench measures | LangGraph subgraph: new dependencies in the Lambda image, cost hooks to rewire, and no rejection it would fix; revisited after the demo |

The Graphviz figures come from a local test with 7 colored nodes. The render spike also ran Graphviz and ffmpeg on a container-image Lambda; its timings are in [PERFORMANCE.md](PERFORMANCE.md).

### Decision: no LangGraph in the script step for the MVP

Decided by the owner on 2026-11-13, earlier than the planned November 17, once the bench report was in.

- **Evidence.** The script bench ran the step alone 10 times at 4 minutes. Only 1 script passed. The first answer broke the word total in 6 runs and the moment count in 3, and the one rewrite fixed almost none. No run failed on quality or on quotes, the problems a critic or a quote check would solve. The figures are in [PERFORMANCE.md](PERFORMANCE.md).
- **Cause.** Each moment holds about 21 words, so the word total follows the number of moments. The schema caps the moments of a beat but sets no minimum, so the model can write too few. The rewrite asks for the whole script again and repeats the same bias.
- **Decision.** Keep the write, check and rewrite loop in `script.py`. Give the schema a minimum of moments per beat, and make the rewrite ask only the short beats for more words. Measure both with the bench before the code freeze on November 20.
- **Why not LangGraph now.** It would add LangGraph and LangChain packages to the Lambda image, need the cost ledger wired to its callbacks, and take 2 to 3 days of the last week before the freeze. Its nodes would call the same model with the same schema, so it would not fix the cause.
- **How to reverse.** After the demo, LangGraph becomes the first product iteration once the step needs real branches: a quality critic, a check of quotes against the document, several documents, or a person approving in between. It goes in when the bench shows it raises the acceptance rate.
