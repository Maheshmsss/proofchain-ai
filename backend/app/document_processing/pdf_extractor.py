
import pymupdf
import re


def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract and clean text from all pages of a PDF.
    """

    extracted_pages = []

    pdf_document = pymupdf.open(file_path)

    try:
        for page_number, page in enumerate(pdf_document):

            page_text = page.get_text()

            # Remove excessive spaces and blank lines
            page_text = re.sub(r"[ \t]+", " ", page_text)
            page_text = re.sub(r"\n{3,}", "\n\n", page_text)

            extracted_pages.append(
                f"--- Page {page_number + 1} ---\n{page_text.strip()}"
            )

    finally:
        pdf_document.close()

    return "\n\n".join(extracted_pages)
