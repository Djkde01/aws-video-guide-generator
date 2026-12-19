"""Find a quote or a figure in the document as written, so code can check what the script cites.

The script step checks each concept's quote with quote_in_document, and asks its rewrite for a new
quote when the document does not hold it.
"""

import re

# A shorter fragment proves nothing about where a fact came from.
# ponytail: assumes spaces between words, so Chinese or Japanese documents fail their quotes.
MIN_QUOTE_WORDS = 3


def _collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def text_in_document(text: str, document_text: str) -> bool:
    """Whether the text appears in the document as written, whole words and all."""
    collapsed = _collapse_whitespace(text)
    whole_words = rf"(?<!\w){re.escape(collapsed)}(?!\w)"
    return (
        bool(collapsed) and re.search(whole_words, _collapse_whitespace(document_text)) is not None
    )


def quote_in_document(quote: str, document_text: str) -> bool:
    return len(quote.split()) >= MIN_QUOTE_WORDS and text_in_document(quote, document_text)


def quote_source(quote: str, source: str, document_text: str, title: str) -> str:
    """Who a quote is from: the source the model gave when the document names it, else the title.

    No document title reaches the script step, so the title is the video's, from the plan. A
    concept with no quote has no source.
    """
    if not quote.strip():
        return ""
    return source if text_in_document(source, document_text) else title
