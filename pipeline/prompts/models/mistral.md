---
name: models/mistral
description: Prompting rules for the Mistral family, added after every system prompt sent to a Mistral model. One rule: a structured answer written compact, since on 2026-11-29 a cut evaluator answer was whitespace between JSON parts up to max_tokens.
inputs: none
outputs: rules appended to the system prompt, after a blank line
version: 1.1.0
---
Write the JSON compact, on one line: no spaces, tabs or line breaks between its parts.
