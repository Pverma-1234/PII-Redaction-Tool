"""
config.py — Central configuration for the PII Redaction Tool.

All settings can be overridden via environment variables.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# spaCy model selection
# ---------------------------------------------------------------------------
# Options (download once with `python -m spacy download <model>`):
#   en_core_web_sm  ~12 MB  — fast, suitable for CI / unit tests
#   en_core_web_md  ~43 MB  — balanced
#   en_core_web_lg  ~741 MB — best NER accuracy (recommended for production)
#
# Override: SPACY_MODEL=en_core_web_sm python main.py
# SPACY_MODEL: str = os.environ.get("SPACY_MODEL", "en_core_web_lg")
SPACY_MODEL: str = os.environ.get("SPACY_MODEL", "en_core_web_sm")

# ---------------------------------------------------------------------------
# Faker reproducibility
# ---------------------------------------------------------------------------
# Change to any integer to produce a different-but-reproducible fake dataset.
FAKER_SEED: int = int(os.environ.get("FAKER_SEED", "42"))

# ---------------------------------------------------------------------------
# File paths
# ---------------------------------------------------------------------------
INPUT_FILE: str = os.path.join(
    BASE_DIR, "input", "Red Herring Prospectus.docx"
)
OUTPUT_FILE: str = os.path.join(
    BASE_DIR, "output", "Red_Herring_Prospectus_redacted.docx"
)
GROUND_TRUTH_FILE: str = os.path.join(
    BASE_DIR, "evaluation", "ground_truth.json"
)
EVAL_RESULTS_FILE: str = os.path.join(
    BASE_DIR, "evaluation", "results.json"
)

# ---------------------------------------------------------------------------
# Detection tuning
# ---------------------------------------------------------------------------
# Character window around a date token to search for DOB context keywords.
DOB_CONTEXT_WINDOW: int = int(os.environ.get("DOB_CONTEXT_WINDOW", "80"))
