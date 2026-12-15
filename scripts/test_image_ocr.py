
import sys
from pathlib import Path

# Add the project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.image_ocr import (
    extract_text_from_image
)

image_path = PROJECT_ROOT / "scripts" / "test_invoice.png"

extracted_text = extract_text_from_image(str(image_path))

print("OCR EXTRACTION RESULT")
print("---------------------")
print(extracted_text)
