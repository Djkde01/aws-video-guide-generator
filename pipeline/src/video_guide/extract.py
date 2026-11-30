"""Turn an uploaded PDF, TXT or MD file into plain text. Uploads are untrusted input.

Ingest is one branch per extension, each with the rejections only it can detect, and one
sanitize step that every branch ends in. Later stages, and the quote check, read its text.
"""

import io
import pathlib
import re
import unicodedata
from collections.abc import Callable

from pypdf import PdfReader

from video_guide import config

# Below this average, a PDF is treated as scanned, since there is no OCR.
MIN_CHARACTERS_PER_PAGE = 20
FORMATS = "Upload a PDF, TXT or MD file."
DOCX_REJECTED = f"Word (.docx) files are not supported yet. {FORMATS}"
# Every control character but tab (\x09) and newline (\x0a).
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
TRAILING_SPACES = re.compile(r" +$", re.MULTILINE)
BLANK_LINES = re.compile(r"\n{3,}")


class DocumentRejected(Exception):
    """The document cannot be used. The message is safe to show to the presenter."""


def extension_of(filename: str) -> str:
    return pathlib.PurePath(filename).suffix.lower()


def extract_text(filename: str, data: bytes) -> str:
    """Extract and sanitize in one call: what the ingest branches and sanitize do in turn."""
    return clean_text(branch_of(filename)(data))


def branch_of(filename: str) -> Callable[[bytes], str]:
    branches = {
        ".txt": extract_plain_text,
        ".md": extract_plain_text,
        ".pdf": extract_pdf,
        ".docx": reject_docx,
    }
    branch = branches.get(extension_of(filename))
    if branch is None:
        raise DocumentRejected(FORMATS)
    return branch


def _check_size(data: bytes) -> None:
    if len(data) > config.MAX_DOCUMENT_BYTES:
        limit_mb = config.MAX_DOCUMENT_BYTES // (1024 * 1024)
        raise DocumentRejected(f"The file is too large. The limit is {limit_mb} MB.")


def extract_plain_text(data: bytes) -> str:
    _check_size(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentRejected("The text file must be encoded as UTF-8.") from error
    if not text.strip():
        raise DocumentRejected("The document is empty.")
    return text


def extract_pdf(data: bytes) -> str:
    _check_size(data)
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
    return text


def reject_docx(_data: bytes) -> str:
    raise DocumentRejected(DOCX_REJECTED)


def sanitize_text(text: str) -> str:
    """Normalize what a reader cannot see, and nothing a verbatim quote could hold.

    Each rule is one line, so one can go without touching the others.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = CONTROL.sub("", text)
    text = TRAILING_SPACES.sub("", text)
    return BLANK_LINES.sub("\n\n", text)


def clean_text(raw: str) -> str:
    """The sanitized text, checked as later stages read it."""
    text = sanitize_text(raw)
    if not text.strip():
        raise DocumentRejected("The document is empty.")
    if len(text) > config.MAX_TEXT_CHARACTERS:
        raise _too_long()
    return text


def _too_long() -> DocumentRejected:
    return DocumentRejected(
        f"The document is too long. The limit is {config.MAX_DOCUMENT_PAGES} pages "
        f"or {config.MAX_TEXT_CHARACTERS:,} characters."
    )
