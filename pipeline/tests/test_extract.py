import io
import json

import pytest
from fpdf import FPDF
from PIL import Image
from pypdf import PdfWriter
from test_handlers import DOCUMENT_KEY, fake_aws

from video_guide import config
from video_guide.extract import DocumentRejected, extract_text, sanitize_text
from video_guide.handlers import steps
from video_guide.quotes import quote_in_document

RAW_KEY = "documents/doc1/raw.txt"


@pytest.fixture
def aws(monkeypatch):
    return fake_aws(monkeypatch)


def pdf_with_text(*pages: str) -> bytes:
    pdf = FPDF()
    pdf.set_font("helvetica", size=12)
    for text in pages:
        pdf.add_page()
        pdf.cell(text=text)
    return bytes(pdf.output())


def image_only_pdf() -> bytes:
    picture = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(picture, format="PNG")
    picture.seek(0)
    pdf = FPDF()
    pdf.add_page()
    pdf.image(picture)
    return bytes(pdf.output())


def test_formats_pdf_text_comes_from_every_page_in_order():
    text = extract_text(
        "guide.pdf",
        pdf_with_text("First page holds a full sentence.", "Second page holds a full sentence."),
    )

    assert text.index("First page") < text.index("Second page")


def test_formats_txt_and_md_keep_their_text():
    assert extract_text("notes.txt", "Texto en español\n".encode()) == "Texto en español\n"
    assert extract_text("notes.md", b"# Title\n\nBody\n") == "# Title\n\nBody\n"


def test_formats_extension_case_does_not_matter():
    assert extract_text("NOTES.MD", b"Body") == "Body"


def test_formats_a_byte_order_mark_is_dropped():
    assert extract_text("notes.txt", b"\xef\xbb\xbfBody") == "Body"


def test_formats_a_pdf_at_the_page_limit_is_accepted():
    pages = ["This page holds a full sentence."] * config.MAX_DOCUMENT_PAGES

    assert "full sentence" in extract_text("long.pdf", pdf_with_text(*pages))


def test_rejects_an_image_only_pdf_as_having_no_text_layer():
    with pytest.raises(DocumentRejected, match="text layer"):
        extract_text("scan.pdf", image_only_pdf())


def test_rejects_a_pdf_over_the_page_limit():
    pages = ["This page holds a full sentence."] * (config.MAX_DOCUMENT_PAGES + 1)

    with pytest.raises(DocumentRejected, match=f"limit is {config.MAX_DOCUMENT_PAGES} pages"):
        extract_text("long.pdf", pdf_with_text(*pages))


def test_rejects_text_over_the_page_limit():
    data = b"a" * (config.MAX_TEXT_CHARACTERS + 1)

    with pytest.raises(DocumentRejected, match=f"limit is {config.MAX_DOCUMENT_PAGES} pages"):
        extract_text("long.txt", data)


def test_rejects_a_file_over_the_size_limit_before_parsing():
    data = b"not a pdf" * config.MAX_DOCUMENT_BYTES

    with pytest.raises(DocumentRejected, match="MB"):
        extract_text("big.pdf", data)


@pytest.mark.parametrize("filename", ["slides.pptx", "document.docx", "noextension"])
def test_rejects_other_formats(filename):
    with pytest.raises(DocumentRejected, match="PDF, TXT or MD"):
        extract_text(filename, b"content")


def test_rejects_a_corrupt_pdf():
    with pytest.raises(DocumentRejected, match="could not be read"):
        extract_text("broken.pdf", b"%PDF-1.7 this is not really a pdf")


def test_rejects_an_encrypted_pdf():
    pdf = FPDF()
    pdf.set_encryption(owner_password="owner", user_password="user")
    pdf.set_font("helvetica", size=12)
    pdf.add_page()
    pdf.cell(text="Secret")

    with pytest.raises(DocumentRejected, match="password"):
        extract_text("locked.pdf", bytes(pdf.output()))


def test_rejects_text_that_is_not_utf8():
    with pytest.raises(DocumentRejected, match="UTF-8"):
        extract_text("latin.txt", "español".encode("latin-1"))


@pytest.mark.parametrize("data", [b"", b"   \n\t  "])
def test_rejects_an_empty_text_file(data):
    with pytest.raises(DocumentRejected, match="empty"):
        extract_text("empty.txt", data)


