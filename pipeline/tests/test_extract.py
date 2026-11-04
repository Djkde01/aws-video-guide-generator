import io

import pytest
from fpdf import FPDF
from PIL import Image
from pypdf import PdfWriter

from video_guide import config
from video_guide.extract import DocumentRejected, extract_text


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
