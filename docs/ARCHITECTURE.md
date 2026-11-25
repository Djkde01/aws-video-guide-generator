# Architecture

An AWS Step Functions workflow turns an uploaded document into MP4 videos stored in a private S3 bucket, and a small web application starts generations and plays the results. **None of this exists yet.** It describes the agreed design, and milestones M1 to M3 of the [roadmap](roadmap.md) will build and correct it.

## Pipeline

```mermaid
flowchart TD
    A[Upload document to S3] --> X{Extension}
    X -->|txt, md| T[Ingest text: decode UTF-8]
    X -->|pdf| F[Ingest PDF with pypdf]
    X -->|docx| W[Reject: not supported yet]
    T --> B[Sanitize the text]
    F --> B
    B --> C[Plan series: topics, video count, durations]
    C --> D[Write script for each video]
    D --> E[Verify literal quotes, numbers and quotes on cards in code]
    E --> H[Synthesize narration per zone]
    H --> P[Plan the render props in frames]
    P --> I[Render MP4 with Remotion]
    I --> J[Store video, transcript and real cost]
```

| Step | Input | Output | Service or tool |
|------|-------|--------|-----------------|
| Ingest, one branch per extension | `uploads/<doc>/<file>` | Raw text at `documents/<doc>/raw.txt` | A UTF-8 decode, or pypdf, on Lambda |
| Sanitize | `documents/<doc>/raw.txt` | `documents/<doc>/text.txt` and the ingest fragment | Code on Lambda |
| Plan series | `documents/<doc>/text.txt` | `documents/<doc>/plan.json` and the plan fragment | Mistral Large 3 on Bedrock, then an evaluator call |
| Write script | Topic | Structured script with narrative beats | Mistral Large 3, structured output |
| Verify quotes | Script and text | Accepted script, or one retry; cards checked against their templates and the text | Code on Lambda |
| Narration | Script zones | Audio in S3, duration per zone | Amazon Polly generative |
| Render props | Script, timing and the audio keys | `videos/<id>/render-props.json`, with each concept map laid out | Code and Graphviz on Lambda |
| Render, one chunk per invocation | The render props and a frame range | `videos/<id>/chunks/<index>.ts`, video only | Remotion and Chrome Headless Shell on a Node container-image Lambda |
| Concat | The chunks and the render props | `videos/<id>/video.mp4` and `meta/concat.json` | Remotion's `combineChunks` and its bundled ffmpeg, on the Render image |

The workflow runs Script, Narrate, Maps, RenderProps and Render in that order. Maps draws nothing any more: it passes an empty `visuals` to RenderProps until the workflow drops it. The script already says what each moment shows, so the cards, scenes and maps do not depend on the narration; Render takes each frame's length from the recorded audio.

The Plan stage refuses an empty text or impossible limits with `StageError` before any model call. It plans, checks the plan in code (at least one video, each with a title and a summary; extra videos dropped and minutes clamped to the limits), and sends a plan that passes to an evaluator with the document. A failed check or the evaluator's remarks rerun the plan with that feedback, at most 2 reruns, so at most 3 plans and 3 evaluator calls; a plan that fails its checks is never evaluated. A check still failing after the last rerun fails the stage; open remarks do not: the last plan stands and the fragment keeps them. It stores `documents/<doc>/plan.json` with, per video, `video_id`, `title`, `summary`, `minutes`, `position` and `total`, then the plan fragment with `videos` and `evaluator` (`passed`, `rounds`, `remarks`). It returns `document_key`, `document_id`, `text_key`, `plan_key` and `video_ids`, nothing else. A Plan stage evaluator that fails a plan without remarks gives nothing to rerun on, so the plan stands with `passed` false and no remarks.

Each per-video step takes `{document_key, document_id, text_key, plan_key, video_id, ...}`, the shape a Map over `video_ids` gives it, and reads the title, summary, minutes, position and total from `plan.json` with `stage.planned_video`, which raises `StageError` for an id the plan does not hold. A replay keeps the run's id in `replay_of` to read its plan entry; a run recorded before this change, whose state carries a `video` object, is refused.

Prompts live in `pipeline/prompts/<name>.md` and load with `prompts.load_prompt`; `prompts.fill` replaces only the named `{placeholders}`. The loader reads the `prompts/` directory beside `src/`, which the image copies to `/prompts/`. The Plan stage reads `plan.md`, `plan-feedback.md` and `plan-evaluator.md`; the other steps' prompts still live in their modules.

Audio duration sets the timing: narration is synthesized one zone at a time, and each zone's length decides how long its scene, card or map stage stays on screen.