def test_rejects_a_pdf_with_too_much_text_for_its_pages(monkeypatch):
    monkeypatch.setattr(config, "MAX_TEXT_CHARACTERS", 50)
    data = pdf_with_text(
        "This page holds a sentence that is well over the limit set for this test."
    )

    with pytest.raises(DocumentRejected, match="too long"):
        extract_text("dense.pdf", data)


def test_rejects_a_pdf_with_no_pages():
    buffer = io.BytesIO()
    PdfWriter().write(buffer)

    with pytest.raises(DocumentRejected):
        extract_text("empty.pdf", buffer.getvalue())


# The ingest stage: one entry point per branch, then one shared sanitize step.


@pytest.mark.parametrize(
    ("raw", "clean"),
    [("Guía", "Guía"), ("Ångström", "Ångström")],
)
def test_sanitize_composes_unicode_to_nfc(raw, clean):
    assert sanitize_text(raw) == clean


def test_sanitize_removes_control_characters_but_keeps_newlines_and_tabs():
    assert sanitize_text("a\x00b\x07c\td\ne\x1b[0m\x7f\x85") == "abc\td\ne[0m"


def test_sanitize_turns_every_line_ending_into_a_newline():
    assert sanitize_text("a\r\nb\rc\nd") == "a\nb\nc\nd"


def test_sanitize_collapses_three_or_more_newlines_into_one_blank_line():
    assert sanitize_text("a\n\n\n\nb\n\n\nc\n\nd\ne") == "a\n\nb\n\nc\n\nd\ne"


def test_sanitize_strips_the_spaces_that_end_a_line():
    assert sanitize_text("a  \n  b c  \nd ") == "a\n  b c\nd"


def test_sanitize_changes_nothing_else():
    text = "  “Citas”, «comillas» y 'rayas' — pala-\nbra MAYÚSCULAS  dos  espacios\tTab\n"

    assert sanitize_text(text) == text


RAW_DOCUMENTS = {
    "guide.txt": (
        b"T\xc3\xadtulo\r\n\r\n\r\nPruebas primero, siempre.  \r\nCada cambio\x07 guarda su "
        b"evidencia.\r\n",
        "Título\n\nPruebas primero, siempre.\nCada cambio guarda su evidencia.\n",
    ),
    "guide.md": (
        "# Guía\n\n\n\n- Pruebas primero, siempre. \n- Cada cambio guarda su evidencia.\n".encode(),
        "# Guía\n\n- Pruebas primero, siempre.\n- Cada cambio guarda su evidencia.\n",
    ),
    "guide.pdf": (
        pdf_with_text("Pruebas primero, siempre.", "Cada cambio guarda su evidencia."),
        "Pruebas primero, siempre.\n\nCada cambio guarda su evidencia.",
    ),
}
BRANCHES = {".txt": "ingest_text", ".md": "ingest_text", ".pdf": "ingest_pdf"}


def ingest(aws, filename):
    """Store the upload, run its branch and then sanitize, as the workflow's Choice will."""
    key = f"uploads/doc1/{filename}"
    aws["s3"].objects[key] = RAW_DOCUMENTS[filename][0]
    branch = getattr(steps, BRANCHES[filename[filename.rindex(".") :]])
    raw_state = branch({"document_key": key}, None)
    return raw_state, steps.sanitize(raw_state, None)


@pytest.mark.parametrize("filename", RAW_DOCUMENTS)
def test_branches_each_extract_and_sanitize_to_the_expected_text(aws, filename):
    raw_state, state = ingest(aws, filename)

    key = f"uploads/doc1/{filename}"
    assert raw_state == {"document_key": key, "document_id": "doc1", "raw_key": RAW_KEY}
    assert state == {
        "document_key": key,
        "document_id": "doc1",
        "text_key": "documents/doc1/text.txt",
    }
    assert aws["s3"].objects["documents/doc1/text.txt"].decode() == RAW_DOCUMENTS[filename][1]


@pytest.mark.parametrize("filename", RAW_DOCUMENTS)
def test_branches_write_the_ingest_fragment_the_api_reads(aws, filename):
    _, state = ingest(aws, filename)

    fragment = json.loads(aws["s3"].objects["documents/doc1/meta/ingest.json"])
    assert fragment["stage"] == "ingest"
    assert fragment["data"] == {
        "source_document": state["document_key"],
        "extension": filename.rsplit(".", 1)[1],
        "characters": len(RAW_DOCUMENTS[filename][1]),
    }


