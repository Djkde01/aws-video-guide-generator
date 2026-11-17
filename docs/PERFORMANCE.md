# Performance and cost

Cost is the product's main claim: **a 5-minute video under 1 USD**. All numbers on this page are estimates until M4 of the [roadmap](roadmap.md) measures them.

## Budgets

| Metric | Target | Current estimate |
|--------|--------|------------------|
| Cost, 5-minute video | Under 1 USD, measured | 0.35 to 0.90 USD |
| Cost, 10-minute video | No target | 0.61 to 1.79 USD |
| Warm generation, 5-minute video | No target; recorded | 3 to 5 minutes |
| Warm generation, 4-minute live video | Done before minute 30 of the talk | 2 to 3 minutes |

## Unit prices used for the estimates

Verified on 2026-11-03. Check them again before quoting them in the talk.

| Service | Price |
|---------|-------|
| Mistral Large 3 on Bedrock | 0.50 USD per million input tokens, 1.50 USD per million output tokens |
| Stable Image Core | 0.04 USD per image |
| Stable Image Style Guide | 0.07 USD per image |
| Polly generative | 30 USD per million characters |

## Quotas to design around

| Service | Limit | Effect |
|---------|-------|--------|
| Stable Image Core | 90 requests per minute | Rarely a constraint |
| Stable Image Style Guide | 10 per minute on demand, 20 cross-region | Limits concurrency if adopted |
| Polly `SynthesizeSpeech` | 3,000 characters per call, 8 transactions per second | Synthesize per segment |
| Lambda | 15 minutes, 10 GB memory, 10 GB `/tmp`; lower concurrency on new accounts | Limits the longest render |

These Bedrock image quotas are not adjustable. Check the account's Lambda concurrency before the demo.

## Critical paths

