"""Which lines of a document become requirements."""
from app.routers.ingest import Anchor, _detect_requirements_regex


def detect(text):
    chunks = [
        {"text": line.strip(), "anchor": Anchor(kind="line", value=i + 1)}
        for i, line in enumerate(text.strip().splitlines()) if line.strip()
    ]
    return {r["id"]: r["text"] for r in _detect_requirements_regex(chunks)}


def test_common_id_formats():
    text = "\n".join(f"{i}: The system shall work." for i in
                     ("REQ-001", "FSR-1.2", "SYS-REQ-042", "HMI-7", "CAN-12", "NFR-3", "US-45", "PROJ-9", "[ABC-5]"))
    assert list(detect(text)) == ["REQ-001", "FSR-1.2", "SYS-REQ-042", "HMI-7", "CAN-12", "NFR-3", "US-45", "PROJ-9", "ABC-5"]


def test_section_numbers():
    assert list(detect("3.1.1 The brakes shall act.\n3.1.2 The delay shall be 2.5 s.")) == ["3.1.1", "3.1.2"]


def test_numbers_and_standards_are_not_ids():
    found = detect("""
        REQ-001: The brakes shall act quickly.
        The delay is at most 2.5 seconds.
        2.5 seconds is measured at 20 degrees.
        Messages use UTF-8 and AES-256.
        The driver can 3 times retry.
        REQ-002: The horn shall sound.
    """)
    assert list(found) == ["REQ-001", "REQ-002"]
    assert found["REQ-001"].endswith("retry.")


def test_document_without_ids_gives_one_requirement_per_sentence():
    found = detect("""
        Introduction to the system
        The brakes shall act within the defined delay time.
        This applies on wet roads.
        The display shall show the speed at all times.
    """)
    assert found == {
        "AUTO-0001": "The brakes shall act within the defined delay time. This applies on wet roads.",
        "AUTO-0002": "The display shall show the speed at all times.",
    }