- **Story shape.** Every video, single or in a series, opens with a hook: one Spanish line, a question or a surprising fact from the document, read first in one zone of at most 20 words, about 7 seconds at 170 words a minute. The anecdote has a conflict with stakes that the concept resolves. The connection is its payoff, in half the anecdote's words, and returns to at most 2 of its moments. Each beat has its own word target, an equal split weighted 1, 1.25, 0.5 and 1.25 for anecdote, concept, connection and expansion, so the total and the duration stay the same; the prompt, the moment counts and the short-beat rewrite all use each beat's own target. The script step rejects a connection that shares more than 3 distinct five-word sequences with its cycle's anecdote (compared lowercased, without punctuation) and asks the model once to pay off the conflict instead, quoting the connection's runs of words that repeat the anecdote so the rewrite says them differently (rule `connection_retells`; told only a count, the real model retold again in 3 of 5 runs on 2026-11-19). The anecdote stops at its conflict, unresolved, so the connection is the only beat that tells how it ends. The prompt names the protagonist in the anecdote's first moment and then at most once every 3 moments, as the owner's run of 2026-11-19 named her in 9 of 11; and it explains each acronym where the narration first says it, with its full name and that name's meaning in Spanish, and each English term with its Spanish meaning, taken from the document when it gives them. The model still named her in 5 to 9 of 11 anecdote moments in 6 captured runs, so after the quotes the script step finds each anecdote or connection moment that says the script's `name` fewer than 3 moments after the last kept mention, and asks the model once to rewrite those moments without it (`names.py`). A rewrite that still says the name, drops a card anchor or changes the moment's length by over 30% is not used, and an invalid answer keeps the narration as written: a rejecting rule would fail most scripts, and a name dropped in code could leave unclear who acts. The real run of 2026-11-19 still said "el registro del DWP" and "gate runner" unexplained, so the script lists in `terms` every acronym and English term it says, and after the name rewrite the script step finds, in reading order through the beats, the sentence that first says each listed term or each all-capital acronym (except AWS, IA, PDF and USD, which the demo's audience knows) without a Spanish explanation: "es decir", "o sea", "significa" or "en español", or a run of words whose initials spell the acronym in any order. It asks the model once to rewrite those sentences, with the document's own lines about each term, keeping the anchors they read (`terms.py`). A rewrite that leaves a term unexplained, drops a card or map anchor, or changes its moment's length by over 30% is not used, and an invalid answer keeps the narration as written. The opener and the closing are not checked: they stay short, and the beats explain their terms.
- **Targeted rewrite.** A rule broken inside one beat asks the rewrite for that beat only, and keeps every other beat of the first answer; a connection that retells takes its anecdote from the rewrite too. A beat under half its asked words is lengthened in the same rewrite. A rule that rejected a concept or expansion under 40% of its asked words dropped the bench to 0 of 10 on 2026-11-19 and was removed: a short map beat now shows fewer parts instead. When the spliced script still breaks a rule, the whole rewrite is checked instead. A rewrite that leaves the script short, but longer than before, gets one more rewrite asking for words, so a script takes at most 3 calls; the real model's rewrites added 50 to 90 words and stopped under the word floor in 4 of 10 bench runs on 2026-11-19. Asked for the whole script again, the real model cut it from 483 to 456 words, under the word target.
- **Schema fields.** A sentence that opens with a schema field name, such as `anecdote_callback:`, is removed from the narration; the real model wrote one between two sentences in 2 bench runs. A field name inside a sentence is still rejected, since removing it would leave half a sentence.
- **Spoken text.** `narration.spoken` removes emphasis marks and passages in another language from every narration the model writes, the quote retry's rewritten concept included; a run on 2026-11-19 read `**` aloud because that rewrite skipped it.

