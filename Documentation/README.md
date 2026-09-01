# GenAI Declaration Screening Workflow

This repository contains the workflow used to identify and review explicit declarations of generative AI use in DTU master thesis documents.

The workflow begins with metadata collection and PDF accessibility screening. It then converts the collected PDFs into structured text, retrieves possible declaration passages, assigns provisional rule based labels, supports manual validation, records an independent LLM classification, and produces frozen candidate and document annotation tables.

The workflow detects explicit textual evidence. It does not determine whether a thesis was written by AI from writing style.

## Workflow order

Run the stages in the following order. The output from one stage becomes the input for the next stage.

| Step | Main task | Tool or file | Input | Output |
| ---: | --- | --- | --- | --- |
| 1 | Export thesis metadata | DTU Findit | Repository search | Raw metadata CSV files |
| 2 | Prepare the Compute metadata | `metadata.ipynb` | Raw metadata CSV files | Clean and sampled Compute metadata |
| 3 | Prepare the remaining departments | `metadata_other_departments_2023_20g25.ipynb` | Raw metadata CSV files | Department and year queues |
| 4 | Screen accessibility | DTU Findit, browser, and CSV log | Prepared metadata queues | Downloaded PDFs and access decisions |
| 5 | Convert PDFs to structured text | `pdf_to_text.py` and `pdfminer.six` | Collected PDFs | Extracted JSON records |
| 6 | Clean extraction noise | `clean_text.py` | Extracted JSON records | Cleaned JSON records |
| 7 | Freeze the screening codebook | Written label guide | Label definitions and exclusions | One fixed decision guide |
| 8 | Retrieve candidate passages | `detection.py` | Cleaned JSON and metadata | Candidate evidence with context |
| 9 | Assign provisional rule labels | `detection.py` | Candidate context | Raw candidate and document tables |
| 10 | Validate every candidate manually | CSV viewer, cleaned JSON, and original PDF | Raw candidate table | Manual labels and evidence notes |
| 11 | Complete the independent review | Claude Sonnet 5 | Blinded candidate evidence | Independent labels and notes |
| 12 | Finalise document outcomes | Document review table | Verified evidence | Completed document reference |
| 13 | Validate and freeze annotation files | Validation checks | Completed review tables | Frozen candidate and document references |
| 14 | Create reproducible summaries | `Analysys.ipynb` | Frozen annotation tables | Tables, figures, metrics, and audit files |

Do not correct a downstream output by hand when the problem comes from an earlier stage. Fix the source stage and run the dependent stages again.

## Tools and why they are used

| Tool | Purpose |
| --- | --- |
| DTU Findit | Exports thesis metadata, locates thesis records, and provides accessible thesis PDFs |
| Excel or another CSV viewer | Inspects metadata, records accessibility decisions, and supports manual annotation |
| Jupyter Notebook | Runs metadata preparation and final summary code in visible and repeatable cells |
| Python | Runs the extraction, cleaning, screening, validation, and analysis workflow |
| `pandas` | Loads, combines, filters, deduplicates, groups, samples, and saves metadata tables |
| `pathlib`, `glob`, and `os` | Locates files, creates folders, and keeps input and output paths consistent |
| `pdfminer.six` | Checks whether PDF text is extractable and converts PDFs into text |
| `json` | Stores extracted text, cleaned text, status fields, paths, year, and department information |
| `re` | Applies GenAI vocabulary, author expressions, use patterns, negation patterns, headings, and context guards |
| `csv` | Writes portable candidate, document, no signal, and review tables |
| `tqdm` | Displays progress during PDF conversion |
| Claude Sonnet 5 | Provides an independent classification without seeing the rule or manual labels |
| Matplotlib | Creates reproducible figures from frozen tables |
| PDF viewer | Verifies extraction problems, headings, footnotes, quotations, tables, and bibliography boundaries |

## Repository structure

```text
thesis_project/
│
├── data/
│   ├── raw/
│   │   ├── metadata/
│   │   └── pdfs/
│   │       └── department/
│   │           └── year/
│   └── processed/
│       ├── text/
│       └── cleaned/
│
├── notebooks/
│   ├── metadata.ipynb
│   ├── metadata_other_departments_2023_20g25.ipynb
│   └── Analysys.ipynb
│
├── scripts/
│   ├── pdf_to_text.py
│   ├── clean_text.py
│   └── detection.py
│
├── results/
│   ├── annotations/
│   ├── logs/
│   └── chapter4_outputs/
│
├── requirements.txt
└── README.md
```

