from pathlib import Path
import json
import re


# Paths
PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR    = PROJECT_ROOT / "data" / "processed" / "text"
OUTPUT_DIR   = PROJECT_ROOT / "data" / "processed" / "cleaned"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


#Cleanfunction

def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # normalize line breaks
    text = re.sub(r"[ \t]+",  " ",    text)                # collapse spaces/tabs
    text = re.sub(r"\n{3,}", "\n\n",  text)                # max 2 blank lines
    return text.strip()


#Main

json_files = sorted(INPUT_DIR.rglob("*.json"))
print(f"Found {len(json_files)} files to clean")

for json_file in json_files:
    record = json.loads(json_file.read_text(encoding="utf-8"))

    cleaned = clean_text(record.get("text", ""))

    cleaned_record = {
        "file_name"   : record.get("file_name"),
        "file_stem"   : record.get("file_stem"),
        "year"        : record.get("year"),
        "status"      : record.get("status"),
        "cleaned_text": cleaned,
        "text_length" : len(cleaned),
        "error"       : record.get("error"),
    }

    out = OUTPUT_DIR / json_file.relative_to(INPUT_DIR)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cleaned_record, ensure_ascii=False, indent=2), encoding="utf-8")

print("Cleaning complete.")