- **Anchors.** Every map node and table row is timed by the concept or expansion moment that names it: each moment of a map beat carries `part`, the node's label or the row's first cell, compared without case, spacing or punctuation, and the script step anchors that part at a short phrase read first in the first moment naming it. The model writes no anchor for a map part: asked for one, it named few parts aloud (the real run of 2026-11-19 read 36 words over a 7-part map). Every card bullet still carries an anchor, a short phrase copied verbatim from its moment's narration. The script step never rejects a script for its anchors. A map shows only the parts its moments name, so the screen follows the voice; with fewer than 2 named, or too few reveals left for its narration, it keeps them all, and a part no moment names becomes a short phrase read between its neighbors, spread evenly when several follow one another. A map's stages follow the reading order; a step or bullet keeps its order. The step also cuts a map to what its kind shows: at most 6 steps or table rows, one cell per column. When a concept's quote is not in the document, its retry asks for a new quote only, so the moments that time the map stay as written.
- **Map stages.** Each anchor opens a zone at the start of the clause that reads it, so a part appears with that clause, never in an earlier one. A stage shows once every part of it and of the stages before it is named; until the first part is named the map shows only its caption (stage 0). Zones left after the last stage mark the parts in turn.
- **Zones.** Each beat is read in zones of at most 20 words, under 10 seconds even for a zone full of acronyms, and each zone has its own audio and shows something new. A zone also starts at each anchor, moved back to the start of its clause (after the last `.`, `!`, `?`, `…`, `,`, `;` or `:`): each zone is its own audio, so a cut mid-clause paused the voice mid-phrase, as in "Ella intenta correr [pause] pruebas manualmente" in the run of 2026-11-19. Between anchors, short sentences share a zone, and a long one breaks at its commas; only a clause over 20 words still breaks between words. Polly's generative voice gives no word timing, so a zone's start is the only point the video can sync to.
- **Moments.** Every beat is written as moments. A concept or expansion moment is the map part it introduces, or none, and about 20 to 25 words read while that part shows; the schema asks a map beat for at least one moment under its target's count and sets no maximum, the same minimum that keeps the anecdote near its words. The anecdote and connection moments are one or two sentences of about 18 to 25 words, the card that restates them and the vector scene that shows them. A beat reads its moments' narrations in order, and each moment is one full frame, held for the real audio of its zones. Each moment is split into zones on its own, so a moment over 20 words spans two zones and no zone crosses two frames.
- **Illustrations and cards.** The first moment of each of those beats and every 3rd after it shows its vector scene; the others hold their card still. A hierarchy's bullets each show from the zone their anchor opens. A card's other parts, a section or a comparison's second number, reveal across the zones of its moment without moving. A moment whose card cannot be shown shows its own scene. The script step stores only the cards shown, so the stored script says which moments show their scene. It is the only step allowed to call the script model.
- **Vector scenes.** The script names the video's human protagonist once, female or male, and each moment's scene picks a mood, an optional companion (the robot, or the other human as a teammate) and one panel of five kinds, filled within word limits (`scenes.py`). Code checks every scene in the script step: an unknown mood or companion becomes neutral or none, and a panel that breaks its kind becomes a task list restating its moment, its card's headline or its first sentence. `plan_segments` resolves the characters, and the render props carry each scene moment as a `scene` shot that `video/src/scenes.tsx` draws; a script stored before scenes plans with that fallback.
- **Card templates.** The script model picks one of six templates per card and fills its fields: statement, hierarchy (title, subtitle, text, bullets), sections, number, comparison of two numbers, and quote. Code checks each card in the script step: a card that breaks its template becomes a statement, a number or quote not found verbatim in the document drops its card, and two card frames in a row never share a template; a repeat after a fallback shows its moment's scene instead. The opener and the closing are statement cards. Every text on screen, cards and beat visuals, uses Atkinson Hyperlegible, installed in the Lambda image.

### Ingest

Each extension has its own handler in `handlers/steps.py`, and each reads the upload by its key and returns only keys and ids:

| Handler | Reads | Writes | Returns | Rejects |
|---------|-------|--------|---------|---------|
| `ingest_text` (`.txt`, `.md`) | `uploads/<doc>/<file>` | `documents/<doc>/raw.txt` | `document_key`, `document_id`, `raw_key` | Over the size limit, not UTF-8, empty |
| `ingest_pdf` | `uploads/<doc>/<file>` | `documents/<doc>/raw.txt` | the same | Over the size or page limit, encrypted, unreadable, no text layer |
| `ingest_docx` | nothing | nothing | raises `DocumentRejected` | Every Word file, until a docx branch is built |
| `sanitize` | `raw_key` | `documents/<doc>/text.txt`, `documents/<doc>/meta/ingest.json` | `document_key`, `document_id`, `text_key` | Empty once sanitized, over the character limit |

Sanitize (`extract.sanitize_text`) applies, in this order: `\r\n` and `\r` become `\n`; Unicode NFC; control characters other than tab and newline are removed; spaces that end a line are removed; 3 or more newlines in a row become 2. It changes nothing else: no case, punctuation, quote marks, hyphenation or spaces inside a line, so a quote found in the raw text is still found in the sanitized text. These rules await the owner's confirmation. The ingest fragment holds `source_document`, `extension` and `characters`. The workflow's Choice branches on the lowercased extension of `$.document_key`; until `T-workflow` wires it, the `extract` handler runs the matching branch and then sanitize.

## Orchestration