Keep raw metadata and source PDFs unchanged. Write processed text, screening files, and reviewed annotation files to separate folders.

## Environment setup

Python 3.10 or later is recommended because the scripts use modern type syntax.

```bash
python -m venv .venv
```

Activate the environment on Windows:

```bash
.venv\Scripts\activate
```

Activate the environment on macOS or Linux:

```bash
source .venv/bin/activate
```

Install the required packages:

```bash
pip install pandas pdfminer.six tqdm matplotlib jupyter
```

Record the installed versions:

```bash
python --version
pip freeze > requirements.txt
```

## 1. Prepare the metadata

Place the raw DTU Findit CSV exports under:

```text
data/raw/metadata/
```

Run `metadata.ipynb` for the initial Compute metadata frame.

The notebook:

1. Loads and combines the raw CSV files.
2. Normalises column names.
3. Retains the required metadata fields.
4. Removes rows with missing essential values.
5. Converts the publication year to an integer.
6. Keeps the selected years.
7. Filters the Compute records.
8. Removes duplicate repository identifiers.
9. Creates stable internal IDs and PDF filenames.
10. Samples records using the fixed random state.
11. Saves the prepared metadata CSV.

Run `metadata_other_departments_2023_20g25.ipynb` for the remaining departments.

The second notebook additionally:

1. Reviews and standardises department names.
2. Excludes Compute records already handled by the first notebook.
3. Groups records by department and year.
4. Creates a stable random queue inside each group.
5. Retains up to the planned queue size.
6. Assigns department codes and candidate ranks.
7. Saves the other department metadata table.

Confirm that `internal_id`, repository `id`, and `pdf_filename` are unique before continuing.

## 2. Screen accessibility and collect PDFs

Work through each department and year queue in order.

For every checked record:

1. Search the title or repository identifier in DTU Findit.
2. Open the thesis record.
3. Record whether the file is accessible, restricted, missing, or failed.
4. Download only accessible thesis PDFs.
5. Rename each PDF using its assigned `pdf_filename`.
6. Store it under the correct department and year folder.
7. Continue until the planned accessible target is reached or the queue ends.

Do not silently replace a restricted or missing thesis with another record. The next record must come from the prepared queue.

Before extraction, reconcile the downloaded filenames with the rows marked as accessible.

## 3. Convert PDFs to JSON

`pdf_to_text.py` reads the PDF tree recursively and creates one structured JSON record for every PDF.

The script uses `pdfminer.six` because it provides both extractability checks and configurable text extraction.

The extraction settings are:

```python
LAParams(
    char_margin=2.0,
    line_margin=0.1,
    word_margin=0.1,
)
```

The script records:

| Field | Meaning |
| --- | --- |
| `file_name` | Original local PDF filename |
| `file_stem` | Document identifier derived from the filename |
| `department` | Department inferred from the folder path |
| `year` | Publication year inferred from the folder path |
| `source_path` | Original PDF location |
| `relative_path` | Path relative to the PDF input folder |
| `page_count` | Number of PDF pages when available |
| `status` | Extraction outcome |
| `error` | Recorded exception or failure explanation |
| `text` | Extracted thesis text |
| `text_length` | Number of extracted characters |
| `needs_review` | Flag for manual extraction checking |

Before running the full collection, confirm the `PROJECT_ROOT`, `INPUT_FOLDER`, `OUTPUT_FOLDER`, and `SUMMARY_FILE` values inside `pdf_to_text.py`.

Run:

```bash
python scripts/pdf_to_text.py
```

Expected input:

```text
data/raw/pdfs/
```

Expected output:

```text
data/processed/text/
```

Test the script on a few PDFs before processing the full collection.

## 4. Clean the extracted text

`clean_text.py` removes spacing and line ending noise without changing the meaning or order of the text.

It performs only the following operations:

1. Converts carriage return line endings to standard newlines.
2. Collapses repeated spaces and tabs.
3. Reduces long runs of blank lines.
4. Removes whitespace from the beginning and end.

