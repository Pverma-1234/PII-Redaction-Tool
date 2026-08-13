"""
redactor.py — DOCX-structure-preserving PII redaction.

Iterates every content location in a python-docx Document object:
  • Body paragraphs      (with per-run formatting preservation)
  • Table cells          (every paragraph in every cell, cross-run aware)
  • Section headers      (default, first-page, even-page)
  • Section footers      (default, first-page, even-page)

Replacement strategy per container (paragraph or cell)
------------------------------------------------------
1. Build the container's full text from its runs and track which run/char
   each position belongs to (char_map).
2. Detect PII in the combined full text (and supplement with known document PII).
3. Apply replacements right-to-left so earlier offsets stay valid.
4. For each replacement:
     a. Single-run span  →  replace inline; run formatting preserved.
     b. Multi-run span   →  write (pre + fake + post) into the first
        affected run, clear subsequent runs that were part of the span.
        Runs that appear *before* the first affected run are untouched.
"""

import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from docx import Document

from src.detector import PIIDetector, PIIMatch
from src.faker_registry import FakerRegistry


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

@dataclass
class RedactionReport:
    total_matches: int = 0
    by_category: Dict[str, int] = field(default_factory=dict)
    paragraphs_modified: int = 0
    table_cells_modified: int = 0

    def increment(self, category: str) -> None:
        self.total_matches += 1
        self.by_category[category] = self.by_category.get(category, 0) + 1

    def print_summary(self) -> None:
        print("\n" + "=" * 60)
        print("REDACTION SUMMARY")
        print("=" * 60)
        print(f"Total PII instances redacted : {self.total_matches}")
        print(f"Paragraphs modified          : {self.paragraphs_modified}")
        print(f"Table cells modified         : {self.table_cells_modified}")
        print("\nBy category:")
        for cat, count in sorted(self.by_category.items()):
            print(f"  {cat:<20} {count:>5}")
        print("=" * 60)


# ---------------------------------------------------------------------------
# Public function
# ---------------------------------------------------------------------------

def redact_docx(
    input_path: str,
    output_path: str,
    detector: PIIDetector,
    registry: FakerRegistry,
) -> RedactionReport:
    """
    Read *input_path*, redact all PII, write the result to *output_path*.

    Returns
    -------
    RedactionReport
        Counts of redacted items by category and location.
    """
    doc = Document(input_path)
    report = RedactionReport()

    # Pre-extract full document text to build known PII dictionary for exact cross-cell matching
    full_doc_text = _extract_document_text(input_path)
    doc_matches = detector.detect_all(full_doc_text)
    known_pii: Dict[str, str] = {}
    for m in doc_matches:
        v = m.text.strip()
        if v and len(v) >= 3:
            known_pii[v] = m.category
            registry.get_replacement(v, m.category)

    sorted_known = sorted(known_pii.items(), key=lambda x: -len(x[0]))

    # 1. Body paragraphs
    for para in doc.paragraphs:
        if _redact_container([para], detector, registry, report, sorted_known):
            report.paragraphs_modified += 1

    # 2. Tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if _redact_container(cell.paragraphs, detector, registry, report, sorted_known):
                    report.table_cells_modified += 1

    # 3. Headers and footers
    for section in doc.sections:
        for p in _iter_header_footer_paragraphs(section):
            _redact_container([p], detector, registry, report, sorted_known)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    doc.save(output_path)
    return report


def redact_document(
    input_path: str,
    output_path: str,
    model_name: str = "en_core_web_sm",
    seed: int = 42,
) -> RedactionReport:
    """
    High-level entry point: loads detector & faker, redacts *input_path*,
    and writes redacted document to *output_path*.
    """
    detector = PIIDetector(spacy_model=model_name)
    registry = FakerRegistry(seed=seed)
    return redact_docx(input_path, output_path, detector, registry)



# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _extract_document_text(docx_path: str) -> str:
    """Extract document text for global PII dictionary indexing."""
    doc = Document(docx_path)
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


def _iter_header_footer_paragraphs(section):
    """Yield every paragraph in a section's six header/footer slots."""
    slots = [
        section.header,
        section.first_page_header,
        section.even_page_header,
        section.footer,
        section.first_page_footer,
        section.even_page_footer,
    ]
    for slot in slots:
        try:
            if slot is not None:
                yield from slot.paragraphs
        except Exception:
            pass


