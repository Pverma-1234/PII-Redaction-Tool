"""
evaluate.py — Evaluation framework for the PII Redaction Tool.

Computes per-category and overall Precision, Recall, F1, and Accuracy
by comparing the detector's output against a manually reviewed ground-truth
JSON file.

IMPORTANT — ground-truth methodology
--------------------------------------
1. Run ``python evaluation/generate_ground_truth.py`` to bootstrap
   ``evaluation/ground_truth.json`` from the detector's own output.
2. Open that file and manually verify every item:
     • Set ``"reviewed": true`` for each item you have checked.
     • Leave ``"is_pii": true`` for correct detections.
     • Set ``"is_pii": false`` for false positives.
     • Add missed PII as new items with ``"is_pii": true, "reviewed": true``.
3. Only then run this script.  Unreviewed items trigger a warning and
   block execution unless ``--force`` is supplied.

Matching logic
--------------
Matches are compared by *normalised text* (lowercase, collapsed whitespace)
within each category.  Span offsets are not used because the same PII token
can appear in multiple locations.

Metrics definitions
-------------------
TP  — ground-truth positive that the detector found
FP  — detector found it, but it is NOT in the ground-truth positives
        (includes items explicitly marked is_pii=false AND items not in GT)
FN  — ground-truth positive that the detector missed
TN  — ground-truth negative (is_pii=false) that the detector correctly skipped

Accuracy = (TP + TN) / (TP + TN + FP + FN)

Usage
-----
    python evaluate.py                          # use defaults
    python evaluate.py --force                  # run even if GT not fully reviewed
    python evaluate.py --ground-truth path/to/gt.json
"""

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from src.detector import PIIDetector, PIIMatch


# ---------------------------------------------------------------------------
# Ground-truth helpers
# ---------------------------------------------------------------------------

