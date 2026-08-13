"""
main.py — CLI entry-point for the PII Redaction Tool.

Usage
-----
    python main.py                               # use defaults from config.py
    python main.py --input path/to/file.docx    # custom input
    python main.py --output path/to/out.docx    # custom output
    python main.py --model en_core_web_sm       # lighter spaCy model
    python main.py --seed 123                   # different fake data
    python main.py --summary-only               # detect only, no DOCX output

Environment variables (alternative to flags):
    SPACY_MODEL=en_core_web_sm python main.py
    FAKER_SEED=99 python main.py
"""

import argparse
import sys
import os
import time

# Allow running from project root without installing as a package
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from src.detector import PIIDetector, detect_and_summarize
from src.faker_registry import FakerRegistry
from src.redactor import redact_docx


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="PII Redaction Tool — redacts PERSON, ORG, ADDRESS, EMAIL, "
                    "PHONE, SSN, CREDIT_CARD, DOB, IP from DOCX files.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--input",  "-i", default=config.INPUT_FILE,
                   help="Path to the input DOCX file.")
    p.add_argument("--output", "-o", default=config.OUTPUT_FILE,
                   help="Path to write the redacted DOCX file.")
    p.add_argument("--model",  "-m", default=config.SPACY_MODEL,
                   help="spaCy model name (sm/md/lg).")
    p.add_argument("--seed",         default=config.FAKER_SEED, type=int,
                   help="Faker seed for reproducible fake data.")
    p.add_argument("--summary-only", action="store_true",
                   help="Print detection summary without writing an output file.")
    return p


# ---------------------------------------------------------------------------
# Helper: extract full text for summary mode
# ---------------------------------------------------------------------------

def extract_document_text(docx_path: str) -> str:
    from docx import Document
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


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    args = build_parser().parse_args()

    banner = "=" * 62
    print(f"\n{banner}")
    print("  PII REDACTION TOOL")
    print(banner)
    print(f"  Input   : {args.input}")
    if not args.summary_only:
        print(f"  Output  : {args.output}")
    print(f"  Model   : {args.model}")
    print(f"  Seed    : {args.seed}")
    print(f"  Mode    : {'summary-only' if args.summary_only else 'full redaction'}")
    print(f"{banner}\n")

    # ---- Check input file exists ----
    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}")
        sys.exit(1)

    # ---- Load spaCy model ----
    print(f"Loading spaCy model '{args.model}' …", end=" ", flush=True)
    t0 = time.time()
    try:
        detector = PIIDetector(spacy_model=args.model)
    except OSError as exc:
        print(f"\nERROR: {exc}")
        sys.exit(1)
    print(f"done ({time.time() - t0:.1f}s)")

    # ---- Summary-only mode ----
    if args.summary_only:
        print("\nExtracting text …", end=" ", flush=True)
        text = extract_document_text(args.input)
        print(f"{len(text):,} chars")

        print("Detecting PII …", end=" ", flush=True)
        t1 = time.time()
        summary = detect_and_summarize(text, detector)
        print(f"done ({time.time() - t1:.1f}s)")

        _print_detection_summary(summary)
        return

    # ---- Full redaction mode ----
    registry = FakerRegistry(seed=args.seed)

    print("Redacting document …", end=" ", flush=True)
    t2 = time.time()
    report = redact_docx(
        input_path=args.input,
        output_path=args.output,
        detector=detector,
        registry=registry,
    )
    elapsed = time.time() - t2
    print(f"done ({elapsed:.1f}s)")

    report.print_summary()
    print(f"\nOutput written to : {args.output}")
    print(f"Fake-replacement cache size: {registry.cache_size()} entries\n")


def _print_detection_summary(summary: dict) -> None:
    """Print a compact detection summary table."""
    print("\n" + "=" * 50)
    print("DETECTION SUMMARY (summary-only mode)")
    print("=" * 50)
    total = 0
    for cat, matches in sorted(summary.items()):
        unique = len({m.text.lower() for m in matches})
        print(f"  {cat:<20} {len(matches):>5} total   {unique:>4} unique")
        total += len(matches)
    print("-" * 50)
    print(f"  {'TOTAL':<20} {total:>5}")
    print("=" * 50 + "\n")


if __name__ == "__main__":
    main()
