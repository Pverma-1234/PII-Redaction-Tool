"""
test_detector.py — Synthetic test dataset suite for PIIDetector.

Tests detection of all 9 supported PII categories on synthetic examples:
  1. PERSON
  2. EMAIL
  3. PHONE
  4. ORG
  5. ADDRESS
  6. SSN
  7. CREDIT_CARD
  8. DOB
  9. IP

NOTE: This synthetic test suite is strictly separated from the real-document evaluation
(evaluate.py on Red Herring Prospectus.docx) to prevent inflating real-world metrics.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.detector import PIIDetector


def run_synthetic_tests():
    print("=" * 65)
    print("  SYNTHETIC PII DETECTOR TEST SUITE (9 CATEGORIES)")
    print("=" * 65)

    detector = PIIDetector(spacy_model="en_core_web_sm")

    test_cases = [
        # (Category, Text snippet, Expected substring to detect)
        ("PERSON", "Please contact John Smith regarding the contract.", "John Smith"),
        ("EMAIL", "Send feedback to john.smith@example.com for help.", "john.smith@example.com"),
        ("PHONE", "Reach customer care at +91 9876543210 or 022-68052182.", "+91 9876543210"),
        ("ORG", "The audit was conducted by Acme Corporation yesterday.", "Acme Corporation"),
        ("ADDRESS", "The head office is located at 123 Main Street, Mumbai 400001.", "123 Main Street, Mumbai 400001"),
        ("SSN", "Applicant SSN is 123-45-6789 on the form.", "123-45-6789"),
        ("CREDIT_CARD", "Payment processed on card 4111 1111 1111 1111 successfully.", "4111 1111 1111 1111"),
        ("DOB", "Patient date of birth: 15/08/1995 listed in record.", "15/08/1995"),
        ("IP", "Server logged connection from IP 192.168.1.100 at 10:00 AM.", "192.168.1.100"),
    ]

    passed = 0
    failed = 0

    print(f"{'Category':<13} | {'Status':<6} | {'Detected Match':<35}")
    print("-" * 65)

    for cat, text, expected in test_cases:
        matches = detector.detect_all(text)
        cat_matches = [m for m in matches if m.category == cat]

        detected_texts = [m.text for m in cat_matches]
        found = any(expected.lower() in t.lower() or t.lower() in expected.lower() for t in detected_texts)

        if found:
            status = "PASS"
            passed += 1
            match_str = ", ".join(detected_texts)
        else:
            status = "FAIL"
            failed += 1
            match_str = f"Expected '{expected}', got {detected_texts}"

        print(f"{cat:<13} | {status:<6} | {match_str:<35}")

    print("-" * 65)
    print(f"Results: {passed}/{len(test_cases)} PASSED, {failed} FAILED.")
    print("=" * 65 + "\n")

    return failed == 0


if __name__ == "__main__":
    success = run_synthetic_tests()
    sys.exit(0 if success else 1)
