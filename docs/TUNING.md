# Tuned values

Every number the pipeline, the render Lambdas and the workflow are tuned by, where it comes from, and what to do with it. `pipeline/tests/test_tuning_doc.py` fails when a constant of `pipeline/src/video_guide/`, `video/lambda/` or `infra/lib/video-guide-stack.ts` has no row here, or its row's value differs from the code.

## How to read the source column

| Source | Meaning |
|--------|---------|
| `measured` | A dated entry of [PERFORMANCE.md](PERFORMANCE.md) or a bench report supports the value. |
| `quota` | An AWS limit sets the value, or the value is derived from one. |
| `chosen` | Picked by judgment or by the owner, with no measurement behind the number itself. The recommendation column is for the owner to decide. |
| `fixed` | A unit or a published price: not tuned, listed so that every number is accounted for. |

A measurement in PERFORMANCE.md with no date does not make a value `measured`; the row says so, and dating the entry would. A derived value takes the source of the number it is derived from.

## Pipeline (`pipeline/src/video_guide/`)

### Model calls

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `config.SCRIPT_TEMPERATURE` | `0.3` | chosen | PERFORMANCE.md "Script reliability" (undated): with a schema fix and 0.3, 7 of 7 calls finished; no other temperature was compared. Every dated bench ran at 0.3. | Keep: changing it would invalidate every bench result since 2026-11-13. |
| `series.MAX_OUTPUT_TOKENS` | `2000` | chosen | No measurement of the plan's output tokens is recorded. | Keep until a real run's plan answer is measured. A ceiling is billed only when used, but the spend guard reserves it (`model_call.call_structured`), and a cut answer fails the call. |
| `series.EVALUATOR_MAX_TOKENS` | `2000` | chosen | Chosen by the owner on 2026-11-28, raised from 1000 with `T-evaluator-score`: the answer now holds one entry per criterion, with its evidence. The plan evaluator was not measured: the A/B of 2026-11-29 that set `script.EVALUATOR_MAX_TOKENS` to 800 ran the script evaluator only. The guard reserves at most 0.0015 USD more per call; a cut answer is asked again `model_call.EVALUATOR_RETRIES` times, then the plan is kept with no score. | Keep until a real run's review is measured. |
| `series.MAX_RERUNS` | `2` | chosen | Plan calls are at most `MAX_RERUNS + 2`, plus one evaluation: at most two evaluator calls with its retry (`model_call.EVALUATOR_RETRIES`). No measurement of how often a rerun is needed. | Keep. |
| `script.MAX_OUTPUT_TOKENS` | `8000` | chosen | PERFORMANCE.md "chained cycles (not yet run)": a 10-minute video may hold up to 57 cycles and 8000 may cut the longest. A real run on 2026-11-19 failed one attempt on `max_tokens`. | Keep for the demo (4-minute videos). Measure a 10-minute script's output tokens before raising it. |
| `script.EVALUATOR_MAX_TOKENS` | `800` | measured | PERFORMANCE.md "Evaluator reviews, 2026-11-29": in the A/B of 2026-11-29, healthy answers were 187 to 471 output tokens over 26 calls; 800 is 1.7 times the longest. The cut answers were whitespace runaways after the first entry, which reach any ceiling, so a higher one only costs more. Lowered from 2000. | — |
| `script.MAX_REWRITES` | `2` | chosen | PERFORMANCE.md, "Evaluator in one round" (not yet run): at most 4 script calls and 1 evaluation; since 2026-11-29 a cut review is asked again once (`model_call.EVALUATOR_RETRIES`), so at most 2 evaluator calls. | Keep. |
| `model_call.EVALUATOR_RETRIES` | `1` | chosen | Chosen by the owner on 2026-11-29 from the A/B of that day: with 15% of evaluator calls cut at `max_tokens`, one retry leaves about 2% unread. Only a cut answer is asked again; each attempt is guarded and recorded as cost. At most two evaluator calls per Plan and per Script. | Keep: a retry is one more evaluator call, at most 800 output tokens for a script. |
| `model_call.CHARACTERS_PER_TOKEN` | `3` | chosen | Comment: "on the cautious side, for the spend guard". No measured ratio of characters to tokens for Spanish on Mistral. | Keep: it only sizes the spend guard's estimate, and a low ratio overestimates, which is the safe side. |
| `handlers.steps.BEDROCK_CONFIG.read_timeout` | `120` | chosen | PERFORMANCE.md "Script call" (undated) asks for at least 120 s; the 2026-11-17d bench saw calls of 17 to 31 s and one of 148 s, which 120 would cut, and the workflow's retry repeats. | Keep: the Plan and Script Lambdas' 15 minutes, Lambda's maximum, hold their 6 calls of 120 s (12 minutes); a longer read timeout would need more than Lambda allows. |
| `handlers.steps.BEDROCK_CONFIG.retries.total_max_attempts` | `1` | chosen | Design: a killed Lambda records no spend, so the workflow's retries with backoff retry instead (comment in `handlers/steps.py`). | Keep. |

