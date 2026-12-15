
import csv


def extract_data_from_csv(file_path: str) -> list:
    """
    Extract rows from CSV files.
    Automatically detects comma, semicolon, or tab separators.
    """

    extracted_data = []

    with open(
        file_path,
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as csv_file:

        # Read a small sample to detect the separator
        sample = csv_file.read(8192)
        csv_file.seek(0)

        try:
            dialect = csv.Sniffer().sniff(
                sample,
                delimiters=",;\t"
            )
        except csv.Error:
            dialect = csv.excel

        reader = csv.DictReader(
            csv_file,
            dialect=dialect
        )

        for row in reader:
            extracted_data.append(row)

    return extracted_data
