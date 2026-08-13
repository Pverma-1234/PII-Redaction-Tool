"""
review_ground_truth.py — Interactive CLI tool to manually verify bootstrapped ground-truth PII items.

Only displays candidates with status="manual_review" (or reviewed=False).

Actions:
  [y] Yes  - Genuine PII (is_pii = True, reviewed = True, status = "manually_accepted")
  [n] No   - False positive (is_pii = False, reviewed = True, status = "rejected")
  [c] Cat  - Correct Category (updates category, is_pii = True, reviewed = True, status = "manually_accepted")
  [s] Skip - Skip for now (reviewed remains False, status remains "manual_review")
  [q] Quit - Save progress and exit
"""

import argparse
import json
import os
import sys

VALID_CATEGORIES = [
    "PERSON",
    "ORG",
    "ADDRESS",
    "EMAIL",
    "PHONE",
    "SSN",
    "CREDIT_CARD",
    "DOB",
    "IP",
]


def load_ground_truth(file_path: str) -> dict:
    if not os.path.exists(file_path):
        print(f"Error: Ground truth file not found at {file_path}")
        sys.exit(1)
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_ground_truth(file_path: str, data: dict) -> None:
    items = data.get("items", [])
    auto_acc = sum(1 for i in items if i.get("status") == "auto_accepted")
    man_acc = sum(1 for i in items if i.get("status") == "manually_accepted")
    rej = sum(1 for i in items if i.get("status") == "rejected")
    rem = sum(1 for i in items if i.get("status") == "manual_review" or not i.get("reviewed", False))

    data["metadata"]["total_items"] = len(items)
    data["metadata"]["auto_accepted_count"] = auto_acc
    data["metadata"]["manually_accepted_count"] = man_acc
    data["metadata"]["rejected_count"] = rej
    data["metadata"]["manual_review_count"] = rem
    data["metadata"]["reviewed"] = (rem == 0) and (len(items) > 0)

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def start_review(file_path: str, reset: bool = False):
    data = load_ground_truth(file_path)
    items = data.get("items", [])

    if reset:
        for item in items:
            item["reviewed"] = False
            item["status"] = "manual_review"
            item["is_pii"] = True
            item["reviewer_comment"] = None
        save_ground_truth(file_path, data)
        print("Reset review status for all items.")

    total = len(items)
    auto_acc = sum(1 for i in items if i.get("status") == "auto_accepted")
    man_acc = sum(1 for i in items if i.get("status") == "manually_accepted")
    rejected = sum(1 for i in items if i.get("status") == "rejected")

    to_review = [i for i in items if i.get("status") == "manual_review" or not i.get("reviewed", False)]

    print("=" * 65)
    print("  GROUND TRUTH INTERACTIVE REVIEWER")
    print("=" * 65)
    print(f"File: {file_path}")
    print(f"Total Candidates Extracted : {total}")
    print(f"  • Auto Accepted (is_pii=True)  : {auto_acc}")
    print(f"  • Manually Accepted            : {man_acc}")
    print(f"  • Rejected False Positives     : {rejected}")
    print(f"  • Remaining Manual Review      : {len(to_review)}")
    print("-" * 65)

    if not to_review:
        print("\nAll candidates have been reviewed! Re-run evaluate.py for final metrics.")
        return

    reviewed_in_session = 0

    for idx, item in enumerate(to_review):
        print("\n" + "-" * 65)
        print(f"Item {idx + 1} of {len(to_review)} (Total: {total})")
        print(f"Category : {item.get('category')}")
        print(f"Text     : {repr(item.get('text'))}")
        if item.get("context"):
            print(f"Context  : {item.get('context')}")
        if item.get("source"):
            print(f"Source   : {item.get('source')}")

        while True:
            try:
                choice = input("\nAction [y=PII, n=Not PII, c=Change Cat, s=Skip, q=Quit]: ").strip().lower()
            except (KeyboardInterrupt, EOFError):
                choice = "q"

            if choice == "y":
                item["is_pii"] = True
                item["reviewed"] = True
                item["status"] = "manually_accepted"
                item["reviewer_comment"] = "Manually accepted by reviewer"
                reviewed_in_session += 1
                save_ground_truth(file_path, data)
                print("-> Marked as genuine PII [y]")
                break
            elif choice == "n":
                item["is_pii"] = False
                item["reviewed"] = True
                item["status"] = "rejected"
                item["reviewer_comment"] = "Manually rejected by reviewer"
                reviewed_in_session += 1
                save_ground_truth(file_path, data)
                print("-> Marked as FALSE POSITIVE [n]")
                break
            elif choice == "c":
                print("\nSelect correct category:")
                for i, cat in enumerate(VALID_CATEGORIES, 1):
                    print(f"  {i}. {cat}")
                try:
                    cat_input = input("Enter choice (1-9 or category name): ").strip().upper()
                except (KeyboardInterrupt, EOFError):
                    cat_input = ""
                selected_cat = None
                if cat_input.isdigit() and 1 <= int(cat_input) <= len(VALID_CATEGORIES):
                    selected_cat = VALID_CATEGORIES[int(cat_input) - 1]
                elif cat_input in VALID_CATEGORIES:
                    selected_cat = cat_input

                if selected_cat:
                    item["category"] = selected_cat
                    item["is_pii"] = True
                    item["reviewed"] = True
                    item["status"] = "manually_accepted"
                    item["reviewer_comment"] = f"Category corrected to {selected_cat}"
                    reviewed_in_session += 1
                    save_ground_truth(file_path, data)
                    print(f"-> Category updated to {selected_cat} [c]")
                    break
                else:
                    print("Invalid category choice. Try again.")
            elif choice == "s":
                print("-> Skipped [s]")
                break
            elif choice == "q":
                save_ground_truth(file_path, data)
                print("\nProgress saved.")
                print(f"Reviewed in session : {reviewed_in_session}")
                print(f"Remaining           : {len(to_review) - reviewed_in_session}")
                sys.exit(0)
            else:
                print("Invalid input. Options: y (yes), n (no), c (change category), s (skip), q (quit)")

    save_ground_truth(file_path, data)
    print("\n" + "=" * 65)
    print("REVIEW COMPLETE")
    print(f"Reviewed in session : {reviewed_in_session}")
    print("=" * 65)


def main():
    parser = argparse.ArgumentParser(description="Interactive Ground Truth Review Tool")
    parser.add_argument("--file", "-f", default="evaluation/ground_truth.json", help="Path to ground_truth.json")
    parser.add_argument("--reset", action="store_true", help="Reset all items to manual_review")
    args = parser.parse_args()

    start_review(args.file, reset=args.reset)


if __name__ == "__main__":
    main()