### Script and narration lengths

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `script.WORDS_PER_MINUTE` | `170` | measured | PERFORMANCE.md "First real runs" (undated): Polly read about 170 words a minute. The dated runs of 2026-11-26 give about 165 for Pedro (439 words in 159.7 s, 589 in 214.8 s), counting the pauses in the video's length. | — |
| `script.MIN_CYCLE_WORDS` | `28` | chosen | 10 seconds at `WORDS_PER_MINUTE`: the owner's cycle of 10 to 20 seconds, up to 40 when dense (2026-11-25). | Keep: the owner chose the seconds. |
| `script.SHORT_CYCLE_WORDS` | `57` | chosen | 20 seconds at `WORDS_PER_MINUTE`, same owner decision. | Keep. |
| `script.MAX_CYCLE_WORDS` | `113` | chosen | 40 seconds at `WORDS_PER_MINUTE`, same owner decision. | Keep. |
| `script.SUMMARY_WORDS` | `40` | chosen | The owner's summary of about 40 words (comment in `script.py`). | Keep. |
| `script.FRAME_WORDS` | `80` | chosen | Derived: `SUMMARY_WORDS` plus two zones of `narration.MAX_ZONE_WORDS` (opener and closing line). | Keep; follows its inputs. |
| `script.WORD_TOLERANCE` | `0.3` | chosen | "A script far from its target misses the video's duration by minutes" (comment). No bench compared tolerances. | Keep: benches since 2026-11-17 accept scripts within it. |
| `script.WORDS_ASKED_PERCENT` | `130` | measured | Benches of 2026-11-13 and 2026-11-17: the model wrote about a quarter short; asking 30% more raised accepted scripts from 3 to 6 of 10 (2026-11-17d). | — |
| `script.QUOTE_WORDS_ASKED` | `30` | chosen | No measurement. | Keep. |
| `script.MAX_QUOTE_WORDS` | `45` | chosen | No measurement; 15 words over what is asked. | Keep. |
| `script.MAX_STATEMENT_WORDS` | `14` | chosen | What a card reads at a glance (comment). No measurement. | Keep. |
| `script.MAX_HEADING_WORDS` | `8` | chosen | Same as above. | Keep. |
| `script.MAX_DETAIL_WORDS` | `15` | chosen | Same as above. | Keep. |
| `render.MAX_BULLETS` | `3` | chosen | The owner's hierarchy sketch, `designs/text-hierarchy.png`, draws 3 bullets and says never to abuse them (PLAN_005 `T-hierarchy-bullets`, 2026-12-09). | Keep until a real run asks for more. |
| `script.MAX_SUMMARY_CONCEPTS` | `6` | chosen | As many rows as `maps.MAX_STEPS` and `maps.MAX_TABLE_ROWS` show. | Keep; follows the map limits. |
| `narration.MAX_CHARACTERS` | `3000` | quota | Polly `SynthesizeSpeech`: 3,000 characters per call (PERFORMANCE.md, Quotas). | — |
| `narration.MAX_ZONE_WORDS` | `20` | chosen | PERFORMANCE.md "Pacing" (undated): in demo-run-6 Pedro read acronyms at 0.486 s a word, so 20 words stay under 10 s. | Keep. Dating the demo-run-6 entry would make it measured. |
| `narration.ENGLISH_WORDS_IN_A_PASSAGE` | `2` | chosen | "Two in a sentence is a passage, not a technical term" (comment). No measurement. | Keep. |
| `quotes.MIN_QUOTE_WORDS` | `3` | chosen | No measurement. | Keep. |
| `config.NARRATE_WORKERS` | `4` | quota | Half of Polly's 8 transactions per second (PERFORMANCE.md, Quotas). The call time it assumes is not measured. | — |

