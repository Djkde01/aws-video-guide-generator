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
| Claude Sonnet 5.5 on Bedrock | 2.20 USD per million input tokens, 11 USD per million output tokens |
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

- **Render time.** A local test rendered 60 seconds of zoom at 24 fps in 5.3 seconds at 720p and 11.6 seconds at 1080p with 2 threads. Repeat it on Lambda, and choose memory from the measurement.
- **Structured output warm-up.** A new schema can take up to about 90 seconds to compile, and stays cached for 24 hours. Warm it before a demo, and set the client timeout to at least 120 seconds.
- **Marketplace subscription.** The first call to each third-party model can take up to 15 minutes to settle. It must not happen for the first time on demo day.
- **Image count.** Images are the most flexible cost. Each one held 30 to 120 seconds, and reusing the anecdote image for the connection beat lowers the count.

## Cost tracking

Every Bedrock and Polly call records its usage, and each video stores its real cost for the UI. Lambda, Step Functions and S3 are small next to the model calls, so M4 confirms how they are accounted for rather than assuming it.
