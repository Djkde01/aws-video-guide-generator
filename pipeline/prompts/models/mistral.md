---
name: models/mistral
description: Prompting rules for the Mistral family, added after the system prompt of each Mistral call whose role a block names. One rule, for evaluator answers only: a cut evaluator answer was whitespace between JSON parts up to max_tokens, and on 2026-11-29 writer answers were cut at max_tokens with the rule.
inputs: none
outputs: the evaluator block appended to an evaluator's system prompt, after a blank line; nothing for a writer
version: 1.2.0
---
<evaluator>
Write the JSON compact, on one line: no spaces, tabs or line breaks between its parts.
</evaluator>
