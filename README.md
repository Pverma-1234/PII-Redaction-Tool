# PII Redaction Tool

A high-precision, structure-preserving PII Detection and Redaction engine for Microsoft Word (`.docx`) documents.

## Features

- **9 PII Categories Detected**:
  - `PERSON` — Full personal names (spaCy NER + Title/Honorific rules)
  - `ORG` — Companies, organizations, and legal entities (spaCy NER + Suffix/Brand rules)
  - `ADDRESS` — Physical and mailing addresses (Location NER + Indian PIN code anchoring)
  - `EMAIL` — Email addresses (Regex)
  - `PHONE` — Indian mobile, landline, and international phone numbers (Regex)
  - `SSN` — US Social Security Numbers (Regex)
  - `CREDIT_CARD` — Credit Card numbers (Regex + Luhn validation)
  - `DOB` — Dates of Birth (Regex + DOB Keyword context guard)
  - `IP` — IPv4 and IPv6 Addresses (Regex)

- **Structure & Formatting Preservation**:
  - Reconstructs text across Word DOCX run boundaries and table cell paragraphs.
  - Reconstructs runs inline while preserving original font styles, colors, and formatting.

- **Consistent Fake Replacement**:
  - Uses `FakerRegistry` to deterministically map repeated PII values to consistent fake replacements across the entire document.

- **Lightweight & Fast (`en_core_web_sm`)**:
  - Configured to use spaCy's lightweight `en_core_web_sm` pipeline with custom precision filtering rules in `src/detector.py`, avoiding the heavy memory overhead of `en_core_web_lg`.

---

## Installation & Setup

1. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Download spaCy Model**:
   ```bash
   python -m spacy download en_core_web_sm
   ```

---

## Usage

### 1. Interactive Streamlit Web Application
Launch the web interface for interactive document upload, PII detection summary, and one-click redacted file download:
```bash
streamlit run app.py
```

### 2. Full Document Redaction (CLI)
Redact PII in input DOCX and save redacted output via command line:
```bash
python main.py --model en_core_web_sm
```
*Custom input/output paths:*
```bash
python main.py --input input/my_doc.docx --output output/my_doc_redacted.docx
```

### 3. Detection Summary Mode
Print PII detection counts without generating an output file:
```bash
python main.py --summary-only
```

### 4. Synthetic Detector Test Suite
Test detector recognition across all 9 categories using synthetic test cases:
```bash
python evaluation/test_detector.py
```

---

## Ground-Truth Review & Evaluation Workflow

To prevent circular evaluation, metrics are calculated against a manually reviewed ground-truth dataset.

### Step 1: Bootstrap Candidate List (Optional)
```bash
python evaluation/generate_ground_truth.py
```

### Step 2: Interactive Ground-Truth Review
Launch the interactive reviewer to verify candidate PII items:
```bash
python evaluation/review_ground_truth.py
```
- `y`: Mark as genuine PII
- `n`: Mark as false positive
- `c`: Correct PII category
- `s`: Skip item
- `q`: Save progress and quit

### Step 3: Compute Evaluation Metrics
Run evaluation after completing manual review:
```bash
python evaluate.py
```

---

## Evaluation Methodology & Formulas

- **Precision**: $\frac{\text{TP}}{\text{TP} + \text{FP}}$
- **Recall**: $\frac{\text{TP}}{\text{TP} + \text{FN}}$
- **F1 Score**: $2 \times \frac{\text{Precision} \times \text{Recall}}{\text{Precision} + \text{Recall}}$
- **Accuracy**: $\frac{\text{TP} + \text{TN}}{\text{TP} + \text{TN} + \text{FP} + \text{FN}}$

Categories without verified examples in real document ground truth are reported as:
> *"Not evaluated on real-document ground truth because no verified instances were found."*

---

## Architecture & Project Structure

```
PII-Redaction-Tool/
├── input/
│   └── Red Herring Prospectus.docx
├── output/
│   └── Red_Herring_Prospectus_redacted.docx
├── evaluation/
│   ├── ground_truth.json
│   ├── generate_ground_truth.py
│   ├── review_ground_truth.py
│   ├── test_detector.py
│   └── EVALUATION_REPORT.md
├── src/
│   ├── detector.py
│   ├── redactor.py
│   ├── faker_registry.py
│   ├── read_docx.py
│   ├── check_redacted.py
│   └── check_residual.py
├── tests/
│   ├── test_baseline_sanity.py
│   └── test_pii_units.py
├── app.py
├── main.py
├── evaluate.py
├── config.py
└── requirements.txt
```

---

## Environment & Model Rationale
- **Model**: `en_core_web_sm` is used for high-speed NER execution without requiring `en_core_web_lg`. Precision-filtering rules in `src/detector.py` eliminate false positives on financial and legal prospectus vocabulary.
