"""
generate_ground_truth.py — Bootstrap and triage a ground-truth annotation file.

This script runs the detector on the input document, extracts unique (text, category) candidates,
and triages each candidate into one of three statuses:
  - "auto_accepted" : High-confidence deterministic PII (is_pii = True, reviewed = True)
  - "rejected"      : High-confidence non-PII / false positive (is_pii = False, reviewed = True)
  - "manual_review" : Ambiguous candidate requiring human verification (reviewed = False)

Usage
-----
    python evaluation/generate_ground_truth.py
    python evaluation/generate_ground_truth.py --overwrite
"""

import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime

# project root on path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from src.detector import PIIDetector


REVIEW_INSTRUCTIONS = (
    "Candidates are triaged into status: 'auto_accepted', 'rejected', or 'manual_review'.\n"
    "Run `python evaluation/review_ground_truth.py` to inspect and classify remaining 'manual_review' items.\n"
    "Only items with reviewed=true and status in ['auto_accepted', 'manually_accepted'] count as ground-truth positives."
)


def classify_candidate(text: str, category: str, context: str) -> tuple[str, bool, bool]:
    """
    Returns (status, is_pii, reviewed)
      - status: "auto_accepted", "rejected", or "manual_review"
      - is_pii: True / False
      - reviewed: True / False
    """
    text_clean = text.strip()
    text_lower = text_clean.lower()

    # 1. Deterministic Regex PII
    if category == "EMAIL":
        if re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", text_clean):
            return "auto_accepted", True, True
        return "manual_review", True, False

    if category == "PHONE":
        digits = re.sub(r"\D", "", text_clean)
        if len(digits) >= 10:
            return "auto_accepted", True, True
        if len(digits) < 7:
            return "rejected", False, True
        return "manual_review", True, False

    if category == "SSN":
        if re.match(r"^\d{3}-\d{2}-\d{4}$", text_clean):
            return "auto_accepted", True, True
        return "manual_review", True, False

    if category == "CREDIT_CARD":
        clean_card = re.sub(r"[\s-]", "", text_clean)
        if clean_card.isdigit() and 13 <= len(clean_card) <= 19:
            return "auto_accepted", True, True
        return "manual_review", True, False

    if category == "IP":
        if re.match(r"^(?:\d{1,3}\.){3}\d{1,3}$", text_clean):
            return "auto_accepted", True, True
        return "manual_review", True, False

    if category == "DOB":
        if any(kw in context.lower() for kw in ["dob", "date of birth", "born", "birth date"]):
            return "auto_accepted", True, True
        return "manual_review", True, False

    # 2. ADDRESS Triage
    if category == "ADDRESS":
        has_metrics = len(re.findall(r"\b\d+[\.,]\d+%\b|\b\d{1,3}(?:,\d{3})+\b", text_clean)) >= 2 or "%" in text_clean
        has_product_terms = any(w in text_lower for w in ["magnet", "winding", "wire", "specialised", "capacity", "utilization", "installed"])
        has_row_index = bool(re.match(r"^\d+\s*\n", text_clean))

        if has_metrics or has_product_terms or has_row_index or len(text_clean) > 300:
            return "rejected", False, True

        has_pin = bool(re.search(r"\b[1-9][0-9]{5}\b|\b[1-9][0-9]{2}\s[0-9]{3}\b", text_clean))
        address_markers = [
            "plot", "flat", "unit", "building", "floor", "wing", "tower", "road", "marg", "street",
            "lane", "nagar", "colony", "sector", "village", "taluka", "district", "pune", "mumbai",
            "maharashtra", "industrial park", "near", "opp", "complex", "office", "registered office"
        ]
        has_marker = any(m in text_lower for m in address_markers)

        if has_pin and has_marker:
            return "auto_accepted", True, True
        if not has_pin and not has_marker:
            return "rejected", False, True
        return "manual_review", True, False

    # 3. ORG Triage
    if category == "ORG":
        org_reject_terms = [
            "equity share", "capital reserve", "diluted eps", "bonus issue", "executive directors",
            "financial information", "proposed capital expenditure", "securities limited", "services tax&",
            "company", "board", "offer", "capital structure", "rakhi girija shetty", "ganesh prasad",
            "draft red herring prospectus", "statement of", "restated summary", "summary of"
        ]
        if any(term == text_lower for term in org_reject_terms):
            return "rejected", False, True

        company_suffixes = ["limited", "ltd", "private limited", "pvt ltd", "llp", "bank", "corporation", "trust", "inc", "corp"]
        has_company_suffix = any(suf in text_lower for suf in company_suffixes)
        descriptors = {"securities", "services", "financial", "capital", "investment", "management", "tax", "advisory", "holdings", "group", "park", "trust", "limited", "ltd", "private", "pvt", "llp", "inc", "corp", "company", "co", "corporation", "plc"}
        words = [w for w in re.findall(r"\b[A-Za-z]+\b", text_clean)]
        non_descriptors = [w for w in words if w.lower() not in descriptors]

        if has_company_suffix and len(non_descriptors) >= 1:
            return "auto_accepted", True, True
        if len(words) <= 1 and not has_company_suffix:
            return "rejected", False, True
        return "manual_review", True, False

    # 4. PERSON Triage
    if category == "PERSON":
        person_rejects = [
            "waterloo industrial", "bandra east", "bapat marg", "marg backbay reclamation churchgate",
            "share transfer agents", "tanishq showroom", "kubera chambers opp", "sancheti hospital shivajinagar",
            "listing sebi bhavan", "widely circulated marathi daily newspaper", "acknowledgement slip",
            "share transfer", "upi circulars", "wilful defaulter", "bill", "air conditioning",
            "high voltage direct", "mega volt-amperes", "securities", "financial", "capital",
            "proposed capital expenditure", "executive directors", "financial information",
            "bonus issue", "diluted eps", "equity share", "company secretary", "compliance officer"
        ]
        if text_lower in person_rejects:
            return "rejected", False, True

        words = text_clean.split()
        non_person_words = {"industrial", "hospital", "showroom", "chambers", "bhavan", "bapat", "marg", "east", "reclamation", "agents", "newspaper", "slip", "circulars", "defaulter", "bill", "conditioning", "voltage", "amperes", "limited", "ltd", "inc", "corp", "llp", "plc", "tax", "services", "company", "board", "issue", "share", "eps", "capital", "expenditure", "bank", "house", "road", "street", "building"}

        if any(w.lower() in non_person_words for w in words):
            return "rejected", False, True

        if 2 <= len(words) <= 4 and all(w[0].isupper() and w.isalpha() for w in words):
            return "auto_accepted", True, True

        if len(words) == 1 and not (text_clean[0].isupper() and text_clean.isalpha()):
            return "rejected", False, True

        return "manual_review", True, False

    return "manual_review", True, False


