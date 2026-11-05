import pathlib
import re

DEMO_DOC = pathlib.Path(__file__).parents[2] / "samples" / "way-of-working.md"


def test_demo_doc_holds_exactly_the_agreed_sections():
    headings = re.findall(r"^## (.+)$", DEMO_DOC.read_text(), flags=re.MULTILINE)

    assert headings == [
        "Summary",
        "Layers",
        "The task loop",
        "Evidence",
        "Open decisions and risks",
    ]


def test_demo_doc_has_no_local_paths_or_private_project_names():
    text = DEMO_DOC.read_text()

    for private in ("/home/", "~/", "judge-", "veterinary", "Fuse", "Sergio"):
        assert private not in text
