
import openpyxl


def extract_data_from_excel(file_path: str) -> list:
    """
    Extract data from all worksheets in an Excel file.
    """

    workbook = openpyxl.load_workbook(
        file_path,
        data_only=True,
        read_only=True
    )

    extracted_data = []

    try:
        for sheet in workbook.worksheets:

            rows = sheet.iter_rows(values_only=True)

            headers = next(rows, None)

            if not headers:
                continue

            headers = [
                str(header).strip() if header is not None else f"column_{index + 1}"
                for index, header in enumerate(headers)
            ]

            for row in rows:

                if all(value is None for value in row):
                    continue

                record = {
                    headers[index]: value
                    for index, value in enumerate(row)
                    if index < len(headers)
                }

                extracted_data.append({
                    "sheet_name": sheet.title,
                    "data": record
                })

    finally:
        workbook.close()

    return extracted_data