### Documents, limits and spend

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `config.SPEND_LIMIT_USD` | `50` | chosen | The owner's limit, the project's credits (AGENTS.md). Scripts and the bench read it; the deployed steps read 49 from the stack. | Keep: the owner set it. |
| `config.MAX_DOCUMENT_PAGES` | `60` | chosen | Scope says about 50 pages; 60 lets a slightly longer one pass (comment). | Keep. |
| `config.MAX_TEXT_CHARACTERS` | `180000` | chosen | Derived: `MAX_DOCUMENT_PAGES` times 3,000 characters a page, a chosen figure with no measurement. | Keep. |
| `config.MAX_DOCUMENT_BYTES` | `26214400` | chosen | 25 MiB; no measurement or quota behind it. | Keep. |
| `config.DEFAULT_LIMITS.max_videos` | `5` | chosen | Scope: 1 to 5 videos ([scope.md](scope.md)). | Keep: the owner's scope. |
| `config.DEFAULT_LIMITS.min_minutes` | `3` | chosen | Scope: 3 to 10 minutes. | Keep. |
| `config.DEFAULT_LIMITS.max_minutes` | `10` | chosen | Scope: 3 to 10 minutes. | Keep. |
| `config.DEMO_LIMITS.max_videos` | `1` | chosen | Scope's demo configuration. | Keep. |
| `config.DEMO_LIMITS.min_minutes` | `3` | chosen | Scope's demo configuration. | Keep. |
| `config.DEMO_LIMITS.max_minutes` | `4` | chosen | Scope's demo configuration. | Keep. |
| `extract.MIN_CHARACTERS_PER_PAGE` | `20` | chosen | Below it a PDF counts as scanned (comment). No measurement. | Keep. |
| `api.UPLOAD_SECONDS` | `300` | chosen | How long an upload URL lives. No measurement. | Keep. |
| `api.PLAYBACK_SECONDS` | `3600` | chosen | How long a playback URL lives. No measurement. | Keep: an hour covers the talk's demo. |