- **Remotion render, not yet measured on Lambda.** The Render Lambda runs at 10240 MB, which gives 6 vCPUs, for at most 900 seconds: its worst case is about 0.15 USD, and it refuses to start when that would pass the spend limit. Locally, Remotion rendered animated cards 3.7 times slower than ffmpeg. `AC-render-lambda-real` measures a real 4-minute video; past 12 minutes, the options are fewer fps or frame ranges in a `Map`. A new account may cap Lambda memory below 10240 MB until a quota increase, so check it before the first deploy.
- **ffmpeg render time, before Remotion.** On a container Lambda with 3008 MB, an 80-second 1080p clip at 24 fps took 49 seconds: 32 seconds for 60 seconds of zoom, 13 for a four-stage map reveal, under 1 to join them. It billed 47.9 seconds, about 0.002 USD, and peaked at 418 MB. At that rate a 10-minute video takes about 6 minutes, inside the 15-minute limit. Memory stays at 3008 MB because CPU scales with it, not because the render needs the memory.
- **Script call.** With a 1,200-word document, Mistral Large 3 took 9 to 22 seconds and about 0.004 USD per 5-minute script, and a first call showed no schema compilation delay. Set the client timeout to at least 120 seconds anyway.
- **Script reliability.** Before the fix, 4 of 9 test calls wrote until the token limit, about 0.013 USD each. With a field after the connection narration and temperature 0.3, 7 of 7 finished, at 554 to 766 words against a target of 750. That is a small sample, so the code rejects scripts off target and the step retries.
- **Script length.** With "at most" a beat's words, the model stayed near 100 words a beat, and a 4-minute script fell short in 5 of 6 calls. With a range starting at the beat's share, 6 of 8 calls gave 515 to 562 words against a target of 600, and 2 of 8 wrote an extra cycle and were rejected, which the workflow's retries cover at about 0.003 USD each. Four 5-minute calls gave 660 to 969 words against 750.
- **Script content.** The first real video read an image description and a schema field name aloud, and the same showed up in most of six more calls. With the rule in the prompt and a check in code, seven of seven scripts that met the cycle count were clean.
- **First real runs.** On Step Functions with the demo limits and the demo document, a 3:50 video took 4:17 and 0.163 USD, and a 3:14 video took 3:37 and 0.148 USD, including two rejected script attempts. The render took 2:23 and 1:45. Polly generative read about 170 words a minute, not the 150 the script targets assume, so videos run about 15% short of their planned minutes.
- **Script checks, measured.** The schema now asks for the exact cycle count, which ended extra cycles in 22 of 22 calls. The model cites the document in English in about 4 of 10 calls whatever the prompt says, so code removes those sentences. A word range alone left 4 of 12 calls short, and one real plan failed all four of its attempts, because attempts on one plan are not independent. Asking for a minimum number of sentences in each beat as well passed 11 of 12 on that same plan, at 524 to 757 words against a target of 680, and the one rejected call ran long at 920.
- **Smooth zoom.** The `perspective` filter removed the stepped zoom, at a cost: a 4:20 video with 119 seconds of zoom rendered in 5:34 instead of about 1:45, and the whole run took 7:47 for 0.182 USD. Scaled up, a 10-minute video with three cycles could pass the Render Lambda's 15-minute limit, so T-measure must check it and raise the Render memory, which adds CPU, if needed.
- **Beat visuals.** In 4 real scripts from the demo document, the model drew steps in 3 and a table in 1, next to concept maps. It wrote chains of up to 9 steps and table cells of up to 8 words, which drew text near 22 pixels. Wrapping cells and labels, at most 6 steps, and tables of at most 4 columns and 6 rows keep the text at 28 pixels or more. A table or steps stage renders in about 0.08 s locally. The first real run with them, a 4:08 video with six steps, took 5:42 end to end for 0.172 USD.
- **Text in scenes.** Stable Image Core drew made-up letters on anything that held writing, and the script model built nearly every scene around a screen, page or board, so the script step once spent an extra call rewriting every scene prompt. Vector scenes replaced the images on 2026-11-16: the script model writes the panel's words itself, code checks them against the panel's word and line limits, and the rewrite call is gone.
- **Marketplace subscription.** The first call to each third-party model can take up to 15 minutes to settle. It must not happen for the first time on demo day.
- **Scene count.** `SCENE_EVERY` in `script.py` sets how often a scene shows: the first moment of each illustrated beat and every 3rd after it, about every 25 seconds, plus each moment whose card cannot be shown. Drawn as vectors by the render, scenes cost no model call; the Stable Image Core images they replaced cost about 0.04 USD each, near 0.32 USD for a 5-minute video and 0.72 USD for a 10-minute one. The Illustrate step draws nothing for a script with scenes until `AC-no-image-step` removes it.
- **Rhythm.** In demo-run-10 only 7 of 13 frames held 7 to 10 seconds, because frames were cut from whole zones after recording. Each moment is now one frame, so its length comes from the words the model writes: it is asked for moments of about 18 to 25 words, 7 to 10 seconds at 0.38 seconds a word, and as many as the beat's words divided by 21. Code rejects a beat whose moments average under 12 or over 30 words, frames of about 5 or 11 seconds, or a moment over 40 words, about 15 seconds; it does not reject a moment for being a little short or long. Until 2026-11-17 it rejected a beat whose moment count was more than one away from its words divided by 21. The schema's floor of moments then pushed the model to more, shorter moments, and that rule rejected every first answer of the bench that day; the owner chose the band of words per moment instead.
- **Pacing.** Polly read demo-run-4 at 0.37 seconds a word, 0.373 at its slowest, so a zone of 24 words lasts about 9 seconds. Asked for one line per sentence, the model wrote too few in 4 of 4 scripts, and asked for half as many nodes or rows as lines, it overran the 6-row table in 3 of 4. With counts set from the beat's length, 4 of 4 real 4-minute scripts passed: the longest hold was 9.0 seconds and the mean about 7. The first real run then failed: asked for at least 4 nodes or rows, the model wrote 7 or more steps in 3 of 3 attempts. Asked for 3 to 6, 6 real scripts stayed within the limit, and 4 of 6 passed every rule. A beat now takes one Polly call per zone, about 30 for a 4-minute video instead of 10, at the same price per character. In demo-run-6, Pedro read a zone full of acronyms such as DWP and RDD at 0.486 seconds a word, and held a 24-word zone for 11.2 seconds, so zones now hold at most 20 words.
- **Script bench, measured.** On 2026-11-13 the bench ran the script step alone 5 times on each of 2 fixed documents at 4 minutes, with Mistral Large 3 at temperature 0.3, for 0.134 USD. Only 1 of 10 scripts passed, at its first answer. The first answer broke the word total in 6 of 10 runs and the moment count in 3, and after the one rewrite 5 runs still failed on the word total and 4 on the moment count. The one accepted script ran 20% short and used 4 card templates. A script took 1.8 to 2.0 calls on average. In the workflow, the step's retries cover these failures at about 0.013 USD a run, but each retry adds time, so the script rules are the first place to optimize. The report is `tmp/bench/report.json`, from `scripts/bench_script.py`.
- **Script bench, 2026-11-17.** With a floor of moments per beat, a rewrite that asks only short beats for words, the band of 12 to 30 words per moment and the vector-scene schema, 10 runs at 4 minutes accepted 3 of 10, for 0.159 USD. No first answer broke the moment rule any more; every first answer broke the word total instead, running 19 to 23% short even when accepted, and after the rewrite 5 runs still failed on words and 2 on narration holding text not meant to be read. Calls took 12 to 31 seconds. Two earlier attempts that day stopped on a Bedrock ConnectionClosedError, because the bench client, like the steps, makes one attempt per call; the run that finished retried closed connections up to 3 times. The report is `tmp/bench/report-2026-11-17c.json`. Since then the prompt asks for 30% more words than the target, and as many moments as those words call for, while the word rule still checks the real target; the schema bounds a beat from one moment under the real target's count to one over the count asked.
- **Default limits, measured.** On 2026-11-13 the real-flow test ran with the default limits on the demo document: 5 videos, done in 13 minutes end to end, for 3.37 USD. The first video ran 6:05 for 0.67 USD, inside the 1 USD target for 5 minutes. A test that only needs one video should use the demo limits.

## Cost tracking

Every Bedrock and Polly call records its usage, and each video stores its real cost for the UI. The Render Lambda also records its own compute, from its duration rounded up to the millisecond, its memory and the request price (x86_64 in `us-west-2`, in `video/lambda/cost.mjs`), counting a cold start from the moment its container started, and even when the render fails. A render still running 30 seconds before the 900-second timeout is cancelled, so the handler has time to record what it spent; a failed cost write is logged and never replaces the render's own outcome, and a cost key without a finite amount stops the spend guard instead of letting it pass. Other Lambdas, Step Functions and S3 are small next to the model calls, so M4 confirms how they are accounted for rather than assuming it.
