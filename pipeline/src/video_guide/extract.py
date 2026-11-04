"""Turn an uploaded PDF, TXT or MD file into plain text. Uploads are untrusted input."""

import io
import pathlib

from pypdf import PdfReader

from video_guide import config

# Below this average, a PDF is treated as scanned, since there is no OCR.
MIN_CHARACTERS_PER_PAGE = 20


class DocumentRejected(Exception):
    """The document cannot be used. The message is safe to show to the presenter."""


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > config.MAX_DOCUMENT_BYTES:
        limit_mb = config.MAX_DOCUMENT_BYTES // (1024 * 1024)
        raise DocumentRejected(f"The file is too large. The limit is {limit_mb} MB.")
    extension = pathlib.PurePath(filename).suffix.lower()
    if extension == ".pdf":
        return _extract_pdf(data)
    if extension in (".txt", ".md"):
        return _extract_plain_text(data)
    raise DocumentRejected("Upload a PDF, TXT or MD file.")


def _extract_plain_text(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentRejected("The text file must be encoded as UTF-8.") from error
    if not text.strip():
        raise DocumentRejected("The document is empty.")
    if len(text) > config.MAX_TEXT_CHARACTERS:
        raise _too_long()
    return text


def _extract_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DocumentRejected("The PDF is protected with a password.")
        page_count = len(reader.pages)
        if page_count > config.MAX_DOCUMENT_PAGES:
            raise _too_long()
        text = "\n\n".join(page.extract_text() for page in reader.pages)
    except DocumentRejected:
        raise
    except Exception as error:
        # A malformed upload can raise far more than PyPdfError from inside the parser.
        raise DocumentRejected("The PDF could not be read.") from error
    if not text.strip() or len(text.strip()) < MIN_CHARACTERS_PER_PAGE * page_count:
        raise DocumentRejected("The PDF has no text layer. Scanned documents are not supported.")
    if len(text) > config.MAX_TEXT_CHARACTERS:
        raise _too_long()
    return text


def _too_long() -> DocumentRejected:
    return DocumentRejected(
        f"The document is too long. The limit is {config.MAX_DOCUMENT_PAGES} pages "
        f"or {config.MAX_TEXT_CHARACTERS:,} characters."
    )
