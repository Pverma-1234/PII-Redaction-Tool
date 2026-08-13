import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document
from src.detector import PIIDetector


ORIGINAL = "input/Red Herring Prospectus.docx"
REDACTED = "output/Red_Herring_Prospectus_redacted.docx"


def extract_all_text(path):
    doc = Document(path)
    parts = []

    # Paragraphs
    for p in doc.paragraphs:
        parts.append(p.text)

    # Tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)

    # Headers / footers
    for section in doc.sections:
        for p in section.header.paragraphs:
            parts.append(p.text)

        for p in section.footer.paragraphs:
            parts.append(p.text)

    return "\n".join(parts)


def main():
    print("Loading detector...")
    detector = PIIDetector(spacy_model="en_core_web_sm")

    print("Extracting original document...")
    original_text = extract_all_text(ORIGINAL)

    print("Detecting original PII...")
    original_matches = detector.detect_all(original_text)

    print("Extracting redacted document...")
    redacted_text = extract_all_text(REDACTED)

    residual = []

    seen = set()

    for match in original_matches:
        value = match.text.strip()

        if not value:
            continue

        key = (match.category, value.lower())

        if key in seen:
            continue

        seen.add(key)

        if value in redacted_text:
            residual.append(
                (match.category, value)
            )

    print("\n" + "=" * 70)
    print("RESIDUAL ORIGINAL PII CHECK")
    print("=" * 70)

    if not residual:
        print("No original PII values remain exactly in the redacted document.")
        return

    print(f"Residual original PII values: {len(residual)}\n")

    from collections import Counter

    counts = Counter(category for category, _ in residual)

    print("By category:")
    for category, count in sorted(counts.items()):
        print(f"  {category:<15} {count}")

    print("\nExamples:")
    for category, value in residual[:100]:
        print(f"[{category}] {value}")


if __name__ == "__main__":
    main()