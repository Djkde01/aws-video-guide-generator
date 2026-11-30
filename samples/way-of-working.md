# A way of working with AI agents: DWP with RDD

## Summary

Deep Work Plan (DWP) owns the plan and the record. A grilling interview closes the gaps before the plan, test-first development builds each task, Playwright proves each behavior criterion with video, and two reviewers check the result at different scales.

A criterion closes only on evidence from the DWP gate runner or the owner's own sign-off, never on a reviewer's approval. The plan contract grants commits on a feature branch. Push, pull requests and releases stay with the owner.

## Layers

Each job has one owner, so no two tools keep competing versions of the same thing.

| Job | Owner | What it leaves behind |
|-----|-------|-----------------------|
| Closing gaps before the plan | Grilling skill | Settled decisions, with nothing silently assumed |
| Spec and scope | DWP plan | A contract with acceptance criteria and tasks |
| Execution record | DWP journal | An append-only journal and the plan's analysis results |
| Building a task | Test-driven development skill and a test-first rule in AGENTS.md | Unit tests written before the code |
| Proving the spec | Playwright Test, run as a DWP gate | Pass or fail, plus video and trace per test |
| Reviewing each commit | Receipt-driven development (RDD) in Gentle AI | Review outcome on a frozen candidate |
| Reviewing the whole plan | AI Diff Reviewer in the Final Review | Security pass over the accumulated change set |
| Long-term memory | Engram | Decisions and discoveries, not task state |
| Delivery | The owner | Push, pull request, release |

Other planning documents are switched off by convention, because the DWP plan already holds that intent. This relies on a rule in AGENTS.md, and the pilot has to confirm that the agent follows it.

## The task loop

Every task runs the same loop, and only the gate or the owner's sign-off can close its criteria.

1. Start from the approved plan, with its criteria and seams.
2. Write a failing test: unit, or end-to-end for a criterion.
3. Implement: green, then refactor.
4. Run the gate. On a fail, fix the code and run it again. On a pass, the gate records observed evidence.
5. Commit the work unit on the feature branch.
6. Run the RDD assessment. If a review is due, run the RDD review, with one bounded correction.
7. If tasks are left, go back to the failing test for the next task.
8. When no tasks are left, run the Final Review with AI Diff Reviewer and final validation.
9. The owner delivers: push, pull request, release.

RDD looks at one commit at a time and reviews only when its assessment says a review is due. AI Diff Reviewer runs once, over everything the plan changed.

## Evidence

Every behavior criterion names a Playwright test, and its gate fails if the test fails or its video is missing. The DWP gate runner is the only thing that can mint observed evidence, so an agent's claim cannot close an observed-only criterion.

| Evidence | Produced by | Trust class | Where it lives |
|----------|-------------|-------------|----------------|
| Unit, lint and type-check results | DWP gate runner | Observed | Gate evidence path |
| End-to-end pass or fail | DWP gate runner running Playwright | Observed | Gate evidence path |
| Video, trace and screenshot | Playwright, checked by the gate script | Artifact behind the gate | Plan analysis results, per criterion |
| The owner's judgment of a video | DWP sign-off | Asserted | Journal, citing the file and its digest |
| RDD outcome | Copied into the plan by the agent | Note only | Plan analysis results, because RDD keeps no receipt after approval |
| Final Review findings | AI Diff Reviewer | Recorded in the Final Review | Plan analysis results |

By convention, the test title starts with the criterion id, and each test step follows the use case, so a video can be traced back to the spec.

A passing gate proves that the test ran, not that the video shows the right thing. For a flow the owner wants to judge by eye, add a second criterion that accepts asserted evidence, and close it with the owner's sign-off. An agent can never sign off for the owner.

## Open decisions and risks

The pilot is decided, and the remaining decisions have a default to try.

| Decision | Lean | Why |
|----------|------|-----|
| Pilot repository | Decided: a new personal project | A user interface exercises video evidence from day one |
| Question rounds in the grill | Decided: allow them only inside grilling | The skill asks every open question per round, while everywhere else the rule is one question at a time |
| When end-to-end tests run | Tasks that touch a criterion, and the full suite at the Final Review | Keeps gates fast without losing a final check |
| Keeping evidence | Local to the plan, attaching videos to a pull request when someone needs them | Plan folders are gitignored, so evidence does not travel with the repository and needs pruning |
| Parallel work | Capped at three lanes, starting with one | Plan state may stay per worktree, and the pilot should check this first |
| Attended or unattended | Attended during the pilot | RDD asks consent on medium and high risk, which could stall an unattended plan |

Risks to watch:

- **Competing plans:** other agent workflows push their own written plans, and a rule in AGENTS.md may not override them. If it does not, there are two plans.
- **Review cost:** two reviewers spend more tokens. Measure one pilot before deciding whether both stay.
- **Moving parts:** these tools change quickly, and their docs track the main branch. Pin versions and upgrade on purpose.
- **Unproven wiring:** the gate script for missing videos is this design's own, not a feature of either tool.
