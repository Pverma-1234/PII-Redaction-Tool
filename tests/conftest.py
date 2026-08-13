"""
conftest.py — Shared pytest fixtures.

The spaCy model is loaded once per test session.  Use the SPACY_MODEL
environment variable to select a lighter model for CI:

    SPACY_MODEL=en_core_web_sm pytest tests/ -v
"""

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.detector import PIIDetector
from src.faker_registry import FakerRegistry


@pytest.fixture(scope="session")
def detector():
    model = os.environ.get("SPACY_MODEL", "en_core_web_sm")
    try:
        return PIIDetector(spacy_model=model)
    except OSError as exc:
        pytest.skip(f"spaCy model not available: {exc}")


@pytest.fixture(scope="session")
def registry():
    return FakerRegistry(seed=42)