QUOTES = {
    # The bell inside "Cada cambio" hides that phrase from a quote until sanitize removes it.
    "guide.txt": ["Pruebas primero, siempre.", "guarda su evidencia."],
    "guide.md": ["Pruebas primero, siempre.", "Cada cambio guarda su evidencia."],
    "guide.pdf": ["Pruebas primero, siempre.", "siempre. Cada cambio guarda"],
}


@pytest.mark.parametrize("filename", RAW_DOCUMENTS)
def test_a_quote_found_in_the_raw_text_is_still_found_after_sanitize(aws, filename):
    ingest(aws, filename)
    raw = aws["s3"].objects[RAW_KEY].decode()
    clean = aws["s3"].objects["documents/doc1/text.txt"].decode()

    for quote in QUOTES[filename]:
        assert quote_in_document(quote, raw)
        assert quote_in_document(quote, clean)


def test_a_quote_the_model_writes_in_nfc_matches_a_document_stored_decomposed(aws):
    # The model reads the sanitized text, so its quotes compose the accents the way it does.
    ingest(aws, "guide.md")

    assert quote_in_document(
        "# Guía - Pruebas", aws["s3"].objects["documents/doc1/text.txt"].decode()
    )


@pytest.mark.parametrize(
    ("filename", "data", "error"),
    [
        ("latin.txt", "español".encode("latin-1"), "UTF-8"),
        ("empty.md", b"  \n\t ", "empty"),
        ("big.pdf", b"x" * (config.MAX_DOCUMENT_BYTES + 1), "MB"),
        ("big.txt", b"x" * (config.MAX_DOCUMENT_BYTES + 1), "MB"),
        ("scan.pdf", image_only_pdf(), "text layer"),
        ("broken.pdf", b"%PDF-1.7 not really", "could not be read"),
    ],
)
def test_branches_reject_what_they_can_detect_and_store_nothing(aws, filename, data, error):
    key = f"uploads/doc1/{filename}"
    aws["s3"].objects[key] = data
    branch = getattr(steps, BRANCHES[filename[filename.rindex(".") :]])

    with pytest.raises(DocumentRejected, match=error):
        branch({"document_key": key}, None)

    assert [k for k in aws["s3"].objects if k.startswith("documents/")] == []


@pytest.mark.parametrize("raw", ["\x00\x01\x02", "\r\n  \x07  "])
def test_sanitize_rejects_a_text_left_empty_and_writes_nothing(aws, raw):
    aws["s3"].objects[RAW_KEY] = raw.encode()
    state = {"document_key": "uploads/doc1/guide.txt", "document_id": "doc1", "raw_key": RAW_KEY}

    with pytest.raises(DocumentRejected, match="empty"):
        steps.sanitize(state, None)

    assert set(aws["s3"].objects) == {DOCUMENT_KEY, RAW_KEY}


def test_sanitize_applies_the_character_limit_to_the_sanitized_text(aws, monkeypatch):
    monkeypatch.setattr(config, "MAX_TEXT_CHARACTERS", 9)
    state = {"document_key": "uploads/doc1/guide.txt", "document_id": "doc1", "raw_key": RAW_KEY}
    # Twelve characters raw, nine once the line ending and the trailing spaces go.
    aws["s3"].objects[RAW_KEY] = b"abcd  \r\nefgh"

    assert steps.sanitize(state, None)["text_key"] == "documents/doc1/text.txt"

    aws["s3"].objects[RAW_KEY] = b"abcde\r\nefgh"
    with pytest.raises(DocumentRejected, match="too long"):
        steps.sanitize(state, None)


def test_docx_is_rejected_with_a_clear_message_before_any_other_call(aws):
    aws["s3"].objects["uploads/doc1/informe.docx"] = b"PK\x03\x04 a Word file"
    before = dict(aws["s3"].objects)

    def no_read(**_):
        raise AssertionError("The docx branch read the upload")

    aws["s3"].get_object = no_read

    with pytest.raises(DocumentRejected, match=r"Word \(\.docx\) files are not supported yet"):
        steps.ingest_docx({"document_key": "uploads/doc1/informe.docx"}, None)

    assert aws["s3"].objects == before
    assert aws["bedrock-runtime"].calls == 0


def test_extract_with_docx_gives_the_same_clear_message():
    with pytest.raises(DocumentRejected, match="PDF, TXT or MD"):
        extract_text("informe.docx", b"PK\x03\x04")
