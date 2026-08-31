from __future__ import annotations

import json
import os
from pathlib import Path

from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfparser import PDFParser
from tqdm import tqdm


# ---------------------------------------------------------------------
# 1. Paths and settings
# ---------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FOLDER = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "pdfs"
)

OUTPUT_FOLDER = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "text"
)

SUMMARY_FILE = (
    PROJECT_ROOT
    / "results"
    / "logs"
    / "conversion_results_all.json"
)

BATCH_SIZE = 20
SKIP_INDICES: set[int] = set()

OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
SUMMARY_FILE.parent.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------
# 2. PDF helper functions
# ---------------------------------------------------------------------

def is_valid_pdf(path: Path) -> bool:
    """Check whether the PDF can be opened and its text can be extracted."""

    try:
        with path.open("rb") as file:
            parser = PDFParser(file)
            document = PDFDocument(parser)
            return document.is_extractable

    except Exception:
        return False


def get_page_count(path: Path) -> int | None:
    """Return the number of pages in the PDF."""

    try:
        with path.open("rb") as file:
            parser = PDFParser(file)
            document = PDFDocument(parser)

            pages = document.catalog["Pages"].resolve()
            return int(pages["Count"])

    except Exception:
        return None


def extract_pdf_text(path: Path) -> str:
    """Extract text from one PDF using pdfminer."""

    laparams = LAParams(
        char_margin=2.0,
        line_margin=0.1,
        word_margin=0.1,
    )

    return extract_text(
        str(path),
        laparams=laparams,
    )


def needs_review(
    status: str,
    text_length: int,
    page_count: int | None,
) -> str:
    """Decide whether the extracted document needs manual checking."""

    if status != "ok":
        return "yes"

    if text_length < 500:
        return "yes"

    if (
        page_count is not None
        and page_count >= 10
        and text_length < 2000
    ):
        return "yes"

    return "no"


# ---------------------------------------------------------------------
# 3. Folder information
# ---------------------------------------------------------------------

def get_folder_information(path: Path) -> tuple[Path, str, str]:
    """
    Return relative path, department and year.

    Expected input structure:

    data/raw/pdfs/
        Department Name/
            2023/
                thesis.pdf
    """

    relative_path = path.relative_to(INPUT_FOLDER)
    parent_parts = relative_path.parts[:-1]

    year = ""
    year_position: int | None = None

    # Find a four-digit year folder
    for position, folder_name in enumerate(parent_parts):
        if len(folder_name) == 4 and folder_name.isdigit():
            year = folder_name
            year_position = position
            break

    # Everything before the year is treated as the department path
    if year_position is not None:
        department = " / ".join(parent_parts[:year_position])
    elif parent_parts:
        department = parent_parts[0]
    else:
        department = ""

    return relative_path, department, year


# ---------------------------------------------------------------------
# 4. Process one PDF
# ---------------------------------------------------------------------

def process_pdf(path: Path, global_index: int) -> dict:
    """Extract text and return one complete JSON record."""

    relative_path, department, year = get_folder_information(path)
    page_count = get_page_count(path)

    base_record = {
        "file_name": path.name,
        "file_stem": path.stem,
        "department": department,
        "year": year,
        "source_path": str(path),
        "relative_path": str(relative_path),
        "extraction_method": "pdfminer",
        "global_index": global_index,
        "page_count": page_count,
    }

    if global_index in SKIP_INDICES:
        return {
            **base_record,
            "status": "skipped",
            "text": "",
            "text_length": 0,
            "error": None,
            "needs_review": "yes",
        }

    if not is_valid_pdf(path):
        return {
            **base_record,
            "status": "invalid_pdf",
            "text": "",
            "text_length": 0,
            "error": "PDF is not extractable",
            "needs_review": "yes",
        }

    try:
        extracted_text = extract_pdf_text(path)

        if extracted_text and extracted_text.strip():
            text = extracted_text
            status = "ok"
            error = None
        else:
            text = ""
            status = "empty_text"
            error = None

    except Exception as exception:
        text = ""
        status = "error"
        error = str(exception)

    text_length = len(text.strip())

    return {
        **base_record,
        "status": status,
        "text": text,
        "text_length": text_length,
        "error": error,
        "needs_review": needs_review(
            status,
            text_length,
            page_count,
        ),
    }


# ---------------------------------------------------------------------
# 5. Main processing
# ---------------------------------------------------------------------

def run() -> None:
    """Find every PDF, process it and preserve its folder structure."""

    if not INPUT_FOLDER.exists():
        raise FileNotFoundError(
            f"Input folder was not found:\n{INPUT_FOLDER}"
        )

    pdf_files = sorted(
        Path(directory) / file_name
        for directory, _, file_names in os.walk(INPUT_FOLDER)
        for file_name in file_names
        if file_name.lower().endswith(".pdf")
    )

    total_files = len(pdf_files)

    if total_files == 0:
        print(f"No PDF files found in:\n{INPUT_FOLDER}")
        return

    total_batches = (
        total_files + BATCH_SIZE - 1
    ) // BATCH_SIZE

    print(
        f"Found {total_files} PDF files "
        f"→ {total_batches} batches"
    )

    summary: list[dict] = []

    for batch_index in range(total_batches):
        batch_start = batch_index * BATCH_SIZE
        batch_end = batch_start + BATCH_SIZE

        batch_files = pdf_files[batch_start:batch_end]

        print(
            f"\nBatch {batch_index + 1}/{total_batches} "
            f"({len(batch_files)} files)"
        )

        progress_bar = tqdm(
            batch_files,
            desc=f"Batch {batch_index + 1}",
        )

        for local_index, pdf_path in enumerate(progress_bar):
            global_index = batch_start + local_index

            record = process_pdf(
                pdf_path,
                global_index,
            )

            # Preserve the complete input folder structure.
            #
            # Input:
            # pdfs/Department/2023/thesis.pdf
            #
            # Output:
            # text/Department/2023/thesis.json

            relative_pdf_path = pdf_path.relative_to(INPUT_FOLDER)
            relative_json_path = relative_pdf_path.with_suffix(".json")

            output_file = OUTPUT_FOLDER / relative_json_path

            output_file.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            output_file.write_text(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            summary.append(
                {
                    "file_name": record["file_name"],
                    "file_stem": record["file_stem"],
                    "department": record["department"],
                    "year": record["year"],
                    "relative_path": record["relative_path"],
                    "status": record["status"],
                    "text_length": record["text_length"],
                    "page_count": record["page_count"],
                    "error": record["error"],
                    "global_index": record["global_index"],
                    "needs_review": record["needs_review"],
                }
            )

    SUMMARY_FILE.write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\nPDF-to-text conversion completed.")
    print(f"PDF files processed: {total_files}")
    print(f"Text output folder: {OUTPUT_FOLDER}")
    print(f"Summary file: {SUMMARY_FILE}")


if __name__ == "__main__":
    run()