It does not translate, summarise, stem, lemmatise, or remove words.

Confirm the `PROJECT_ROOT`, `INPUT_DIR`, and `OUTPUT_DIR` values inside the script, then run:

```bash
python scripts/clean_text.py
```

Expected input:

```text
data/processed/text/
```

Expected output:

```text
data/processed/cleaned/
```

Compare several extracted and cleaned JSON records. The wording and passage order must remain unchanged.

## 5. Freeze the screening codebook

Use the same label definitions for rule classification, manual validation, and independent classification.

| Label | Meaning |
| --- | --- |
| `DECLARED_AI_USE` | The author, project team, thesis, or reported thesis work explicitly used a generative AI system |
| `DECLARED_NO_AI_USE` | The author or thesis explicitly states that generative AI was not used |
| `POSSIBLE_AI_DECLARATION` | Declaration style evidence exists, but the actor, system, or activity is not clear enough |
| `MENTION_ONLY` | Generative AI is mentioned, but author use or non use is not established |
| `NOT_DECLARATION` | The passage concerns research content, participants, another person, policy, guidance, citations, or another non author context |
| `NO_SIGNAL` | No declaration related candidate was retrieved for the document |

The detector must not infer GenAI use from writing style or from the absence of a declaration.

## 6. Run candidate retrieval and rule classification

Run the detector self tests first:

```bash
python scripts/detection.py --self-test
```

Then run the screening workflow:

```bash
python scripts/detection.py \
  --input-dir data/processed/cleaned \
  --output-dir results/annotations \
  --metadata-file data/processed/metadata_master_all_departments.csv \
  --context-units 3
```

On Windows PowerShell, use:

```powershell
python scripts/detection.py --input-dir data/processed/cleaned --output-dir results/annotations --metadata-file data/processed/metadata_master_all_departments.csv --context-units 3
```

The detector completes two separate tasks.

### Candidate retrieval

Candidate retrieval searches for GenAI terms and requires nearby declaration related context.

It uses:

1. Named GenAI tools and model families.
2. General GenAI and LLM expressions.
3. Author and thesis references.
4. Use and assistance expressions.
5. Explicit non use expressions.
6. Declaration and acknowledgement headings.
7. Context guards for ambiguous terms.

Each retrieved candidate keeps:

1. A local context used for provisional rule classification.
2. A wider full context used for manual and independent review.
3. Source JSON and document identifiers.
4. Context boundaries and detected terms.

### Provisional rule classification

The rule classifier applies checks in a fixed order.

1. Bibliography and citation context.
2. Participant and third party attribution.
3. Explicit author or thesis use.
4. Explicit author or thesis non use.
5. Possible declaration evidence.
6. Mention without confirmed author use.
7. Other non declaration contexts.

The rule label is provisional. It is not the manual reference.

## 7. Check the raw screening outputs

The detector writes the following files under `results/annotations/`:

| File | Purpose |
| --- | --- |
| `ai_declaration_candidate_screening_raw.csv` | One row for each retrieved candidate passage |
| `ai_declaration_document_screening_raw.csv` | One row for each processed thesis |
| `ai_declaration_no_signal_review.csv` | Documents without a retrieved declaration candidate |
| `ai_declaration_run_manifest.json` | Script version, paths, settings, counts, statuses, and runtime |

Keep these raw outputs unchanged. Create separate copies for manual and independent review.

## 8. Manually validate every candidate

Review every candidate, not only the passages predicted as declarations.

Use the same reading order for each row:

1. Read `local_context`.
2. Read `full_context` when the actor or activity is unclear.
3. Open the cleaned JSON when more surrounding text is required.
4. Open the original PDF when layout or section boundaries matter.
5. Assign `manual_label`.
6. Write a short `manual_note` identifying the actor and decisive evidence.

Check quotations, footnotes, declaration headings, participant use, research object use, bibliography entries, and qualified statements carefully.

## 9. Complete the independent LLM review

Use the same candidate passage, full context, and label definitions.

Do not provide:

1. The provisional rule label.
2. The manual label.
3. The manual note.
4. Another model decision.

Store the model output in `LLM_label` and `LLM_note`.

Record the model name, date, prompt version, access route, and any visible settings. A changed prompt or model should be treated as a new run.

