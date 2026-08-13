from docx import Document

INPUT_FILE = "input/Red Herring Prospectus.docx"


def read_document(file_path):
    document = Document(file_path)

    print("Document loaded successfully!")
    print("Paragraphs:", len(document.paragraphs))
    print("Tables:", len(document.tables))

    print("\n--- First 10 paragraphs ---")

    count = 0

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()

        if text:
            print(text)
            count += 1

        if count == 10:
            break


if __name__ == "__main__":
    read_document(INPUT_FILE)