def load_ground_truth(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def check_review_status(gt: dict) -> Tuple[bool, int]:
    """Return (all_reviewed, unreviewed_count)."""
    unreviewed = [
        item for item in gt.get("items", [])
        if not item.get("reviewed", False)
    ]
    return len(unreviewed) == 0, len(unreviewed)


# ---------------------------------------------------------------------------
# Document text extraction
# ---------------------------------------------------------------------------

def extract_text_blocks(docx_path: str) -> List[str]:
    from docx import Document
    doc = Document(docx_path)
    blocks = []
    for para in doc.paragraphs:
        if para.text.strip():
            blocks.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    blocks.append(cell.text)
    return blocks


# ---------------------------------------------------------------------------
# Matching & metrics
# ---------------------------------------------------------------------------

def normalise(text: str) -> str:
    return " ".join(text.lower().split())


ALL_CATEGORIES = [
    "PERSON", "ORG", "ADDRESS", "EMAIL", "PHONE", "SSN", "CREDIT_CARD", "DOB", "IP"
]


def compute_confusion(
    gt_items: List[dict],
    pred_matches: List[PIIMatch],
    category: str = None,
) -> Tuple[int, int, int, int]:
    """
    Return (TP, FP, FN, TN) for a given category (or all categories if None).

    Ground-truth positives  = items with reviewed=True, is_pii=True, status in ['auto_accepted', 'manually_accepted']
    Ground-truth negatives  = items with reviewed=True, status='rejected' or is_pii=False
    Predictions             = detected matches (filtered by category)
    """
    valid_statuses = {"auto_accepted", "manually_accepted"}

    if category:
        gt_pos: Set[str] = {
            normalise(i["text"]) for i in gt_items
            if i.get("reviewed", False) and i.get("is_pii")
            and i.get("status") in valid_statuses and i["category"] == category
        }
        gt_neg: Set[str] = {
            normalise(i["text"]) for i in gt_items
            if i.get("reviewed", False)
            and (not i.get("is_pii") or i.get("status") == "rejected")
            and i["category"] == category
        }
        preds: Set[str] = {
            normalise(m.text) for m in pred_matches if m.category == category
        }
    else:
        gt_pos = {
            normalise(i["text"]) for i in gt_items
            if i.get("reviewed", False) and i.get("is_pii")
            and i.get("status") in valid_statuses
        }
        gt_neg = {
            normalise(i["text"]) for i in gt_items
            if i.get("reviewed", False)
            and (not i.get("is_pii") or i.get("status") == "rejected")
        }
        preds = {normalise(m.text) for m in pred_matches}

    tp = len(preds & gt_pos)
    fp = len(preds & gt_neg) + len(preds - gt_pos - gt_neg)
    fn = len(gt_pos - preds)
    tn = len(gt_neg - preds)
    return tp, fp, fn, tn


def metrics_from_confusion(tp: int, fp: int, fn: int, tn: int) -> dict:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1        = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0 else 0.0
    )
    accuracy  = (
        (tp + tn) / (tp + tn + fp + fn)
        if (tp + tn + fp + fn) > 0 else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall":    round(recall,    4),
        "f1":        round(f1,        4),
        "accuracy":  round(accuracy,  4),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "gt_pos_count": tp + fn,
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_metrics_table(results: dict) -> None:
    header = f"  {'Category':<15} | {'TP':>4} | {'FP':>4} | {'FN':>4} | {'Precision':>9} | {'Recall':>8} | {'F1':>8} | {'Accuracy':>8}"
    sep    = "-" * 78
    print("\n" + "=" * 78)
    print("  EVALUATION RESULTS (MANUALLY REVIEWED GROUND TRUTH)")
    print("=" * 78)
    print(header)
    print(sep)

    for cat in ALL_CATEGORIES:
        if cat not in results:
            continue
        m = results[cat]
        if m["gt_pos_count"] == 0 and m["tp"] == 0 and m["fp"] == 0:
            print(f"  {cat:<15} | Not evaluated on real-document ground truth (0 verified instances)")
        else:
            print(
                f"  {cat:<15} | {m['tp']:>4} | {m['fp']:>4} | {m['fn']:>4} | "
                f"{m['precision']:>9.3f} | {m['recall']:>8.3f} | "
                f"{m['f1']:>8.3f} | {m['accuracy']:>8.3f}"
            )

    if "OVERALL" in results:
        m = results["OVERALL"]
        print(sep)
        print(
            f"  {'OVERALL':<15} | {m['tp']:>4} | {m['fp']:>4} | {m['fn']:>4} | "
            f"{m['precision']:>9.3f} | {m['recall']:>8.3f} | "
            f"{m['f1']:>8.3f} | {m['accuracy']:>8.3f}"
        )
    print("=" * 78)


def save_results(results: dict, output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    payload = {
        "evaluated_at": datetime.now().isoformat(),
        "results": results,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"\nResults saved to : {output_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Evaluate PII detector against a reviewed ground-truth file.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--ground-truth", "-g", default=config.GROUND_TRUTH_FILE)
    p.add_argument("--input",        "-i", default=config.INPUT_FILE)
    p.add_argument("--model",        "-m", default=config.SPACY_MODEL)
    p.add_argument("--output",       "-o", default=config.EVAL_RESULTS_FILE)
    p.add_argument("--force", action="store_true",
                   help="Run even if ground truth has unreviewed items.")
    return p


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()

    print("\n" + "=" * 60)
    print("  PII EVALUATION FRAMEWORK")
    print("=" * 60 + "\n")

    # ---- Load ground truth ----
    if not os.path.exists(args.ground_truth):
        print(f"ERROR: Ground-truth file not found: {args.ground_truth}")
        print("Run:  python evaluation/generate_ground_truth.py")
        sys.exit(1)

    gt = load_ground_truth(args.ground_truth)
    all_reviewed, unreviewed_count = check_review_status(gt)
    gt_items = gt.get("items", [])

    print(f"Ground-truth file  : {args.ground_truth}")
    print(f"Total GT items     : {len(gt_items)}")
    print(f"Unreviewed items   : {unreviewed_count}")
    print(f"Fully reviewed     : {'YES [PASS]' if all_reviewed else 'NO [PENDING]'}\n")

    if not all_reviewed:
        print(
            f"WARNING: {unreviewed_count} items have not been reviewed.\n"
            "Evaluation results calculated from unreviewed data are unreliable.\n"
            f"Edit '{args.ground_truth}' and set \"reviewed\": true for each item.\n"
        )
        if not args.force:
            print("Use --force to run evaluation anyway.\n")
            sys.exit(1)
        print("Proceeding with --force …\n")

    # ---- Load detector ----
    print(f"Loading spaCy model '{args.model}' …", end=" ", flush=True)
    t0 = time.time()
    try:
        detector = PIIDetector(spacy_model=args.model)
    except OSError as exc:
        print(f"\nERROR: {exc}")
        sys.exit(1)
    print(f"done ({time.time() - t0:.1f}s)")

    # ---- Extract document text ----
    print(f"Extracting text from : {args.input} …", end=" ", flush=True)
    blocks = extract_text_blocks(args.input)
    total_chars = sum(len(b) for b in blocks)
    print(f"{len(blocks)} blocks ({total_chars:,} chars)")

    # ---- Run detector ----
    print("Detecting PII …", end=" ", flush=True)
    t1 = time.time()
    pred_matches = []
    for block in blocks:
        pred_matches.extend(detector.detect_all(block))
    print(f"done ({time.time() - t1:.1f}s) — {len(pred_matches)} matches found\n")

    # ---- Compute per-category metrics ----
    categories = sorted({
        *[i["category"] for i in gt_items],
        *[m.category for m in pred_matches],
    })

    results: Dict[str, dict] = {}
    total_tp = total_fp = total_fn = total_tn = 0

    for cat in categories:
        tp, fp, fn, tn = compute_confusion(gt_items, pred_matches, category=cat)
        results[cat] = metrics_from_confusion(tp, fp, fn, tn)
        total_tp += tp
        total_fp += fp
        total_fn += fn
        total_tn += tn

    results["OVERALL"] = metrics_from_confusion(total_tp, total_fp, total_fn, total_tn)

    print_metrics_table(results)
    save_results(results, args.output)

    if not all_reviewed:
        print(
            "\n[WARNING] NOTE: These results include unreviewed ground-truth items.\n"
            "   Complete your manual review and re-run for final, reliable metrics.\n"
        )


if __name__ == "__main__":
    main()
