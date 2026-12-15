
from PIL import Image, ImageDraw, ImageFont

# Create a white image
image = Image.new("RGB", (1000, 400), "white")

draw = ImageDraw.Draw(image)

# Add sample invoice information
text = """
INVOICE NUMBER: INV-TEST-001
CUSTOMER: XYZ Company
TOTAL AMOUNT: 200000
PAYMENT STATUS: PENDING
"""

draw.text((50, 50), text, fill="black")

# Save the image
image.save("scripts/test_invoice.png")

print("Test invoice image created successfully!")
