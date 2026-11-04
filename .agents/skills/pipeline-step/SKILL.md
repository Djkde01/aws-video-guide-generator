---
name: pipeline-step
description: Add or change one step of the document-to-video pipeline, with its Lambda handler, test, Step Functions wiring and least-privilege role. Use when touching pipeline/ or the workflow in infra/.
---

# Pipeline step

Follow this when adding or changing a pipeline step. The layout it refers to is proposed in `docs/ARCHITECTURE.md`; if the code has moved on, the code wins.

1. Write a failing test for the plain function, using recorded model responses. Tests do not call AWS.
2. Implement the plain function, then a thin handler that parses the event and calls it.
3. Pass S3 keys in and out, never media.
4. Route Bedrock and Polly calls through the shared path that records cost.
5. Add the state to the workflow with a retry policy that has a limit. Follow the failure table in `docs/scope.md`.
6. Give the Lambda its own role, scoped to prefixes and model ARNs, per `docs/SECURITY.md`.
7. Run the pipeline tests and `cdk synth`, per `docs/TESTING_GUIDE.md`.