### Picture

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `config.MAX_VIDEO_FRAMES` | `23400` | chosen | Derived: 10 minutes, plus `script.WORD_TOLERANCE`, at 30 fps (PERFORMANCE.md). | Keep; follows its inputs. |
| `config.CHUNK_FRAMES` | `1800` | measured | One minute of video renders in about 290 s of the 870 a render has, at the slowest measured rate, 3.9 times the video's length (2026-11-18); the 2026-11-26 runs rendered such chunks in 140 to 184 s. | — |
| `render_props.FPS` | `30` | chosen | No measurement; fewer fps was named as a render lever on 2026-11-18. | Keep: chunks render well inside their budget. |
| `render_props.WIDTH` | `1920` | chosen | 1080p output. | Keep. |
| `render_props.HEIGHT` | `1080` | chosen | 1080p output. | Keep. |
| `render_props.PART_STAGGER` | `9` | chosen | Frames between parts of a card in one zone. No measurement. | Keep. |
| `render_props.SHOWN_BEFORE` | `-30` | chosen | Comment: past the 12-frame fade and the 21 frames an edge takes (`video/src/maps.tsx`). | Keep. |
| `maps.WIDTH` | `1920` | chosen | Same frame as the render. | Keep. |
| `maps.HEIGHT` | `1080` | chosen | Same frame as the render. | Keep. |
| `maps.POINTS_PER_INCH` | `72` | fixed | Graphviz's unit. | — |
| `maps.CAPTION_CHARACTERS_PER_LINE` | `72` | chosen | No measurement. | Keep. |
| `maps.MIN_STEPS` | `2` | chosen | Fewer is not a sequence. | Keep. |
| `maps.MAX_STEPS` | `6` | chosen | PERFORMANCE.md "Beat visuals" (undated): chains of 9 steps drew text near 22 px; at most 6 keeps it at 28 px or more. | Keep. |
| `maps.MIN_TABLE_COLUMNS` | `2` | chosen | Fewer is a list. | Keep. |
| `maps.MAX_TABLE_COLUMNS` | `4` | chosen | Same "Beat visuals" entry (undated). | Keep. |
| `maps.MAX_TABLE_ROWS` | `6` | chosen | Same "Beat visuals" entry (undated). | Keep. |
| `maps.MIN_TEXT_PX` | `28` | chosen | The smallest text drawn; held by `tests/test_maps.py` and `video/tests/maps.test.tsx`. | Keep. |
| `maps.DEEP_LABEL_CHARACTERS_PER_LINE` | `16` | chosen | Narrower nodes let a deep map scale up (comment). No measurement. | Keep. |
| `maps.PAD_INCHES` | `0.5` | chosen | Space around a map that does not spread. | Keep. |
| `maps.SPREAD_PAD_POINTS` | `4` | chosen | Graphviz's pad for a spread map. | Keep. |
| `scenes.MAX_PANEL_WORDS` | `8` | chosen | What fits the office panel at its font sizes (comment). No measurement. | Keep. |
| `scenes.MAX_PANEL_TEXT_WORDS` | `15` | chosen | Same as above. | Keep. |
| `scenes.MAX_TASKS` | `4` | chosen | Same as above. | Keep. |
| `scenes.MAX_CODE_LINES` | `5` | chosen | Same as above. | Keep. |
| `scenes.MAX_REVIEW_LINES` | `3` | chosen | Same as above. | Keep. |
| `scenes.MAX_CODE_CHARS` | `40` | chosen | A monospaced line this long fills the panel (comment). | Keep. |
| `catalog.MAX_PROPS` | `3` | chosen | Read from `video/src/settings.json` (`limits.props_per_scene`). | Keep. |
| `catalog.MAX_LABEL_CHARS` | `24` | chosen | Read from `video/src/settings.json` (`limits.label_chars`). | Keep. |

### Progress

