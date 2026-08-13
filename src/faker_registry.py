"""
faker_registry.py — Consistent fake-replacement engine.

The same (original_text, category) pair always produces the same fake value
within a run (in-memory cache) and across runs (seeded Faker).

Usage
-----
    from src.faker_registry import FakerRegistry
    registry = FakerRegistry(seed=42)
    fake_email = registry.get_replacement("ceo@company.com", "EMAIL")
"""

import re
from typing import Dict, Tuple

from faker import Faker


# Category → Faker method name (or None for custom generators)
_SIMPLE_GENERATORS: Dict[str, str] = {
    "PERSON":  "name",
    "ORG":     "company",
    "EMAIL":   "email",
    "SSN":     "ssn",
    "IP":      "ipv4",
}


class FakerRegistry:
    """
    Seeded, cached fake-replacement generator.

    Parameters
    ----------
    seed : int
        Faker seed; the same seed always produces the same sequence of fakes.
    locale : str
        Faker locale.  Default is "en_IN" (Indian English) for phone-number
        formatting; Faker falls back gracefully for categories not locale-specific.
    """

    def __init__(self, seed: int = 42, locale: str = "en_IN"):
        self.fake = Faker(locale)
        Faker.seed(seed)
        self._seed = seed
        self._cache: Dict[Tuple[str, str], str] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_replacement(self, original: str, category: str) -> str:
        """
        Return a fake string for *original* text of *category*.
        Repeated calls with the same arguments return the same fake value.
        """
        key = (original.strip().lower(), category.upper())
        if key not in self._cache:
            self._cache[key] = self._generate(category.upper(), original)
        return self._cache[key]

    def dump_cache(self) -> dict:
        """Return all cached mappings (for audit / logging)."""
        return {f"{cat}::{orig}": fake for (orig, cat), fake in self._cache.items()}

    def cache_size(self) -> int:
        return len(self._cache)

    # ------------------------------------------------------------------
    # Internal generators
    # ------------------------------------------------------------------

    def _generate(self, category: str, original: str) -> str:
        try:
            if category in _SIMPLE_GENERATORS:
                return getattr(self.fake, _SIMPLE_GENERATORS[category])()
            elif category == "ADDRESS":
                return self.fake.address().replace("\n", ", ")
            elif category == "PHONE":
                return self._generate_phone(original)
            elif category == "DOB":
                return self.fake.date_of_birth(
                    minimum_age=18, maximum_age=80
                ).strftime("%d/%m/%Y")
            elif category == "CREDIT_CARD":
                return self._generate_credit_card()
            else:
                return "[REDACTED]"
        except Exception:
            return "[REDACTED]"

    def _generate_phone(self, original: str) -> str:
        """Produce a phone in a format similar to the original."""
        stripped = original.strip()
        if stripped.startswith("+91") or re.match(r"^91[\s\-]", stripped):
            return "+91 " + self.fake.numerify("9#########")
        elif stripped.startswith("+"):
            return self.fake.phone_number()
        else:
            # bare 10-digit format
            return self.fake.numerify("9#########")

    def _generate_credit_card(self) -> str:
        try:
            return self.fake.credit_card_number(card_type=None)
        except Exception:
            # Known-valid Luhn number as fallback
            return "4532015112830366"
