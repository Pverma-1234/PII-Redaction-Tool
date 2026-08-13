import sys

from collections import defaultdict

from main import extract_document_text
from src.detector import PIIDetector


INPUT_FILE = "input/Red Herring Prospectus.docx"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    print("Loading document...")
    text = extract_document_text(INPUT_FILE)

    print("Loading spaCy...")
    detector = PIIDetector(spacy_model="en_core_web_sm")

    print("Detecting...")
    matches = detector.detect_all(text)

    grouped = defaultdict(list)

    for match in matches:
        if match.text not in grouped[match.category]:
            grouped[match.category].append(match.text)

    for category in sorted(grouped):
        print("\n" + "=" * 60)
        print(category)
        print("=" * 60)

        values = grouped[category]

        print("Unique:", len(values))

        for value in values[:50]:
            print(repr(value))


if __name__ == "__main__":
    main()