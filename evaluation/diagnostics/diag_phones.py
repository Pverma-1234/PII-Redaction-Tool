"""Quick diagnostic — raw regex counts vs overlap-resolved counts."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.detector import _PHONE, _EMAIL, PIIDetector
from docx import Document

doc = Document("input/Red Herring Prospectus.docx")
parts = []
for para in doc.paragraphs:
    if para.text.strip():
        parts.append(para.text)
for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            if cell.text.strip():
                parts.append(cell.text)
full_text = "\n".join(parts)

# Raw regex counts (no NER, no overlap resolver)
emails = [m.group() for m in _EMAIL.finditer(full_text)]
phones_raw = [
    m.group() for m in _PHONE.finditer(full_text)
    if len(re.sub(r"\D", "", m.group())) >= 7
]

print(f"Raw EMAIL regex  : {len(emails)} total, {len(set(e.lower() for e in emails))} unique")
print(f"Raw PHONE regex  : {len(phones_raw)} total, {len(set(re.sub(r'D','',p) for p in phones_raw))} unique")
print()
print("Sample phones found (raw):")
for p in sorted(set(phones_raw))[:20]:
    print(" ", repr(p))

# Para-by-para detection (how redactor works)
print()
print("Para-by-para PHONE count (simulating redactor):")
os.environ["SPACY_MODEL"] = "en_core_web_sm"
det = PIIDetector(spacy_model="en_core_web_sm")

phone_para = []
for para_text in parts:
    for m in det.detect_all(para_text):
        if m.category == "PHONE":
            phone_para.append(m.text)

print(f"  Total: {len(phone_para)}, Unique: {len(set(phone_para))}")
print("  Samples:", phone_para[:10])
