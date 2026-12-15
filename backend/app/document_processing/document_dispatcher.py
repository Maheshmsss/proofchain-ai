
from pathlib import Path

from backend.app.document_processing.pdf_extractor import (
    extract_text_from_pdf
)

from backend.app.document_processing.excel_extractor import (
    extract_data_from_excel
)

from backend.app.document_processing.csv_extractor import (
    extract_data_from_csv
)

from backend.app.document_processing.image_ocr import (
    extract_text_from_image
)


def process_document(file_path: str):

    extension = Path(file_path).suffix.lower()

    # PDF extraction
    if extension == ".pdf":
        return extract_text_from_pdf(file_path)

    # Excel extraction
    elif extension == ".xlsx":
        return extract_data_from_excel(file_path)

    elif extension == ".docx":
        from backend.app.services.phase5_extraction import combine_sections, extract_sections
        return combine_sections(extract_sections(file_path))

    elif extension == ".txt":
        from backend.app.services.phase5_extraction import combine_sections, extract_sections
        return combine_sections(extract_sections(file_path))

    # CSV extraction
    elif extension == ".csv":
        return extract_data_from_csv(file_path)

    # Image OCR
    elif extension in [".jpg", ".jpeg", ".png"]:
        return extract_text_from_image(file_path)

    else:
        raise ValueError(
            f"Unsupported document format: {extension}"
        )