## 10. Finalise the document reference

Create one final row for every collected thesis.

Use manually verified candidate evidence and any manually confirmed recovery evidence from document screening.

Keep the following cases separate:

1. Confirmed GenAI use.
2. Confirmed GenAI non use.
3. No declaration evidence.
4. Unusable or failed extraction.

Do not treat an extraction failure as evidence that no declaration exists.

## 11. Validate and freeze the annotation tables

The candidate table should contain:

| Field group | Required content |
| --- | --- |
| Identity | Department, year, document ID, and candidate ID |
| Location | Context boundaries and page information when available |
| Rule output | Provisional label, reason, detected terms, and declaration flag |
| Evidence | Local context, full context, and source JSON |
| Manual review | Manual label and manual note |
| Independent review | LLM label and LLM note |

The document table should contain one row for every collected thesis, including failed or unusable extraction records.

Before freezing the files, confirm:

1. Candidate IDs are unique.
2. Document IDs are unique.
3. Required labels and notes are complete.
4. Only allowed label values are present.
5. Every candidate links to a document row.
6. Every source JSON path can be resolved.
7. Raw rule output remains separate from manual and LLM fields.
8. Recovery decisions do not overwrite the original candidate run.

Save a dated or versioned copy of both completed tables. Any later annotation change requires a new version and regenerated dependent outputs.

## 12. Create summary outputs

Run `Analysys.ipynb` only after the candidate and document annotation files are frozen.

The notebook should:

1. Load the exact frozen input paths.
2. Check required columns and unique identifiers.
3. Print the label distributions before calculations.
4. Stop when an expected input check fails.
5. Calculate document summaries from document rows.
6. Calculate candidate summaries from candidate rows.
7. Compare rule and LLM predictions with the manual candidate reference.
8. Save tables and figures to a separate output folder.

Run:

```bash
jupyter notebook notebooks/Analysys.ipynb
```

Do not type final values directly into the notebook. Every reported value must be calculated from a named frozen column.

## Reproducibility checks

Complete these checks before handing over the project:

1. Raw metadata exports remain unchanged.
2. Sampling seeds and department name mappings are recorded.
3. Accessibility decisions reconcile with downloaded PDFs.
4. Every collected PDF has an extraction record.
5. Extracted and cleaned JSON files are stored separately.
6. The codebook version is recorded.
7. Detector self tests pass.
8. Every candidate has source provenance and two context windows.
9. Raw detector outputs are preserved.
10. Every candidate has a manual label and evidence note.
11. Independent review remains blind to rule and manual decisions.
12. Every collected thesis has one document row.
13. Failed extractions remain visible.
14. Candidate and document references are frozen before summaries are created.
15. A final output can be traced back to its annotation row, cleaned JSON, extracted JSON, metadata row, and source PDF.

## Important boundaries

1. Candidate retrieval is not the same as candidate classification.
2. A provisional rule label is not a final manual decision.
3. Candidate rows must not be counted as document rows.
4. Independent LLM classification is not the manual reference.
5. A document with no retrieved signal may still require recovery screening.
6. A processing failure must not be converted into a negative declaration decision.

## Main project files

| File | Role |
| --- | --- |
| `metadata.ipynb` | Prepares the initial Compute metadata frame |
| `metadata_other_departments_2023_20g25.ipynb` | Prepares the remaining department and year queues |
| `metadata_master_all_departments.csv` | Stores the combined prepared metadata |
| `pdf_to_text.py` | Converts the collected PDFs into structured JSON records |
| `clean_text.py` | Applies minimal whitespace cleaning |
| `detection.py` | Retrieves candidates and assigns provisional rule labels |
| `ai_declaration_candidate_screening_manual_review_v2.csv` | Stores the reviewed candidate reference |
| `ai_declaration_document_screening_manual_review.csv` | Stores the reviewed document reference |
| `Candidate.xlsx` | Provides an optional working view of candidate annotations |
| `Analysys.ipynb` | Produces repeatable summaries from frozen references |
| `GenAI Declaration Workflow Reproducibility Handbook.pdf` | Provides detailed workflow and handover guidance |

## Author

Md Rasel Mahmud  
Master of Science in Computer Science and Engineering  
Technical University of Denmark
