from docx import Document

path = "output/Red_Herring_Prospectus_redacted.docx"

doc = Document(path)

print("=" * 70)
print("REDACTED DOCUMENT CHECK")
print("=" * 70)

count = 0

for paragraph in doc.paragraphs:
    text = paragraph.text.strip()

    if text:
        print(text[:300])
        count += 1

        if count >= 30:
            break

print("\nChecking tables...")

table_count = 0

for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            text = cell.text.strip()

            if text:
                print(text[:300])
                table_count += 1

                if table_count >= 20:
                    break

        if table_count >= 20:
            break

    if table_count >= 20:
        break

print("\nCheck complete.")