A step's weight is its mean measured seconds over the total of the means, so the weights follow the measured seconds.

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `progress.MEASURED_SECONDS.ingest` | `(10,)` | measured | The real run of 2026-11-29 (PERFORMANCE.md, "Staged workflow, run with the review feedback"): Ingest 6 s plus Sanitize 4 s, which writes the ingest fragment. | — |
| `progress.MEASURED_SECONDS.plan` | `(5,)` | measured | Same run, 2026-11-29. | — |
| `progress.MEASURED_SECONDS.script` | `(18,)` | measured | Same run, 2026-11-29. | — |
| `progress.MEASURED_SECONDS.narrate` | `(37,)` | measured | Same run, 2026-11-29; Narrate is the slower side of its branch (Map layout 6 s). | — |
| `progress.MEASURED_SECONDS.assemble` | `(3,)` | measured | Same run, 2026-11-29. | — |
| `progress.MEASURED_SECONDS.render` | `(215,)` | measured | Same run, 2026-11-29. | — |
| `progress.MEASURED_SECONDS.concat` | `(37,)` | measured | Same run, 2026-11-29. | — |
| `progress.WEIGHTS.ingest` | `0.03076923076923077` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.plan` | `0.015384615384615385` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.script` | `0.055384615384615386` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.narrate` | `0.11384615384615385` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.assemble` | `0.009230769230769232` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.render` | `0.6615384615384615` | measured | Derived from the 2026-11-29 seconds above. | — |
| `progress.WEIGHTS.concat` | `0.11384615384615385` | measured | Derived from the 2026-11-29 seconds above. | — |

### Prices and units

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `config.SCRIPT_INPUT_USD_PER_MILLION_TOKENS` | `0.50` | fixed | Mistral Large 3 on Bedrock, PERFORMANCE.md unit prices (verified 2026-11-03; the code's comment says 2026-11-04). | — |
| `config.SCRIPT_OUTPUT_USD_PER_MILLION_TOKENS` | `1.50` | fixed | Same. | — |
| `config.NARRATION_USD_PER_MILLION_CHARACTERS` | `30` | fixed | Polly generative, same table. | — |
| `cost.MILLION` | `1000000` | fixed | A unit. | — |

## Render Lambdas (`video/lambda/`)

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `guarded.mjs:DEADLINE_MARGIN_MS` | `30000` | chosen | Time left to record a step's cost before the Lambda timeout. No measurement of how long the write takes. | Keep. |
| `chunks.mjs:SAMPLE_RATE` | `48000` | chosen | The narration mix's sample rate. | Keep. |
| `cost.mjs:USD_PER_GB_SECOND` | `0.0000166667` | fixed | Lambda x86_64 price in `us-west-2`. | — |
| `cost.mjs:USD_PER_REQUEST` | `0.0000002` | fixed | Lambda request price. | — |

## Workflow (`infra/lib/video-guide-stack.ts`)

### Constants

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `video-guide-stack.ts:BUDGET_USD` | `50` | chosen | The owner's limit (AGENTS.md); the stack refuses a spend limit above it. | Keep. |
| `video-guide-stack.ts:DEFAULT_SPEND_LIMIT_USD` | `49` | chosen | 1 USD under the budget, for what the spikes spent before cost records existed (comment). | Keep. |
| `video-guide-stack.ts:MAX_CONCURRENT_VIDEOS` | `2` | quota | Polly's 8 transactions a second over 4 zones per video (PERFORMANCE.md, Workflow concurrency). | — |
| `video-guide-stack.ts:MAX_CONCURRENT_CHUNKS` | `4` | quota | 10 concurrent Lambdas, the lowest new accounts are known to get, assumed, not checked on this account (PERFORMANCE.md, Workflow concurrency). | — |
| `video-guide-stack.ts:DAILY_GENERATION_CAP` | `5` | chosen | Scope asks for a daily cap; 5 has no measurement. | Keep for the demo. |

### Inline settings

The value is the setting as the stack writes it; the test counts each one.

| Constant | Value | Source | Evidence | Recommendation |
|----------|-------|--------|----------|----------------|
| `stack Default memory` | `memorySize: step.memorySize ?? 512` | chosen | Every step that names no memory. | Keep. |
| `stack Default storage` | `step.storageGiB ?? 1` | chosen | Every step that names no storage. | Keep. |
| `stack Ingest timeout` | `timeout: Duration.minutes(2)` | chosen | IngestText and IngestPdf; the 2026-11-26 runs ingested in 7 to 8 s. | Keep. |
| `stack IngestPdf memory` | `ingestStep("IngestPdf", "ingest_pdf", 1024)` | chosen | No measurement. | Keep. |
| `stack IngestDocx timeout` | `timeout: Duration.seconds(30)` | chosen | It rejects without reading. | Keep. |
| `stack Sanitize timeout` | `timeout: Duration.minutes(1)` | chosen | No measurement. | Keep. |
| `stack Plan timeout` | `timeout: Duration.minutes(15)` | quota | Lambda's 15-minute maximum, chosen by the owner on 2026-11-29 for slack: with the evaluator's retry a Plan makes up to 6 calls of the 120 s read timeout, 12 minutes, and a Lambda killed by its timeout records no spend. Plan took 4 to 15 s on 2026-11-26. | — |
| `stack Script timeout` | `timeout: Duration.minutes(15)` | quota | Lambda's 15-minute maximum, chosen by the owner on 2026-11-29 for slack: up to 6 calls of the 120 s read timeout, 12 minutes. Script took 54 to 80 s on 2026-11-26. | — |
| `stack Maps timeout` | `timeout: Duration.minutes(2)` | chosen | Map layout took 3 to 4 s on 2026-11-26. | Keep. |
| `stack Maps memory` | `memorySize: 1024` | chosen | No measurement. | Keep. |
| `stack Narrate timeout` | `timeout: Duration.minutes(10)` | chosen | Narrate took 25 to 35 s on 2026-11-26. | Keep. |
| `stack RenderProps timeout` | `timeout: Duration.minutes(1)` | chosen | Assemble took 2 to 4 s on 2026-11-26. | Keep. |
| `stack Render timeout` | `timeout: Duration.minutes(15)` | quota | Lambda's 15-minute maximum (PERFORMANCE.md, Quotas). | — |
| `stack Render memory` | `memorySize: 3008` | quota | The account's Lambda memory cap: 10240 MB was refused on 2026-11-18. | — |
| `stack Render storage` | `storageGiB: 4` | chosen | No measurement. | Keep. |
| `stack Render tabs` | `RENDER_CONCURRENCY: "2"` | measured | Two Chrome tabs rendered 27% faster than one, 2026-11-18. | — |
| `stack Concat timeout` | `timeout: Duration.minutes(5)` | chosen | Concat took 27 to 34 s on 2026-11-26. | Keep. |
| `stack Concat memory` | `memorySize: 1024` | chosen | No measurement. | Keep. |
| `stack Concat storage` | `storageGiB: 2` | chosen | No measurement. | Keep. |
| `stack Workflow timeout` | `timeout: Duration.hours(2)` | chosen | A 5-video run at the default limits takes about 3 rounds of up to 30 minutes (PERFORMANCE.md, Workflow concurrency). | Keep. |
| `stack Access code length` | `passwordLength: 24` | chosen | Short enough to type on stage (comment). | Keep. |
| `stack Api memory` | `memorySize: 256` | chosen | No measurement. | Keep. |
| `stack Api timeout` | `timeout: Duration.seconds(15)` | chosen | No measurement. | Keep. |
| `stack Budget alerts` | `[50, 80]` | chosen | Percent of the budget that notifies. | Keep. |
| `stack Final errors attempts` | `maxAttempts: 0` | chosen | A retry cannot change these errors (comment). | Keep. |
| `stack Throttling attempts` | `maxAttempts: 4` | chosen | A per-minute quota needs longer than the general backoff (comment). No measurement. | Keep. |
| `stack Throttling interval` | `interval: Duration.seconds(30)` | chosen | Same as above. | Keep. |
| `stack Throttling backoff` | `backoffRate: 2` | chosen | Same as above. | Keep. |
| `stack Retry attempts` | `maxAttempts: 3` | chosen | The first cold-start Chrome miss was recovered by this retry (2026-11-18). | Keep. |
| `stack Retry interval` | `interval: Duration.seconds(5)` | chosen | No measurement. | Keep. |
| `stack Retry backoff` | `backoffRate: 2` | chosen | No measurement. | Keep. |
| `stack Default videos` | `MAX_VIDEOS: "5"` | chosen | Scope, as `config.DEFAULT_LIMITS`. | Keep. |
| `stack Default minimum minutes` | `MIN_MINUTES: "3"` | chosen | Scope. | Keep. |
| `stack Demo minimum minutes` | `MIN_MINUTES: "3"` | chosen | Scope. | Keep. |
| `stack Default maximum minutes` | `MAX_MINUTES: "10"` | chosen | Scope. | Keep. |
| `stack Demo videos` | `MAX_VIDEOS: "1"` | chosen | Scope's demo configuration. | Keep. |
| `stack Demo maximum minutes` | `MAX_MINUTES: "4"` | chosen | Scope's demo configuration. | Keep. |
