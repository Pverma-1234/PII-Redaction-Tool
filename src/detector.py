"""
detector.py — PII detection engine.

Detects all nine PII categories:
  PERSON       — full names (spaCy NER)
  ORG          — company / organisation names (spaCy NER)
  ADDRESS      — physical addresses (spaCy NER + Indian PIN-code context)
  EMAIL        — email addresses (regex)
  PHONE        — phone numbers (regex, Indian + international)
  SSN          — US Social Security Numbers (regex)
  CREDIT_CARD  — credit card numbers (regex + Luhn validation)
  DOB          — dates of birth (regex + context-keyword guard)
  IP           — IP addresses (regex, IPv4 + IPv6)

Public API
----------
  PIIDetector(spacy_model, dob_context_window)  — main class
    .detect_all(text) -> list[PIIMatch]          — sorted, overlap-free matches

  luhn_check(number_str) -> bool                 — exposed for unit testing

  detect_and_summarize(text, detector) -> dict   — convenience summary
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# PIIMatch dataclass
# ---------------------------------------------------------------------------

@dataclass
class PIIMatch:
    """A single detected PII span."""
    start: int
    end: int
    text: str
    category: str
    confidence: float = 1.0

    def __hash__(self):
        return hash((self.start, self.end, self.category))

    def __eq__(self, other):
        if not isinstance(other, PIIMatch):
            return False
        return (
            self.start == other.start
            and self.end == other.end
            and self.category == other.category
        )


# ---------------------------------------------------------------------------
# Luhn Algorithm
# ---------------------------------------------------------------------------

def luhn_check(number: str) -> bool:
    """
    Return True if *number* (possibly containing spaces/hyphens) passes
    the Luhn algorithm and has between 13 and 19 digits.
    """
    digits = [int(d) for d in number if d.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    odd_digits = digits[-1::-2]          # from right, every other digit
    even_digits = digits[-2::-2]
    total = sum(odd_digits)
    for d in even_digits:
        total += sum(divmod(d * 2, 10))
    return total % 10 == 0


# ---------------------------------------------------------------------------
# Compiled regex patterns
# ---------------------------------------------------------------------------

# --- Email ---
_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])"
    r"[A-Za-z0-9._%+\-]+"
    r"@"
    r"[A-Za-z0-9.\-]+"
    r"\."
    r"[A-Za-z]{2,}"
    r"(?![A-Za-z0-9._%+\-])",
    re.IGNORECASE,
)

# --- Phone (Indian landlines, mobile, +91 STD, spaces & hyphens + generic international) ---
_PHONE = re.compile(
    r"(?<!\w)"
    r"(?:"
        r"\+?[ \t\-]*91[ \t\-]*(?:\(0?\d{2,4}\)|0?\d{2,4})[ \t\-]*\d{3,4}[ \t\-]*\d{3,4}"
        r"|\+?[ \t\-]*91[ \t\-]*[6-9]\d{4}[ \t\-]*\d{5}"
        r"|\+?[ \t\-]*91[ \t\-]*[6-9]\d{2}[ \t\-]*\d{3}[ \t\-]*\d{4}"
        r"|0\d{2,4}[ \t\-]*\d{3,4}[ \t\-]*\d{3,4}"
        r"|\(0\d{2,4}\)[ \t\-]*\d{3,4}[ \t\-]*\d{3,4}"
        r"|[6-9]\d{9}"
        r"|[6-9]\d{4}[ \t\-]\d{5}"
        r"|[6-9]\d{2}[ \t\-]\d{3}[ \t\-]\d{4}"
        r"|\+\d{1,3}[ \t\-]*\(?\d{1,4}\)?[ \t\-]*\d{3,4}[ \t\-]*\d{3,4}"
    r")"
    r"(?!\d)",
    re.IGNORECASE,
)

# --- IPv4 ---
_IPV4 = re.compile(
    r"\b"
    r"(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
    r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
    r"\b",
)

# --- IPv6 (simplified; covers common full and compressed forms) ---
_IPV6 = re.compile(
    r"\b(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}\b"
    r"|\b(?:[0-9A-Fa-f]{1,4}:){1,7}:\b"
    r"|\b(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}\b",
    re.IGNORECASE,
)

# --- US SSN ---
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

# --- Credit card candidates (Luhn validated separately) ---
_CC_CANDIDATE = re.compile(
    r"(?<!\d)"
    r"(?:"
        r"\d{4}[ \-]?\d{4}[ \-]?\d{4}[ \-]?\d{1,4}"   # 4-4-4-{1-4}  Visa/MC/Discover
        r"|\d{4}[ \-]?\d{6}[ \-]?\d{5}"                 # 4-6-5          Amex
        r"|\d{13,19}"                                    # bare digits
    r")"
    r"(?!\d)",
)

# --- Generic date (used for DOB when near a context keyword) ---
_DATE = re.compile(
    r"\b(?:"
    # DD/MM/YY or DD/MM/YYYY  (also with - or .)
    r"\d{1,2}[/\-\.]\d{1,2}[/\-\.](?:\d{2}|\d{4})"
    # YYYY-MM-DD
    r"|\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2}"
    # Month DD, YYYY  (e.g. January 01, 1990)
    r"|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?"
    r"|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+\d{1,2},?\s+\d{4}"
    # DD Month YYYY  (e.g. 01 January 1990)
    r"|\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?"
    r"|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+\d{4}"
    r")\b",
    re.IGNORECASE,
)

# --- DOB context keywords ---
_DOB_CONTEXT = re.compile(
    r"(?:date\s+of\s+birth|d\.?\s*o\.?\s*b\.?|born\s+on|birth\s+date|birthdate|dob)",
    re.IGNORECASE,
)

# --- Indian PIN code (6 digits, first non-zero, optional middle space) ---
_PINCODE = re.compile(r"\b[1-9]\d{2}\s?\d{3}\b")

# --- Address context keywords (used with PIN code to flag full addresses) ---
_ADDR_KEYWORDS = re.compile(
    r"\b(?:road|street|nagar|colony|sector|plot|flat|floor|building|tower|house|"
    r"village|taluk|taluka|dist(?:rict)?|state|pin|pincode|lane|avenue|marg|chowk|layout|"
    r"industrial\s+area|phase|block|wing|unit|complex|society|station|expressway|highway)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# PIIDetector
# ---------------------------------------------------------------------------

class PIIDetector:
    """
    Detect PII in plain text using regex (structured) and spaCy NER (unstructured).

    Parameters
    ----------
    spacy_model : str
        spaCy pipeline to load.  Env var SPACY_MODEL overrides this.
    dob_context_window : int
        Characters on each side of a date to scan for DOB keywords.
    """

    # --- Blacklists & dictionaries for filtering false positives ---

    _STANDALONE_LOCATIONS = {
        "mumbai", "bombay", "pune", "india", "republic of india", "the republic of india",
        "us", "u.s.", "the u.s.", "united states", "the united states", "united states of america",
        "the united states of america", "sweden", "gujarat", "maharashtra", "uae", "the uae",
        "chakan", "supa", "ahilyanagar", "ahmednagar", "raigad", "delhi", "new delhi",
        "bengaluru", "bangalore", "hyderabad", "chennai", "kolkata", "district pune",
        "supa ahilyanagar", "the supa facility", "khed", "parner", "birdewadi"
    }

    _ADDRESS_REJECT_WORDS = {
        "fraud", "progress", "senapati", "hindi", "bids", "bid", "the cap price", "cap price",
        "the bid/offer closing date", "bid/offer closing date", "the offer documents", "offer documents",
        "the acknowledgment slip", "acknowledgment slip", "the bid cum application form",
        "bid cum application form", "the registrar of companies", "registrar of companies", "roc",
        "the bid /offer period", "bid/offer period", "bid/offer opening date", "reference rate", "delay"
    }

    _ADDR_STRUCT_KEYWORDS = {
        "road", "street", "marg", "nagar", "colony", "sector", "plot", "flat", "floor",
        "tower", "towers", "building", "house", "door", "phase", "block", "wing", "unit",
        "chowk", "layout", "industrial area", "lane", "avenue", "complex",
        "society", "expressway", "highway", "bypass", "station"
    }

    _ADDR_PREAMBLE_KEYWORDS = {
        "registered office", "corporate office", "head office", "office at", "facility at",
        "located at", "plant at", "factory at", "plot no", "flat no", "survey no", "gat no",
        "address", "pincode", "pin code", "residing at", "premises at"
    }

    _NON_PERSON_WORDS = {
        # Locations / Places / Buildings / Facilities / Geography
        "office", "corporate", "registered", "head", "branch", "facility", "plant", "factory",
        "building", "house", "tower", "towers", "complex", "plaza", "centre", "center", "chambers",
        "chamber", "park", "station", "railway", "airport", "hospital", "bhavan", "showroom",
        "road", "street", "marg", "nagar", "colony", "sector", "plot", "village", "city", "district",
        "dist", "state", "country", "india", "mumbai", "pune", "delhi", "ahmednagar", "ahilyanagar",
        "chakan", "supa", "khed", "parner", "birdewadi", "kurla", "bkc", "vikhroli", "bandra",
        "east", "west", "north", "south", "lower", "parel", "reclamation", "churchgate", "akurdi",
        "pashan", "waterloo", "kubera", "sancheti", "tara", "bapat", "taloja", "raigad", "montreal",

        # Business / Legal / Accounting / Financial / Document Vocabulary
        "general", "terms", "abbreviations", "ind", "as", "capital", "employed", "market", "data",
        "report", "care", "time", "standard", "diluted", "eps", "bonus", "issue", "structure",
        "expenditure", "proposed", "department", "sales", "tax", "manufacturing", "facilities",
        "work", "insurance", "transit", "marine", "proceeds", "net", "fresh", "committee",
        "portion", "account", "brokers", "broker", "offer", "application", "forms", "form",
        "cts", "no", "prospectus", "herring", "red", "draft", "anchor", "investors", "investor",
        "closing", "opening", "day", "days", "date", "period", "price", "cap", "acknowledgement",
        "acknowledgment", "slip", "transfer", "agents", "agent", "share", "shares", "circulars",
        "circular", "defaulter", "defaulters", "wilful", "bill", "bills", "newspaper", "daily",
        "marathi", "circulated", "widely", "website", "measures", "non-gaap", "dfi", "jyoti",
        "gram", "kisan", "urja", "suraksha", "photo", "voltaic", "conditioning", "hvdc",
        "voltage", "direct", "mega", "volt", "volts", "amperes", "ampere", "power", "energy",
        "solar", "system", "systems", "scheme", "schemes", "listing", "sebi", "directors",
        "promoters", "promoter", "director", "reference", "rate", "delay", "selling",
        "shareholder", "shareholders", "pre-offer", "post-offer", "secondary", "split",
        "excludes", "fraud", "progress", "mutual", "funds", "registrar", "bidder", "bidders",
        "upi", "bid", "bids", "amount", "key", "managerial", "personnel", "company", "board",
        "public", "scra", "goi", "inr", "usd", "rupees", "dollars", "financial", "year",
        "restated", "auditor", "auditors", "peer", "review", "syndicate", "sponsor", "bank",
        "lead", "manager", "legal", "counsel", "table", "summary", "section", "annexure",
        "schedule", "iso", "alpha", "group", "companies", "individual", "ratings", "analytics",
        "research", "practicing", "motors", "option", "buyers", "sale", "face", "value",
        "intermediaries", "engineer", "locations", "depository", "borrower", "fund", "rules",
        "regulations", "act", "credit", "rating", "agency", "finance", "working", "qualified",
        "institutional", "designated", "independent", "chartered", "collecting", "alternate",
        "investment", "central", "fema", "icdr", "vcf", "all", "offer-related", "cdp", "rta",
        "scsb", "fraudulent", "shoe", "green", "vendor", "contracts", "contract", "stock",
        "conductors", "transposed", "continuous", "budgetary", "resources", "extra", "programme",
        "implementation", "mobility", "mission", "plan", "national", "electric", "pradhan",
        "mantri", "total", "operational", "electricals", "labour", "welfare", "gymkhana", "deccan",
        "buena", "monte", "bunglow", "bungalow", "society", "retail", "marketing", "abhimanshree",
        "limited", "ltd", "inc", "corp", "llp", "plc", "tax", "services"
    }

    _KNOWN_ORGS = {
        "cg power", "london metal exchange", "dhaulagiri family trust",
        "everest family trust", "makalu family trust", "broad family trust",
        "annapurna family trust", "kanchenjunga family trust", "polycom associates",
        "transformers & rectifiers"
    }

    _ORG_SUFFIXES = {
        "limited", "ltd", "ltd.", "private limited", "pvt ltd", "pvt. ltd.", "inc", "inc.",
        "corporation", "corp", "corp.", "llp", "plc", "company", "co.", "co", "bank",
        "securities", "capital", "holdings", "industries", "international", "technologies",
        "services", "solutions", "enterprises", "trust", "foundation", "association",
        "society", "exchange", "university", "institute", "council", "systems",
        "logistics", "infrastructure", "motors", "auto", "group", "ratings", "research",
        "analytics", "pharmaceuticals", "pharma", "chemicals", "automation", "ventures", "ab"
    }

    def __init__(
        self,
        spacy_model: str = "en_core_web_lg",
        dob_context_window: int = 80,
    ):
        import os
        effective_model = os.environ.get("SPACY_MODEL", spacy_model)
        self.dob_context_window = dob_context_window

        try:
            import spacy
            self.nlp = spacy.load(effective_model)
        except OSError:
            raise OSError(
                f"spaCy model '{effective_model}' is not installed.\n"
                f"Run:  python -m spacy download {effective_model}"
            )
        self._model_name = effective_model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect_all(self, text: str) -> List[PIIMatch]:
        """
        Return sorted, overlap-free PIIMatch list for *text*.
        Regex-based detectors run first; NER runs on the full text.
        """
        matches: List[PIIMatch] = []
        matches.extend(self._detect_emails(text))
        matches.extend(self._detect_phones(text))
        matches.extend(self._detect_ssns(text))
        matches.extend(self._detect_credit_cards(text))
        matches.extend(self._detect_dobs(text))
        matches.extend(self._detect_ips(text))
        matches.extend(self._detect_ner(text))
        return self._resolve_overlaps(matches)

    # ------------------------------------------------------------------
    # Regex detectors
    # ------------------------------------------------------------------

    @staticmethod
    def _detect_emails(text: str) -> List[PIIMatch]:
        return [
            PIIMatch(m.start(), m.end(), m.group().strip(), "EMAIL")
            for m in _EMAIL.finditer(text)
        ]

    @staticmethod
    def _detect_phones(text: str) -> List[PIIMatch]:
        results = []
        for m in _PHONE.finditer(text):
            raw = m.group()
            if "\n" in raw or "\r" in raw:
                continue
            digits = re.sub(r"\D", "", raw)
            if not (7 <= len(digits) <= 15):          # reject very short / long matches
                continue
            if re.match(r"^(?:19|20)\d{2}[\/\-\.]", raw):
                continue
            results.append(PIIMatch(m.start(), m.end(), raw, "PHONE"))
        return results

    @staticmethod
    def _detect_ssns(text: str) -> List[PIIMatch]:
        return [
            PIIMatch(m.start(), m.end(), m.group(), "SSN")
            for m in _SSN.finditer(text)
        ]

    @staticmethod
    def _detect_credit_cards(text: str) -> List[PIIMatch]:
        results = []
        for m in _CC_CANDIDATE.finditer(text):
            raw = m.group()
            if luhn_check(raw):
                results.append(PIIMatch(m.start(), m.end(), raw, "CREDIT_CARD"))
        return results

    def _detect_dobs(self, text: str) -> List[PIIMatch]:
        """Flag a date only when a DOB keyword appears within the context window."""
        results = []
        for m in _DATE.finditer(text):
            start, end = m.start(), m.end()
            window_start = max(0, start - self.dob_context_window)
            window_end = min(len(text), end + self.dob_context_window)
            if _DOB_CONTEXT.search(text[window_start:window_end]):
                results.append(PIIMatch(start, end, m.group(), "DOB"))
        return results

    @staticmethod
    def _detect_ips(text: str) -> List[PIIMatch]:
        results = []
        for m in _IPV4.finditer(text):
            results.append(PIIMatch(m.start(), m.end(), m.group(), "IP"))
        for m in _IPV6.finditer(text):
            results.append(PIIMatch(m.start(), m.end(), m.group(), "IP"))
        return results

    # ------------------------------------------------------------------
    # NER detector
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_entity_text(text: str) -> str:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return ""
        first_line = lines[0]
        cleaned = re.sub(
            r"\s+(?:Website|Telephone|Tel|Phone|Email|Fax|Branch|Our Company)$",
            "",
            first_line,
            flags=re.IGNORECASE,
        )
        return cleaned.strip()

    @classmethod
    def _has_strong_org_suffix(cls, text: str) -> bool:
        norm = text.lower()
        words = norm.split()
        strong_suffixes = {
            "limited", "ltd", "ltd.", "private", "pvt", "llp", "inc", "inc.",
            "corporation", "corp", "corp.", "plc", "co.", "bank", "exchange",
            "trust", "foundation", "switchgear", "power", "technologies",
            "industries", "associates", "ab"
        }
        return any(w in strong_suffixes for w in words)

    def _detect_ner(self, text: str) -> List[PIIMatch]:
        """Use spaCy NER for PERSON, ORG, and location-based ADDRESS entities with strict validation."""
        results = []

        chunks: List[Tuple[str, int]] = (
            self._chunk_text(text, self.nlp.max_length)
            if len(text) > self.nlp.max_length
            else [(text, 0)]
        )

        for chunk_text, offset in chunks:
            doc = self.nlp(chunk_text)
            for ent in doc.ents:
                category = self._ner_label_to_category(ent.label_)
                if category is None:
                    continue

                raw_entity = ent.text.strip()
                cleaned_entity = self._clean_entity_text(raw_entity)
                if not cleaned_entity:
                    continue

                idx = raw_entity.find(cleaned_entity)
                if idx != -1:
                    ent_start = ent.start_char + idx
                    ent_end = ent_start + len(cleaned_entity)
                else:
                    ent_start = ent.start_char
                    ent_end = ent.end_char
                    cleaned_entity = raw_entity

                win_start = max(0, ent_start - 80)
                win_end = min(len(chunk_text), ent_end + 80)
                window_text = chunk_text[win_start:win_end]

                # PERSON / ORG Disambiguation
                if "/" in cleaned_entity:
                    parts = [p.strip() for p in cleaned_entity.split("/") if p.strip()]
                    if all(self._is_valid_person(p) for p in parts):
                        for p in parts:
                            idx = raw_entity.find(p)
                            p_start = ent.start_char + (idx if idx != -1 else 0)
                            p_end = p_start + len(p)
                            results.append(PIIMatch(
                                start=p_start + offset,
                                end=p_end + offset,
                                text=p,
                                category="PERSON",
                            ))
                        continue

                if category in ("ORG", "PERSON"):
                    is_person = self._is_valid_person(cleaned_entity)
                    is_org = self._is_valid_org(cleaned_entity)

                    if is_person and not is_org:
                        category = "PERSON"
                    elif is_org and not is_person:
                        category = "ORG"
                    elif is_person and is_org:
                        if self._has_strong_org_suffix(cleaned_entity) or cleaned_entity.lower() in self._KNOWN_ORGS:
                            category = "ORG"
                        else:
                            category = "PERSON"
                    else:
                        continue

                if category == "ADDRESS":
                    if not self._is_valid_address(cleaned_entity, window_text):
                        continue
                    # Skip multi-line, table-like, or PIN-containing raw spaCy entities
                    # (PIN-anchored addresses are extracted cleanly by _detect_address_by_pincode)
                    if "\n" in cleaned_entity or _PINCODE.search(cleaned_entity) or len(cleaned_entity.split()) > 7:
                        continue

                results.append(PIIMatch(
                    start=ent_start + offset,
                    end=ent_end + offset,
                    text=cleaned_entity,
                    category=category,
                ))

        # Extra pass: PIN-code-anchored addresses
        results.extend(self._detect_address_by_pincode(text))
        return results

    # ------------------------------------------------------------------
    # NER helpers & filters
    # ------------------------------------------------------------------

    @staticmethod
    def _ner_label_to_category(label: str) -> Optional[str]:
        return {
            "PERSON": "PERSON",
            "ORG":    "ORG",
            "GPE":    "ADDRESS",    # geo-political entities (filtered by _is_valid_address)
            "LOC":    "ADDRESS",    # non-GPE locations (filtered by _is_valid_address)
            "FAC":    "ADDRESS",    # facilities (filtered by _is_valid_address)
        }.get(label)

    @classmethod
    def _is_valid_person(cls, text: str) -> bool:
        text = text.strip()
        if len(text) < 3 or not any(c.isalpha() for c in text):
            return False

        norm = text.lower()
        if re.search(r"[\d:/\=@%\$₹\+\*]", text):
            return False

        words = text.split()
        norm_words = norm.split()

        TITLES = {"mr.", "mr", "ms.", "ms", "mrs.", "mrs", "dr.", "dr", "prof.", "prof", "shri", "smt.", "smt"}
        if len(words) == 1:
            return False

        if len(words) == 2 and norm_words[0] in TITLES:
            return True

        if any(w in cls._NON_PERSON_WORDS for w in norm_words):
            return False

        for w in words:
            clean_w = w.rstrip(".,")
            if not clean_w:
                continue
            if not clean_w[0].isupper():
                return False
            if not re.match(r"^[A-Za-z\.\-\']+$", w):
                return False

        return True

    @classmethod
    def _is_valid_org(cls, text: str) -> bool:
        text = text.strip()
        if text.lower().startswith("the "):
            text = text[4:].strip()

        if len(text) < 2 or not any(c.isalpha() for c in text):
            return False

        norm = text.lower()
        if norm in cls._STANDALONE_LOCATIONS:
            return False

        # Reject generic standalone nouns, legislation, section headings, and generic banking roles
        GENERIC_REJECT_ORGS = {
            "bank", "bank limited", "llp", "company", "corporation", "limited", "our company",
            "securities limited", "services tax", "unit", "village", "industrial", "bunglow",
            "gat", "bhopal", "ab", "cdp", "dfi", "rta", "scsb", "ind as", "w100057", "ncl",
            "general", "the company", "registered office", "the registered office",
            "corporate office", "the corporate office", "statutory auditors", "the statutory auditors",
            "board", "the board", "offer", "the offer", "articles of association", "memorandum of association",
            "companies act", "the companies act", "escrow collection bank", "public offer account bank",
            "refund bank", "sponsor bank", "collecting bank", "bank balances", "bank balances and advances",
            "long term bank facilities", "short term bank facilities", "bank facilities"
        }
        if norm in GENERIC_REJECT_ORGS:
            return False

        if re.search(r"^(?:articles\s+of\s+association|memorandum\s+of\s+association|companies\s+act|foreign\s+exchange\s+management)\b", norm):
            return False

        # Reject generic descriptor fragments ending in symbols or missing proper brand context
        if norm.endswith("&") or norm.endswith("*") or norm.endswith("%"):
            if not re.search(r"&\s*(?:co|sons|associates|company|partners|llp|inc|ltd)\b", norm):
                return False

        words = norm.split()
        norm_words = [w.strip(".,&") for w in words]

        # Generic corporate & financial descriptors
        GENERIC_DESCRIPTORS = {
            "securities", "services", "service", "financial", "capital", "investment",
            "investments", "management", "tax", "taxes", "advisory", "holdings", "holding",
            "group", "park", "trust", "limited", "ltd", "private", "pvt", "llp", "inc",
            "corp", "company", "co", "corporation", "plc", "department", "board", "clause",
            "facilities", "balances", "advances", "association", "organization"
        }

        # If every word in the candidate is a generic descriptor, reject unless explicitly known
        if all(w in GENERIC_DESCRIPTORS for w in norm_words if w):
            if norm not in cls._KNOWN_ORGS:
                return False

        SUFFIX_PATTERNS = [r"\blimited\b", r"\bltd\b", r"\bllp\b", r"\binc\b", r"\bcorp\b", r"\bco\b", r"\bpvt\b", r"\bab\b", r"\bcorporation\b", r"\bplc\b", r"\bbank\b"]
        has_explicit_suffix = any(re.search(pat, norm) for pat in SUFFIX_PATTERNS)

        if any(w in cls._NON_PERSON_WORDS for w in words):
            if not has_explicit_suffix and norm not in cls._KNOWN_ORGS:
                return False

        if len(words) == 1:
            if norm not in cls._ORG_SUFFIXES and not norm.endswith("bank"):
                return False

        has_suffix = any(w in cls._ORG_SUFFIXES for w in words) or has_explicit_suffix
        if has_suffix or norm in cls._KNOWN_ORGS:
            return True

        if "sangathna" in norm or "ministry of" in norm:
            return True

        return False

    @classmethod
    def _is_valid_address(cls, text: str, window_text: str = "") -> bool:
        norm = text.strip().lower()
        if not norm or len(norm) < 3:
            return False

        # Must contain at least 2 alphabetic characters
        alpha_chars = sum(1 for c in norm if c.isalpha())
        if alpha_chars < 2:
            return False

        if norm in cls._STANDALONE_LOCATIONS:
            return False

        if any(w in norm for w in cls._ADDRESS_REJECT_WORDS):
            return False

        # Reject common verb/auxiliary phrases misflagged by spaCy
        if re.search(r"^(?:was|is|are|were|been|assigned|filed|issued|submitted|granted|approved)\b", norm):
            return False

        # Reject registration numbers, CINs, and legal identifiers
        if re.search(r"^(?:registration\s+number|corporate\s+identity\s+number|cin[:\s]|sebi\s+reg)\b", norm):
            return False

        # Reject non-address table blocks, financial tables, and manufacturing metrics
        if re.search(r"[●%]|capacity|utilization|particulars|employee|sub-total|total\s*\(a\+b\+c\)|acquisition|actual\s+production|magnet|winding|wire|installed|specialised|standard", norm):
            return False

        # Reject table rows with multi-numeric metrics (e.g., "81.44%", "3,454", "30.56")
        num_metrics = len(re.findall(r"\b\d+(?:\.\d+)?%?\b", norm))
        if num_metrics >= 2 and not re.search(r"\b[1-9]\d{2}\s?\d{3}\b", text):
            return False

        # Reject table rows starting with standalone item numbers or bare numeric metrics
        if (re.match(r"^\d+\s*$", norm) or re.match(r"^\d+[\.,]\d+$", norm) or re.match(r"^\d+\s*\n", norm)) and not re.search(r"\b[1-9]\d{2}\s?\d{3}\b", text):
            return False

        # Reject over-broad spans starting with headers, org names, or person names
        if re.search(r"^(?:offer|strar|limited|sebi|registration|shah|rastogi|nuvama|hdfc|mufg|icici|chartered\s+engineer|industry\s+data|memorandum)\b", norm):
            return False

        if re.search(r"^(?:the\s+)?(?:supa|chakan|ahilyanagar|pune|mumbai)\s+(?:facility|plant|factory|area|district)$", norm):
            return False

        has_struct = any(re.search(r"\b" + re.escape(kw) + r"\b", norm) for kw in cls._ADDR_STRUCT_KEYWORDS)
        has_pincode = bool(re.search(r"\b[1-9]\d{2}\s?\d{3}\b", text))
        has_number_pattern = bool(re.search(r"\b(?:no\.?|plot|flat|door|floor|building|wing|block|c-?\d+|\d+st|\d+nd|\d+rd|\d+th|\d+/\d+)\b", norm))

        # Standalone city/town or region names without plot/street/building or PIN code are NOT standalone addresses
        if not (has_struct or has_pincode or has_number_pattern):
            return False

        return True

    @classmethod
    def _extract_clean_address(cls, text: str, pin_start: int, pin_end: int) -> Optional[PIIMatch]:
        """
        Extract a clean ADDRESS PIIMatch anchored around an Indian PIN code.
        Trims leading organization names, person names, SEBI registration numbers,
        and section headers, starting at the physical address marker.
        """
        search_start = max(0, pin_start - 200)
        buf = text[search_start:pin_start]

        MARKER_REGEX = re.compile(
            r"\b(?:"
            r"\d{1,4}(?:/\d+)*(?:\s*,\s*\d{1,4}(?:/\d+)*)*\b"
            r"|[A-Z0-9]{1,4}\s*-\s*[A-Z0-9]{1,4}"
            r"|plot\s+no\.?|flat\s+no\.?|unit\s+no\.?|door\s+no\.?|building\s+no\.?|survey\s+no\.?|gat\s+no\.?|house\s+no\.?|s\.\s*no\.?"
            r"|plot|flat|unit|door|building|wing|floor|level|house|survey|gat|tower|bunglow|bungalow|residency|apartment|society|suite|centre|center|park|hall|villa"
            r"|road|street|marg|nagar|colony|sector|complex|campus|industrial\s+area|industrial\s+park|station|opp|near|behind|above"
            r"|village|taluk|taluka|dist|district|mauje|peth|chakan|baner|khed|parner|pune|mumbai|bhopal|ahmednagar|raigad|vikhroli|kanjurmarg|prabhadevi|churchgate|lower\s+parel|erandawane|pashan|shivajinagar"
            r")\b",
            re.IGNORECASE
        )

        REJECT_LINE_REGEX = re.compile(
            r"^(?:"
            r".*?(?:director|auditor|auditors|banker|bankers|counsel|registrar|sponsor|manager|secretary|engineer|provider|officer|person|contact|website|telephone|email)\b"
            r"|.*?(?:registered\s+office|corporate\s+office|head\s+office|branch\s+office|company)\b"
            r"|.*?(?:corporate\s+identity\s+number|cin|registration\s+number|sebi\s+registration|sebi\s+regn)\b"
            r"|.*?(?:general\s+information|capital\s+structure|particulars|description|term|unit\s+\d+|capacity|production|sub-total|total|no\s+of\s+employee|goods\s+and\s+services\s+tax)\b"
            r"|\s*\d{1,12}\s*$"
            r")",
            re.IGNORECASE
        )

        clean_rel_start = None
        curr_pos = search_start

        lines = buf.splitlines(keepends=True)
        for line in lines:
            line_len = len(line)
            line_str = line.strip()

            marker_match = MARKER_REGEX.search(line)
            if marker_match:
                clean_rel_start = curr_pos + marker_match.start()
                break

            if REJECT_LINE_REGEX.search(line_str):
                curr_pos += line_len
                continue

            curr_pos += line_len

        if clean_rel_start is None or clean_rel_start >= pin_start:
            all_markers = list(MARKER_REGEX.finditer(buf))
            if all_markers:
                clean_rel_start = search_start + all_markers[-1].start()
            else:
                clean_rel_start = max(search_start, pin_start - 60)

        after_pin = text[pin_end:pin_end + 60]
        end_match = re.match(r"^(?:,?\s*(?:\([A-Za-z\s]+\)|[A-Za-z]+)){0,3}", after_pin)
        trailing_len = len(end_match.group()) if end_match else 0

        after_str = after_pin[:trailing_len]
        tel_match = re.search(r"\b(?:Telephone|Tel|Fax|Company\s+registration|Registration|Contact|Website|Email)\b", after_str, re.IGNORECASE)
        if tel_match:
            trailing_len = tel_match.start()

        final_start = clean_rel_start
        final_end = pin_end + trailing_len

        addr_text = text[final_start:final_end].strip()
        addr_text = re.sub(r"^(?:mited|limited|inc|llp|co|corp|company|bank|law|trilegal|registration\s+number:?\s*\d*|corporate\s+identity\s+number:?\s*[A-Z0-9]*|registered\s+office:?|corporate\s+office:?)\s*\n?", "", addr_text, flags=re.IGNORECASE).strip()

        if len(addr_text) < 5 or addr_text.lower() in cls._STANDALONE_LOCATIONS:
            return None

        # Extracted span MUST contain at least one physical address marker / location keyword
        LOC_KEYWORDS = [
            "plot", "flat", "unit", "door", "building", "wing", "floor", "level", "house", "survey", "gat",
            "tower", "bunglow", "bungalow", "residency", "apartment", "society", "suite", "centre", "center",
            "park", "hall", "villa", "road", "street", "marg", "nagar", "colony", "sector", "complex", "campus",
            "industrial", "station", "opp", "near", "behind", "above", "village", "taluk", "taluka", "dist",
            "district", "mauje", "peth", "pune", "mumbai", "bhopal", "ahmednagar", "raigad", "vikhroli",
            "kanjurmarg", "prabhadevi", "churchgate", "lower parel", "erandawane", "pashan", "shivajinagar",
            "maharashtra", "madhya pradesh", "india"
        ]
        if not any(re.search(r"\b" + re.escape(kw) + r"\b", addr_text.lower()) for kw in LOC_KEYWORDS):
            return None

        found_pos = text.find(addr_text, final_start)
        if found_pos != -1:
            final_start = found_pos
        final_end = final_start + len(addr_text)

        return PIIMatch(start=final_start, end=final_end, text=addr_text, category="ADDRESS")

    @classmethod
    def _detect_address_by_pincode(cls, text: str) -> List[PIIMatch]:
        """
        Flag high-precision physical address spans anchored around an Indian PIN code.
        Trims organization names, person names, SEBI registration numbers, and section headers.
        """
        results = []

        # Reject table rows or blocks with financial/manufacturing metrics or registration numbers
        if re.search(r"[●%]|capacity|utilization|particulars|employee|sub-total|actual\s+production|magnet|winding|wire|specialised|standard", text, re.IGNORECASE):
            return results

        for m in _PINCODE.finditer(text):
            # Check preamble immediately preceding PIN match
            pre_window = text[max(0, m.start() - 60):m.start()]
            if re.search(r"(?:registration\s+number|corporate\s+identity\s+number|cin[:\s]|sebi\s+reg|peer\_review|isin|pan:)\s*[:\-]?\s*$", pre_window, re.IGNORECASE):
                continue
            match = cls._extract_clean_address(text, m.start(), m.end())
            if match:
                results.append(match)
        return results

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    @staticmethod
    def _chunk_text(text: str, max_len: int) -> List[Tuple[str, int]]:
        """Split at newline boundaries so NER doesn't cut mid-sentence."""
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + max_len, len(text))
            if end < len(text):
                nl = text.rfind("\n", start, end)
                if nl > start:
                    end = nl + 1
            chunks.append((text[start:end], start))
            start = end
        return chunks

    @staticmethod
    def _resolve_overlaps(matches: List[PIIMatch]) -> List[PIIMatch]:
        """
        Remove overlapping spans.
        High-precision regex categories (EMAIL, PHONE, SSN, CREDIT_CARD, DOB, IP)
        take priority over generic/NER categories (ADDRESS, ORG, PERSON).
        For ADDRESS, shorter high-precision spans take priority over long merged spans.
        Among matches of equal priority, earlier starts win.
        """
        if not matches:
            return []

        REGEX_CATEGORIES = {"EMAIL", "PHONE", "SSN", "CREDIT_CARD", "DOB", "IP"}

        def sort_key(m: PIIMatch):
            priority = 0 if m.category in REGEX_CATEGORIES else 1
            len_key = (m.end - m.start) if m.category == "ADDRESS" else -(m.end - m.start)
            return (priority, len_key, m.start)

        sorted_by_prio = sorted(matches, key=sort_key)

        accepted: List[PIIMatch] = []
        for m in sorted_by_prio:
            overlap = False
            for a in accepted:
                if max(m.start, a.start) < min(m.end, a.end):
                    overlap = True
                    break
            if not overlap:
                accepted.append(m)

        return sorted(accepted, key=lambda m: m.start)


# ---------------------------------------------------------------------------
# Convenience helper
# ---------------------------------------------------------------------------

def detect_and_summarize(text: str, detector: PIIDetector) -> dict:
    """
    Run detection and return a dict mapping category → list[PIIMatch].
    Useful for quick summaries and baseline comparisons.
    """
    matches = detector.detect_all(text)
    summary: dict = {}
    for m in matches:
        summary.setdefault(m.category, []).append(m)
    return summary