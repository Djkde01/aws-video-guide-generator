---
name: script-findings
description: What each feedback line asks for a finding code checks, by key: quote_missing and term_unexplained.
inputs: min_words, in quote_missing
outputs: one feedback request per key, read by script.FINDING_KEYS
version: 1.0.0
---
quote_missing: copy a quote of at least {min_words} words literally from the document, in its original language, and keep the concept's narration as it is
term_unexplained: explain each one in that sentence, an acronym with its full name and that name's meaning in Spanish, an English term with its meaning in Spanish, taken from the document when it gives them
