# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl==3.1.5"]
# ///
"""Turn the group sheet's .xlsx export into plain text, one tab after another.

    uv run scripts/sheet_to_text.py sheet.xlsx > sheet.txt

The text is what the sync job hashes and what the headless Claude reads. Hashing the
.xlsx itself doesn't work: Google stamps every export, so the file changes even when the
sheet doesn't. Cell values only, so formatting changes don't count as a change.
"""

import sys

from openpyxl import load_workbook


def main() -> None:
    wb = load_workbook(sys.argv[1], read_only=True, data_only=True)
    for ws in wb.worksheets:
        print(f"## Tab: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = [
                "" if v is None else str(v).replace("\t", " ").replace("\n", " / ") for v in row
            ]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                print("\t".join(cells))
        print()


if __name__ == "__main__":
    main()