def extract_text_blocks(docx_path: str) -> list:
    """Return list of (source_type, block_text) from the document."""
    from docx import Document
    doc = Document(docx_path)
    blocks = []
    for para in doc.paragraphs:
        if para.text.strip():
            blocks.append(("paragraph", para.text))
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    blocks.append(("table_cell", cell.text))
    return blocks


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bootstrap and triage a ground-truth annotation file from detector output.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--input",     "-i", default=config.INPUT_FILE)
    parser.add_argument("--output",    "-o", default=config.GROUND_TRUTH_FILE)
    parser.add_argument("--model",     "-m", default=config.SPACY_MODEL)
    parser.add_argument("--limit",           type=int, default=None,
                        help="Max items per category (None = unlimited).")
    parser.add_argument("--overwrite",       action="store_true",
                        help="Overwrite an existing ground-truth file.")
    args = parser.parse_args()

    if os.path.exists(args.output) and not args.overwrite:
        print(f"Ground-truth file already exists: {args.output}")
        print("Use --overwrite to regenerate it.")
        sys.exit(0)

    # Load detector
    print(f"Loading spaCy model '{args.model}' …", end=" ", flush=True)
    try:
        detector = PIIDetector(spacy_model=args.model)
    except OSError as exc:
        print(f"\nERROR: {exc}")
        sys.exit(1)
    print("done")

    # Extract blocks
    print(f"Extracting text from: {args.input} …", end=" ", flush=True)
    blocks = extract_text_blocks(args.input)
    print(f"{len(blocks)} blocks")

    # Detect — collect unique (normalised_text, category) pairs with context
    print("Running detection & triaging candidates …")
    seen: dict = {}

    for source_type, block_text in blocks:
        for m in detector.detect_all(block_text):
            key = (m.text.strip().lower(), m.category)
            if key in seen:
                continue
            ctx_s = max(0, m.start - 60)
            ctx_e = min(len(block_text), m.end + 60)
            context = "…" + block_text[ctx_s:ctx_e] + "…"

            status, is_pii, reviewed = classify_candidate(m.text, m.category, context)

            seen[key] = {
                "id":               str(uuid.uuid4()),
                "text":             m.text.strip(),
                "category":         m.category,
                "context":          context,
                "source":           source_type,
                "is_pii":           is_pii,
                "reviewed":         reviewed,
                "status":           status,
                "reviewer_comment": "Auto-triaged by generate_ground_truth.py" if reviewed else None,
            }

    by_cat: dict = {}
    for item in seen.values():
        by_cat.setdefault(item["category"], []).append(item)

    final_items = []
    for cat in sorted(by_cat):
        subset = by_cat[cat]
        if args.limit:
            subset = subset[: args.limit]
        final_items.extend(subset)

    auto_accepted_count = sum(1 for i in final_items if i.get("status") == "auto_accepted")
    rejected_count = sum(1 for i in final_items if i.get("status") == "rejected")
    manual_review_count = sum(1 for i in final_items if i.get("status") == "manual_review")

    all_fully_reviewed = (manual_review_count == 0)

    output = {
        "metadata": {
            "WARNING": (
                "BOOTSTRAPPED & TRIAGED GROUND TRUTH. Review remaining items with "
                "status='manual_review' using evaluation/review_ground_truth.py."
            ),
            "review_instructions": REVIEW_INSTRUCTIONS,
            "source_document":     os.path.basename(args.input),
            "spacy_model":         args.model,
            "created_at":          datetime.now().isoformat(),
            "reviewed":            all_fully_reviewed,
            "total_items":         len(final_items),
            "auto_accepted_count": auto_accepted_count,
            "rejected_count":      rejected_count,
            "manual_review_count": manual_review_count,
        },
        "items": final_items,
    }

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 60)
    print("  GROUND TRUTH BOOTSTRAP & TRIAGE SUMMARY")
    print("=" * 60)
    print(f"Total Candidates Extracted : {len(final_items)}")
    print(f"  • Auto Accepted (is_pii=True)  : {auto_accepted_count}")
    print(f"  • Rejected False Positives     : {rejected_count}")
    print(f"  • Remaining Manual Review      : {manual_review_count}")
    print("=" * 60 + "\n")

    print(f"Ground-truth file saved to: {args.output}\n")


if __name__ == "__main__":
    main()
