# MVP roadmap

Five milestones take the project from an empty repository to the [definition of done](scope.md#definition-of-done) by the demo on **November 30, 2026**, moved by the venue from November 23. The User Group reviews the work on November 26 and 28, and code freezes after the review of November 28; November 29 and 30 are for the presentation. Each milestone ends with something that can be verified.

| Milestone | Dates (2026) | Result |
|-----------|--------------|--------|
| M1. Foundations and spikes | Nov 4 to 5 | Risky choices settled with evidence from AWS |
| M2. Pipeline | Nov 6 to 10 | A document becomes MP4 videos, deployed with CDK |
| M3. Web application | Nov 11 to 19 | The full flow works from the browser |
| Step optimization | Nov 11 to 17 | Each step measured and replayed on its own, with a decision on LangGraph |
| M4. Measurement and demo readiness | Nov 18 to 22 | Cost measured, backup video generated |

## Before M1: AWS account setup

These steps belong to the account owner. Only the spikes depend on them.

- [ ] Confirm the account has a valid payment method for AWS Marketplace.
- [ ] Use a non-root identity that can deploy with CDK and invoke Bedrock and Polly. See the deployment identity in [SECURITY.md](SECURITY.md).
- [ ] Configure a named AWS CLI profile (`aws login` requires AWS CLI 2.32 or later).
- [ ] Authorize the profile, the account ID and the alert email for spikes and deployments in `us-west-2`, with a 50 USD limit, the credits for this project.
- [ ] Check in the Billing console whether the credits cover Marketplace-billed models.

The first call to a model sold through Marketplace starts a Marketplace subscription that can take up to 15 minutes, so this must not first happen on demo day.

## M1. Foundations and spikes

| Work | Done when |
|------|-----------|
| Onboard the repository to DeepWorkPlan and create a Full plan | `AGENTS.md` exists, and the plan covers the rest of M1 through M4 |
| Prepare the trimmed demo document | The owner approved it, and it contains only the agreed sections, with no third-party data |
| Spike: Stable Image Core, with and without Style Guide | Style choice and real resolution are decided from sample images |
| Spike: Polly generative es-MX | The owner picked the voice by ear |
| Spike: ffmpeg and Graphviz on a container-image Lambda | A short clip with a map reveal renders on Lambda, with time and memory recorded |
| Spike: structured script with Mistral Large 3 | Latency, including schema compilation, and cost per script are recorded |

## M2. Pipeline

| Work | Done when |
|------|-----------|
| CDK stack with storage and Step Functions | It deploys cleanly from the repository |
| Text extraction and topic split | A sample document yields 1 to 5 planned videos within the limits |
| Script generation with the narrative cycle | The script follows the four beats, and every quote is verified by code |
| Image and concept map generation | Each beat has its visual, and a filtered image follows the failure handling |
| Narration and rendering | An MP4 plays with audio in sync with the zoom and the map reveal |
| Per-video cost tracking | Each video stores its real cost |
| Configurable limits | Maximum videos and minutes are set per deployment |

## M3. Web application

| Work | Done when |
|------|-----------|
| API with access code and daily cap | Requests without the code are rejected, and the cap is enforced |
| Upload and progress | A generation can be started and followed with 5-second polling |
| Player and transcript | A video plays through a signed URL, with its transcript below |
| Home page | Videos appear grouped by document, with their real cost |
| Playwright evidence | Each behavior criterion has a test with video evidence |
| Hosting and real flow | From the deployed site, a document becomes a playing video with its transcript and cost |

## M4. Measurement and demo readiness

| Work | Done when |
|------|-----------|
| Measure cost and time | A 5-minute video is measured under 1 USD, and the 4-minute demo time is recorded |
| Run a long document | A real document of about 50 pages produces a series within the limits |
| Deploy on a clean account | The stack works following only the documented steps |
| Generate the backup | The 5-minute backup video from the demo document is ready |
| Check the budget alert | The alert is active and reaches the owner's email |

## Checkpoints

| Date | Question | If the answer is no |
|------|----------|---------------------|
| Nov 7 | Is DeepWorkPlan helping the build? | Continue the MVP without it |
| Nov 10 | Does the pipeline produce a watchable video end to end? | Cut Style Guide and the multi-video series before cutting the demo flow |
| Nov 17 | Does the bench show the script step needs more nodes? | Keep the current write, check and rewrite loop, and tune prompts and rules instead of adding LangGraph |
| Nov 19 | Is a 5-minute video under 1 USD? | Reduce images or narration cost, or change the talk title |
| Nov 26 | User Group review | Show the staged flow, render in chunks and the first real video |
| Nov 27, night | Keep the staged refactor or fall back to `feat/mvp`? | The owner decides on the real video and the script bench |
| Nov 28 | User Group review, then code freeze: is the demo flow complete? | Cut unfinished work; only fixes after this date |

## How the work runs

- This repository is the DeepWorkPlan pilot, with a Full plan and Playwright evidence per criterion.
- Plans live in the gitignored `.dwp/` directory, and this roadmap and the scope stay versioned in `docs/`.
- The owner supervises, validates and approves during the week, Monday to Saturday. Agents may implement unattended, and review consents are handled during supervision windows.

## After the code freeze

These wait until the MVP works. The slides are made on November 29 and 30:

- Talk structure and slides.
- Comparison with the NotebookLM video.
- Rehearsal with the demo configuration.
- Confirmation of the audience level with the organizers.