def _redact_container(
    paragraphs: List,
    detector: PIIDetector,
    registry: FakerRegistry,
    report: RedactionReport,
    sorted_known: List[Tuple[str, str]] = None,
) -> bool:
    """
    Detect and replace PII in a container of paragraphs (e.g. a paragraph or cell).
    Returns True if the container was modified.
    """
    if not paragraphs:
        return False

    for p in paragraphs:
        if not p.runs and p.text:
            p.add_run(p.text)

    combined_text = ""
    char_map: List[Optional[Tuple[Any, int, int]]] = []

    for p_idx, p in enumerate(paragraphs):
        runs = p.runs
        for r_idx, r in enumerate(runs):
            t = r.text
            if not t:
                continue

            # If run starts with footnote/reference symbols attached to text without space,
            # insert a virtual space in combined_text to allow word-boundary PII matching
            if combined_text and not combined_text[-1].isspace() and re.match(r"^[*\^&#@~†‡]+", t):
                combined_text += " "
                char_map.append(None)

            for c_idx, char in enumerate(t):
                combined_text += char
                char_map.append((p, r_idx, c_idx))

        if p_idx < len(paragraphs) - 1:
            combined_text += "\n"
            char_map.append(None)

    if not combined_text.strip():
        return False

    matches = detector.detect_all(combined_text)

    # Supplement with known document PII matches if present in combined_text
    if sorted_known:
        match_spans = [(m.start, m.end) for m in matches]
        for pii_text, pii_cat in sorted_known:
            if pii_text in combined_text:
                pattern = re.escape(pii_text)
                if pii_text[0].isalnum():
                    pattern = r"\b" + pattern
                if pii_text[-1].isalnum():
                    pattern = pattern + r"\b"
                for pm in re.finditer(pattern, combined_text):
                    s, e = pm.start(), pm.end()
                    if not any(max(s, ms) < min(e, me) for ms, me in match_spans):
                        matches.append(PIIMatch(start=s, end=e, text=pii_text, category=pii_cat))
                        match_spans.append((s, e))

    if not matches:
        return False

    replacements: List[Tuple[int, int, str]] = []
    for m in matches:
        fake = registry.get_replacement(m.text, m.category)
        replacements.append((m.start, m.end, fake))
        report.increment(m.category)

    _apply_cross_run_replacements(paragraphs, char_map, replacements)
    return True


def _apply_cross_run_replacements(
    paragraphs: List,
    char_map: List[Optional[Tuple[Any, int, int]]],
    replacements: List[Tuple[int, int, str]],
) -> None:
    """
    Apply replacements across runs right-to-left, preserving run objects & formatting.
    """
    sorted_reps = sorted(replacements, key=lambda x: -x[0])

    for abs_start, abs_end, fake in sorted_reps:
        if abs_start >= abs_end or abs_start >= len(char_map):
            continue

        first_loc = None
        for i in range(abs_start, min(abs_end, len(char_map))):
            if char_map[i] is not None:
                first_loc = char_map[i]
                break

        last_loc = None
        for i in range(min(abs_end - 1, len(char_map) - 1), abs_start - 1, -1):
            if char_map[i] is not None:
                last_loc = char_map[i]
                break

        if first_loc is None or last_loc is None:
            continue

        first_p, first_r_idx, first_c_offset = first_loc
        last_p, last_r_idx, last_c_offset = last_loc

        first_run = first_p.runs[first_r_idx]
        last_run = last_p.runs[last_r_idx]

        if first_p is last_p and first_r_idx == last_r_idx:
            # Single-run inline replacement
            t = first_run.text
            first_run.text = t[:first_c_offset] + fake + t[last_c_offset + 1:]
        else:
            # Multi-run replacement
            pre = first_run.text[:first_c_offset]
            post = last_run.text[last_c_offset + 1:]
            first_run.text = pre + fake + post
            last_run.text = ""

            cleared = False
            for p in paragraphs:
                for r_idx, r in enumerate(p.runs):
                    if p is first_p and r_idx == first_r_idx:
                        cleared = True
                        continue
                    if p is last_p and r_idx == last_r_idx:
                        cleared = False
                        break
                    if cleared:
                        r.text = ""
