---
name: e2e-evidence
description: Write a Playwright test that proves one plan behavior criterion with video evidence. Use when a plan task closes an AC-* behavior criterion in web/.
---

# End-to-end evidence

Follow this for each behavior criterion. The setup is in `docs/TESTING_GUIDE.md`.

1. Name the test with the criterion id first, such as `AC-3: home groups videos by document`, and write one `test.step` per use-case step.
2. See it fail before implementing the behavior.
3. Assert what the user can observe, including the visible cost and transcript where the criterion names them.
4. Run it through the gate command, which sets `DWP_EVIDENCE_DIR`. The gate fails if the test fails or its video is missing.
5. Do not close the criterion by reporting a result. If the flow must be judged by eye, add a second criterion for the owner's sign-off.

Tests use recorded fixtures, and do not trigger real generations unless a criterion needs one and the owner has authorized AWS use.
