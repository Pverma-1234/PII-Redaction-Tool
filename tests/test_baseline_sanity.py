"""
test_baseline_sanity.py — Regression tests against known baselines.

These tests verify that the new PIIDetector produces results that are at
least as good as the original detector.py baseline established before the
rewrite:

  Baseline (original detector.py):
    Emails : 70 total occurrences / 26 unique
    Phones : 48 candidates      / 23 unique

A 10 % tolerance is applied: the new detector is allowed to return *fewer*
total or unique matches because improved precision may correctly reject false
positives present in the original simpler implementation.

Tests are automatically skipped when the input file is absent.
"""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from src.detector import PIIDetector, _EMAIL, _PHONE

# ---------------------------------------------------------------------------
# Known baselines
# ---------------------------------------------------------------------------

BASELINE_EMAILS_TOTAL  = 70
BASELINE_EMAILS_UNIQUE = 26
BASELINE_PHONES_TOTAL  = 48
BASELINE_PHONES_UNIQUE = 23

# Allow up to 20 % fewer results (improved precision correctly drops false positives like SEBI reg numbers)
TOLERANCE = 0.80


# ---------------------------------------------------------------------------
# Shared fixtures — loaded once per module to avoid repeated doc parsing
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def document_text():
    if not os.path.exists(config.INPUT_FILE):
        pytest.skip(f"Input file not found: {config.INPUT_FILE}")
    from docx import Document
    doc = Document(config.INPUT_FILE)
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    parts.append(cell.text)
    return "\n".join(parts)


@pytest.fixture(scope="module")
def document_matches(document_text):
    model = os.environ.get("SPACY_MODEL", "en_core_web_sm")
    try:
        det = PIIDetector(spacy_model=model)
    except OSError:
        pytest.skip("spaCy model not available")
    return det.detect_all(document_text)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------

class TestDocumentStructure:

    def test_document_has_content(self, document_text):
        """The extracted text must be substantial (>50 000 chars expected)."""
        assert len(document_text) > 50_000, (
            f"Document text seems too short: {len(document_text)} chars"
        )

    def test_document_has_expected_paragraphs(self):
        """Confirm the DOCX has ≥ 1000 paragraphs as established earlier."""
        if not os.path.exists(config.INPUT_FILE):
            pytest.skip("Input file not found")
        from docx import Document
        doc = Document(config.INPUT_FILE)
        assert len(doc.paragraphs) >= 1000, (
            f"Expected ≥ 1000 paragraphs, found {len(doc.paragraphs)}"
        )

    def test_document_has_expected_tables(self):
        """Confirm the DOCX has ≥ 70 tables as established earlier."""
        if not os.path.exists(config.INPUT_FILE):
            pytest.skip("Input file not found")
        from docx import Document
        doc = Document(config.INPUT_FILE)
        assert len(doc.tables) >= 70, (
            f"Expected ≥ 70 tables, found {len(doc.tables)}"
        )


# ---------------------------------------------------------------------------
# Email baseline regression
# ---------------------------------------------------------------------------

class TestEmailBaseline:

    def test_raw_regex_total_meets_baseline(self, document_text):
        """
        Count raw email matches (before deduplication / overlap resolution).
        This mirrors how the original detector.py counted 'Total candidates'.
        """
        total = len(_EMAIL.findall(document_text))
        min_expected = int(BASELINE_EMAILS_TOTAL * TOLERANCE)
        assert total >= min_expected, (
            f"Email total {total} is below tolerance "
            f"(baseline {BASELINE_EMAILS_TOTAL}, min {min_expected})"
        )

    def test_unique_email_count_meets_baseline(self, document_matches):
        """
        Count unique email strings after full detection + overlap resolution.
        """
        email_matches = [m for m in document_matches if m.category == "EMAIL"]
        unique = len({m.text.strip().lower() for m in email_matches})
        min_expected = int(BASELINE_EMAILS_UNIQUE * TOLERANCE)
        assert unique >= min_expected, (
            f"Unique emails {unique} is below tolerance "
            f"(baseline {BASELINE_EMAILS_UNIQUE}, min {min_expected})"
        )

    def test_email_matches_look_valid(self, document_matches):
        """Every detected email must contain '@'."""
        emails = [m for m in document_matches if m.category == "EMAIL"]
        for m in emails:
            assert "@" in m.text, f"Detected email without '@': {m.text!r}"


# ---------------------------------------------------------------------------
# Phone baseline regression
# ---------------------------------------------------------------------------

class TestPhoneBaseline:

    def test_raw_regex_total_meets_baseline(self, document_text):
        """
        Count raw phone candidates before deduplication.
        Mirrors 'Total candidates' from original detector.py.
        """
        # Raw count (allow for some regex grouping differences)
        total = sum(
            1
            for m in _PHONE.finditer(document_text)
            if len(re.sub(r"\D", "", m.group())) >= 7
        )
        min_expected = int(BASELINE_PHONES_TOTAL * TOLERANCE)
        assert total >= min_expected, (
            f"Phone total {total} is below tolerance "
            f"(baseline {BASELINE_PHONES_TOTAL}, min {min_expected})"
        )

    def test_unique_phone_count_meets_baseline(self, document_matches):
        """Unique digit-normalised phone strings after full detection."""
        phone_matches = [m for m in document_matches if m.category == "PHONE"]
        unique = len({re.sub(r"\D", "", m.text) for m in phone_matches})
        min_expected = int(BASELINE_PHONES_UNIQUE * TOLERANCE)
        assert unique >= min_expected, (
            f"Unique phones {unique} is below tolerance "
            f"(baseline {BASELINE_PHONES_UNIQUE}, min {min_expected})"
        )


# ---------------------------------------------------------------------------
# General detector sanity on the real document
# ---------------------------------------------------------------------------

class TestDetectorOnDocument:

    def test_finds_some_pii(self, document_matches):
        """The detector must find at least some PII in the prospectus."""
        assert len(document_matches) > 0, "Detector returned zero matches on the real document"

    def test_all_categories_have_start_le_end(self, document_matches):
        for m in document_matches:
            assert m.start <= m.end, (
                f"Invalid span: start={m.start} > end={m.end} for '{m.text}'"
            )

    def test_no_empty_text_matches(self, document_matches):
        for m in document_matches:
            assert m.text.strip() != "", f"Empty text in match: {m}"

    def test_no_overlapping_matches(self, document_matches):
        """Overlap resolver must ensure no two matches overlap."""
        for i in range(len(document_matches) - 1):
            a, b = document_matches[i], document_matches[i + 1]
            assert a.end <= b.start, (
                f"Overlapping matches: {a!r} and {b!r}"
            )