- A Step Functions Standard workflow with an inline Map per scene, limited concurrency (about 5) and retries with backoff.
- Lambdas pass S3 keys between steps, never media, because state payloads are limited in size.
- Rendering uses a container-image Lambda, with 3008 MB of memory (this account's cap), 4 GB of `/tmp`, and a 15-minute limit.
- The Render step does not retry when its Lambda times out (`Sandbox.Timedout`, per the Step Functions [error names](https://docs.aws.amazon.com/step-functions/latest/dg/concepts-error-handling.html)): a second attempt on the same input times out again and pays twice. Its other failures keep their retries.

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

Single-tenant CDK stack in TypeScript, deployed to `us-west-2`. The Python Lambdas share one container image and differ in their entry point. The Render Lambda has its own Node image, built from `video/Dockerfile` with the repository root as context, which `.dockerignore` narrows to the workspace manifests and `video/`.

| What | Where | Why |
|------|-------|-----|
| Workflow state | The Step Functions execution, holding only S3 keys | No store to run |
| Video metadata | One fragment per stage at `videos/<video id>/meta/<stage>.json` or `documents/<document id>/meta/<stage>.json`, and the legacy `videos/<video id>/metadata.json` | One tenant and a handful of videos need no database. Move to DynamoDB if listing by prefix gets slow |
| Spend records | Empty objects at `costs/<owner>/<step>/<attempt>/<usd>` | Listing them gives the total in one call, and retries add to it instead of replacing it |

Each video's metadata also holds `steps` (in the Script fragment once Script writes one): for the plan, script and narrate steps, the model or voice, its parameters and a SHA-256 hash of the step's prompt templates (`step_config.py`); for the plan, that hash covers its three prompt files. The hash names a configuration and holds no document text, so two runs can be compared step by step.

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
| `cost_usd` | The API, on read | The video's `costs/<id>/` records plus its share of `costs/<doc>/`, as `store_metadata` adds them, because Concat's cost record is written after its fragment |

Fragments are untrusted data: a missing, unreadable or malformed one, a field of the wrong type, or a `video_key` outside the video's own prefix leaves that video out of the listing (or falls back to its legacy file) and never breaks the others. A video with only the legacy `metadata.json` lists as before; with both, the fragments win. `store_metadata` keeps writing the legacy file until the stages write their fragments. To read fragments, the API role needs `s3:GetObject` on `videos/*/meta/*.json` and `documents/*/meta/*.json`, and `s3:ListBucket` with the prefix `costs/*`; the stack grants them when the workflow is rewired (`T-workflow`).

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

The Remotion migration (contract revision 11) splits the render at one seam. `pipeline/src/video_guide/render_props.py` turns the planned segments and their recorded durations into a JSON of frames at 30 fps: every shot with its start and length, every card part with its reveal frame, every image with its key, and the narration audio in order. `video/` only draws those props, with the six card templates as presentational React components that take the frame as a prop, so tests render them to markup at any frame. Assets are bundle files or URLs. The RenderProps step stores the props at `videos/<id>/render-props.json`, and the Render Lambda (`video/lambda/render.mjs`) draws one chunk per invocation. Its event carries `video_id`, `render_props_key` and `chunk` `{index, from, to}`, with `to` inclusive as in Remotion's `frameRange`; it returns the event plus `chunk_key` and nothing else. It copies the bundle to `/tmp`, downloads only the images its frames show (a shot stays 12 frames past its end, under the next one's fade) and no audio, renders that range with `@remotion/renderer` as `h264-ts`, muted, with `compositionStart` 0 and the props' audio slots removed (Remotion fetches every `<Audio>` it mounts, even muted; the frames are the same), and stores `videos/<id>/chunks/<index>.ts` as `video/mp2t`. Each chunk checks the spend limit first, cancels itself 30 seconds before the Lambda timeout and records its own cost, even when it fails. Every chunk renders with the same options and length, except the last, so Concat can join them with Remotion's `combineChunks` without re-encoding and add the narration once (`docs/PERFORMANCE.md`, `pnpm --filter video run check:chunks`). The image bakes in the bundle and the Chrome Headless Shell that Remotion pins, both made by `video/lambda/build.mjs` while the image builds, so a render downloads nothing. The ffmpeg render is gone from `pipeline/`.

Each concept or expansion beat is one `map` shot. It carries the script's visual as data, its quote as caption, the frame each node or table row shows from, and the parts marked in turn once all are shown. These frames are the starts of the zones the parts' anchors open, the same zones `plan_segments` plans. For a graph, `maps.map_layout` runs `dot -Tjson` on the map's DOT, every node shown and its caption below, and scales it to the frame, so node boxes, label lines, edge curves and the caption keep Graphviz's positions and text sizes. Steps and tables need no layout engine: `video/src/maps.tsx` draws them as flex boxes and an HTML table, with text of 32 px or more. React animates what Graphviz placed: nodes fade in, edges draw once both ends show, and a marked node or row lights up.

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
