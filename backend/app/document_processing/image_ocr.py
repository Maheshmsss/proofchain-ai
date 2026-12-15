
from PIL import Image
import pytesseract


def extract_text_from_image(file_path: str) -> str:
    """
    Extract text from JPG and PNG images using Tesseract OCR.
    """

    with Image.open(file_path) as image:

        # Convert image into RGB format
        image = image.convert("RGB")

        # Extract text using Tesseract
        extracted_text = pytesseract.image_to_string(
            image,
            lang="eng"
        )

    return extracted_text.strip()
