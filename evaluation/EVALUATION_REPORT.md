# PII Redaction Tool — Evaluation Report

## 1. Overview & Methodology
This report details the evaluation methodology, metrics, definitions, and limitations of the **PII Redaction Tool**.

The tool operates on Microsoft Word (`.docx`) documents to detect and redact sensitive Personally Identifiable Information (PII) across 9 supported categories:
1. `PERSON` (Full personal names)
2. `ORG` (Organization / Company names)
3. `ADDRESS` (Physical / Mailing addresses)
4. `EMAIL` (Email addresses)
5. `PHONE` (Phone / Mobile numbers)
6. `SSN` (Social Security Numbers)
7. `CREDIT_CARD` (Credit Card numbers with Luhn validation)
8. `DOB` (Dates of Birth)
9. `IP` (IPv4 & IPv6 Addresses)

---

## 2. Hybrid Ground-Truth Verification Architecture

To eliminate manual review fatigue while preserving non-circular evaluation standards, the ground-truth annotation dataset is generated using a triaged candidate pipeline:

1. **Deterministic High-Confidence Auto-Acceptance (`status: auto_accepted`)**:
   - `EMAIL`, `PHONE`, `SSN`, `CREDIT_CARD`, `IP`, and context-anchored `DOB` candidates are automatically verified and marked `reviewed: true`, `is_pii: true`.
   - Strong `ADDRESS` candidates (anchored with 6-digit PIN code + physical location terms like `plot`, `flat`, `unit`, `road`, `marg`) are automatically verified.
   - Structured `PERSON` candidates (2-4 title-cased names without corporate/facility terms) and formal `ORG` names (with legal suffixes like `Limited`, `Pvt Ltd`, `LLP`, `Bank`) are automatically verified.

2. **False Positive Auto-Rejection (`status: rejected`)**:
   - Financial table rows, metric percentage numbers, standalone row numbers, and manufacturing keywords are automatically rejected (`is_pii: false`, `reviewed: true`).
   - Known corporate/document false positive terms (`"Equity Share"`, `"Bonus Issue"`, `"Diluted EPS"`, `"Bandra East"`, `"Tanishq Showroom"`) are automatically rejected.

3. **Human Manual Review (`status: manual_review`)**:
   - Only ambiguous or borderline NER/address candidates are routed to the reviewer (`evaluation/review_ground_truth.py`).
   - Manually accepted items are set to `status: manually_accepted`, `is_pii: true`, `reviewed: true`.

---

## 3. Metric Definitions & Formulas

Metrics are evaluated at the normalized text level within each category across verified candidates:

- **True Positive (TP)**: A genuine PII instance (`is_pii: true`, `status` in `['auto_accepted', 'manually_accepted']`) correctly identified by the detector.
- **False Positive (FP)**: A candidate flagged by the detector that is NOT a genuine PII instance (`status: rejected` or `is_pii: false`).
- **False Negative (FN)**: A genuine PII instance in the ground truth missed by the detector.
- **True Negative (TN)**: A non-PII candidate (`status: rejected`) correctly skipped by the detector.

### Metric Formulas

$$\text{Precision} = \frac{\text{TP}}{\text{TP} + \text{FP}}$$

$$\text{Recall} = \frac{\text{TP}}{\text{TP} + \text{FN}}$$

$$\text{F1 Score} = 2 \times \frac{\text{Precision} \times \text{Recall}}{\text{Precision} + \text{Recall}}$$

$$\text{Accuracy} = \frac{\text{TP} + \text{TN}}{\text{TP} + \text{TN} + \text{FP} + \text{FN}}$$

---

## 4. Real-Document Evaluation vs. Synthetic Testing

### Real-Document Evaluation (`Red Herring Prospectus.docx`)
Categories present in the prospectus (`PERSON`, `ORG`, `ADDRESS`, `EMAIL`, `PHONE`) are evaluated against verified ground truth.

Categories not present in the prospectus (`SSN`, `CREDIT_CARD`, `DOB`, `IP`) are reported as:
> *"Not evaluated on real-document ground truth because no verified instances were found."*

### Synthetic Test Suite (`evaluation/test_detector.py`)
To test detector capability across all 9 categories (including `SSN`, `CREDIT_CARD`, `DOB`, `IP`), a separate synthetic test suite evaluates detector recognition on isolated test cases. Synthetic test results are strictly separated and are **never used to inflate real-document precision/recall numbers**.
