from __future__ import annotations

import argparse
import csv
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


# =============================================================================
# 1. PATHS, SETTINGS, LABELS, AND CSV COLUMNS
# =============================================================================


def find_project_root() -> Path:
    """Find the folder that contains data/processed/cleaned."""

    script_folder = Path(__file__).resolve().parent
    possible_folders = [Path.cwd().resolve(), script_folder, *script_folder.parents]

    for folder in possible_folders:
        if (folder / "data" / "processed" / "cleaned").is_dir():
            return folder

    # A clear fallback is safer than assuming that the script is exactly two
    # folders below the project root.
    return Path.cwd().resolve()


PROJECT_ROOT = find_project_root()
DEFAULT_INPUT_DIR = PROJECT_ROOT / "data" / "processed" / "cleaned"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results" / "annotations"

DOCUMENT_CSV_NAME = "ai_declaration_document_screening_raw.csv"
CANDIDATE_CSV_NAME = "ai_declaration_candidate_screening_raw.csv"
RUN_MANIFEST_NAME = "ai_declaration_run_manifest.json"
NO_SIGNAL_REVIEW_CSV_NAME = "ai_declaration_no_signal_review.csv"
SCRIPT_VERSION = "9.7-declaration-focused-retrieval"

NO_SIGNAL_REVIEW_COLUMNS = [
    "department",
    "year",
    "document_id",
    "source_json",
    "rule_label",
    "LLM_label",
    "LLM_note",
]

LABEL_PRIORITY = {
    "NO_SIGNAL": 0,
    "NOT_DECLARATION": 1,
    "MENTION_ONLY": 2,
    "POSSIBLE_AI_DECLARATION": 3,
    "DECLARED_NO_AI_USE": 4,
    "DECLARED_AI_USE": 5,
}

DOCUMENT_COLUMNS = [
    # Document identity
    "department",
    "year",
    "document_id",

    # Automated screening summary
    "screening_status",
    "analysis_note",
    "provisional_labels",
    "self_declaration",
    "reason",
    "tools_or_terms",

    # Declaration-quality evidence
    "tool_mentioned",
    "purpose_explained",
    "documentation_found",
    "dtu_policy_assessment",
    "dtu_policy_notes",

    # Retrieval counts and combined evidence
    "broad_signal_count",
    "candidate_count",
    "all_candidate_passages",

    # Final review fields
    "manual_label",
    "manual_note",
    "LLM_label",
    "LLM_note",

    # Concise manual validation of the provisional rule-based DTU assessment
    "manual_dtu_note",

    # Stable provenance for reproducibility
    "source_json",
]

CANDIDATE_COLUMNS = [
    # Candidate identity and location
    "department",
    "year",
    "document_id",
    "candidate_id",
    "pages",
    "local_context_start",
    "local_context_end",

    # Automated classification
    "label",
    "self_declaration",
    "reason",
    "tools_or_terms",

    # Main passage to read during review
    "local_context",

    # Declaration-quality evidence
    "tool_mentioned",
    "purpose_explained",
    "documentation_found",
    "dtu_policy_assessment",
    "dtu_policy_notes",

    # Wider passage for difficult or ambiguous cases
    "full_context_start",
    "full_context_end",
    "full_context",

    # Final review fields
    "manual_label",
    "manual_note",
    "LLM_label",
    "LLM_note",

    # Concise manual validation of the provisional rule-based DTU assessment
    "manual_dtu_note",

    "source_json",
]


# =============================================================================
# 2. READABLE GENAI TERMS AND SIGNAL PATTERNS
# =============================================================================

AI_TERM_PATTERNS = [
    r"chat[-\s]*gpt",
    r"openai",
    r"gpt(?:[-\s]*(?:3(?:\.5)?|4(?:o|\.\d+|[-\s]*turbo)?|5(?:\.\d+)?))?",
    r"github\s+copilot",
    r"microsoft(?:\s+365)?\s+copilot",
    r"copilot",
    r"gemini",
    r"google\s+bard",
    r"bard",
    r"claude",
    r"anthropic",
    r"perplexity",
    r"grok",
    r"bing\s+ai",
    r"grammarly",
    r"quillbot",
    r"paperpal",
    r"jenn?[iy]\s+ai",
    r"scispace",
    r"notebook\s*lm",
    r"notion\s+ai",
    r"deepl(?:\s+write)?",
    r"wordtune",
    r"writefull",
    r"writesonic",
    r"elicit",
    r"consensus\.app",
    r"consensus\s+ai(?:\s+(?:app|tool))?",
    r"consensus\s+(?:app|tool)",
    r"consensus\s+search\s+tool",
    r"jasper(?:\s+ai)?",
    r"chatpdf",
    r"askyourpdf",
    r"codeium",
    r"tabnine",
    r"cursor(?:\s+ai)?",
    r"amazon\s+q",
    r"dall[-\s]*e",
    r"midjourney",
    r"stable\s+diffusion",
    r"llama(?:[-\s]*\d+(?:\.\d+)?)?",
    r"mistral",
    r"mixtral",
    r"deepseek",
    r"kunstig\s+intelligens",
    r"(?:stor(?:e)?\s+)?sprogmodel(?:ler)?",
    r"generative\s+(?:artificial\s+intelligence|ai)",
    r"gen\s*ai",
    r"genai",
    r"ai\s+(?:tool|tools|assistant|assistants|chatbot|chatbots)",
    r"artificial\s+intelligence\s+(?:tool|tools|assistant|assistants)",
    r"large[-\s]*language[-\s]*models?",
    r"llms?",
]

ASSISTANT_TOOL_PATTERNS = [
    r"chat[-\s]*gpt",
    r"gpt(?:[-\s]*(?:3(?:\.5)?|4(?:o|\.\d+|[-\s]*turbo)?|5(?:\.\d+)?))?",
    r"copilot",
    r"gemini",
    r"claude",
    r"perplexity",
    r"grok",
    r"bing\s+ai",
    r"grammarly",
    r"quillbot",
    r"paperpal",
    r"jenn?[iy]\s+ai",
    r"scispace",
    r"notebook\s*lm",
    r"notion\s+ai",
    r"deepl(?:\s+write)?",
    r"wordtune",
    r"writefull",
    r"writesonic",
    r"elicit",
    r"consensus\.app",
    r"consensus\s+ai(?:\s+(?:app|tool))?",
    r"consensus\s+(?:app|tool)",
    r"consensus\s+search\s+tool",
    r"jasper(?:\s+ai)?",
    r"chatpdf",
    r"askyourpdf",
    r"codeium",
    r"tabnine",
    r"cursor(?:\s+ai)?",
    r"amazon\s+q",
    r"deepseek(?:[-\s]+(?:v\d+(?:\.\d+)?|r\d+(?:\.\d+)?|coder|chat))?",
    r"dall[-\s]*e",
    r"midjourney",
    r"generative\s+(?:artificial\s+intelligence|ai)",
    r"gen\s*ai",
    r"genai",
    r"ai\s+(?:tool|tools|assistant|assistants|chatbot|chatbots)",
]


def alternatives(patterns: list[str]) -> str:
    """Join a readable list of regex pieces into one non capturing group."""

    return "(?:" + "|".join(patterns) + ")"


AI_TERM = alternatives(AI_TERM_PATTERNS)
ASSISTANT_TOOL = alternatives(ASSISTANT_TOOL_PATTERNS)
GENERIC_AI = r"(?:ai|artificial\s+intelligence)"
ANY_AI = rf"(?:{AI_TERM}|{GENERIC_AI})"

AI_RE = re.compile(rf"\b{AI_TERM}\b", re.IGNORECASE)
ANY_AI_RE = re.compile(rf"\b{ANY_AI}\b", re.IGNORECASE)
ASSISTANT_TOOL_RE = re.compile(rf"\b{ASSISTANT_TOOL}\b", re.IGNORECASE)

CONTEXTUAL_BARE_AI_RE = re.compile(
    r"\b(?:"
    r"(?:use|used|using|non[-\s]?use|without\s+using|declaration|disclosure|statement)"
    r".{0,45}(?:ai|artificial\s+intelligence)|"
    r"(?:ai|artificial\s+intelligence).{0,45}"
    r"(?:tool|assistant|chatbot|writing|proofread|edit|translate|code|debug|"
    r"declare|disclos|acknowledg|was\s+used|were\s+used|not\s+used)|"
    r"ai[-\s]+generated\s+(?:text|code|image|figure|content)"
    r")\b",
    re.IGNORECASE | re.DOTALL,
)


AMBIGUOUS_TERMS = {
    "cursor",
    "bard",
    "claude",
    "gemini",
    "llama",
    "grok",
    "perplexity",
    "elicit",
    "scispace",
}


def normalize_ambiguous_match(value: str) -> str:
    """Reduce a matched AI_RE string to its base name for AMBIGUOUS_TERMS
    lookups. AI_TERM_PATTERNS' "llama" alternative optionally captures a
    trailing version number (e.g. "Llama 3.1", "Llama-2"), so a plain
    casefold of the raw match would not equal the bare "llama" entry in
    AMBIGUOUS_TERMS and would wrongly be treated as an unambiguous, always-
    trusted term -- silently bypassing the ambiguous-term safety net for
    any versioned Llama mention (e.g. "Llama 3.1 70B was selected...").
    """

    return re.sub(r"[-\s]*\d+(?:\.\d+)?$", "", value.strip()).strip().casefold()


AI_CONTEXT_CUE_RE = re.compile(
    r"\b(?:ai|artificial\s+intelligence|genai|generative\s+ai|"
    r"generative\s+artificial\s+intelligence|chatbot|large\s+language\s+models?|"
    r"llms?|openai|anthropic|google\s+(?:gemini|bard|ai)|meta\s+ai|xai|"
    r"prompt(?:ed|ing|s)?|\.ai\b|\.app\b|"
    r"literature\s+search|proofread(?:ing)?|brainstorm(?:ing)?|"
    r"code\s+generation|coding\s+assistance|debug(?:ging|ged)?|"
    r"thematic\s+analysis|qualitative\s+cod(?:e|ing)|transcri(?:be|bed|ption)|"
    r"synthetic\s+(?:data|text|sentences?)|paraphras(?:e|ed|ing)|"
    r"rewrit(?:e|ing|ten)|summari[sz](?:e|ed|ing))\b",
    re.IGNORECASE,
)


def has_strong_ai_context(text: str) -> bool:
    """Decide whether a passage's AI-looking hits are trustworthy enough for
    the loosest, most generic use/no-use patterns to act on.

    True when at least one match is an unambiguous AI term (e.g. "ChatGPT",
    "OpenAI", "Copilot"); when an ambiguous term (e.g. "consensus", "Bard")
    appears together with a disambiguating cue word; or when two distinct
    ambiguous terms co-occur, since unrelated homonyms rarely appear
    together by coincidence (e.g. "Consensus and Perplexity").
    """

    matches = {normalize_ambiguous_match(match.group(0)) for match in AI_RE.finditer(text)}
    if CONTEXTUAL_BARE_AI_RE.search(text):
        matches.add("contextual bare ai")
    if not matches:
        return False

    if any(value not in AMBIGUOUS_TERMS for value in matches):
        return True

    if AI_CONTEXT_CUE_RE.search(text):
        return True

    return len(matches) >= 2


DECLARATION_HEADING_RE = re.compile(
    r"\b(?:"
    r"declaration\s+(?:on|of|regarding|about)\s+(?:the\s+)?use\s+of\s+"
    r"(?:generative\s+)?(?:ai|artificial\s+intelligence)|"
    r"declaration\s+of\s+ai(?:[-\s]assisted\s+technologies)?|"
    r"(?:generative\s+)?ai\s+(?:use\s+)?(?:declaration|statement|disclosure)|"
    r"(?:statement|disclosure)\s+(?:on|of|regarding|about)\s+(?:the\s+)?"
    r"use\s+of\s+(?:generative\s+)?(?:ai|artificial\s+intelligence)|"
    r"use\s+of\s+(?:generative\s+)?(?:ai|artificial\s+intelligence)\s+"
    r"(?:declaration|statement|disclosure)|"
    r"acknowledg(?:e)?ment\s+of\s+(?:generative\s+)?ai\s+use|"
    r"disclaimer.{0,60}(?:generative\s+ai|genai)|"
    r"(?:generative\s+ai|genai).{0,60}disclaimer"
    r")\b",
    re.IGNORECASE | re.DOTALL,
)

SELF = (
    r"(?:i|we|my|our|the\s+author|the\s+authors|the\s+researcher|"
    r"the\s+researchers)"
)

SELF_OR_DOCUMENT = (
    rf"(?:{SELF}|this\s+thesis|this\s+report|this\s+paper|this\s+work|"
    r"this\s+study|the\s+thesis|the\s+report|the\s+paper|the\s+manuscript|"
    r"the\s+document)"
)

DOCUMENT_PART = (
    r"(?:thesis|report|paper|manuscript|text|language|writing|draft|section|"
    r"introduction|abstract|code|scripts?|analysis|tables?|figures?|images?|"
    r"content|document|transcripts?|interview\s+guide|survey|questionnaire|work)"
)

USE_VERB = (
    r"(?:use|used|using|utilize|utilized|utilizing|utilise|utilised|utilising|"
    r"employ|employed|employing|apply|applied|rely|relied|leverage|leveraged|"
    r"ask|asked|query|queried|prompt|prompted|consult|consulted|"
    r"receive|received|obtain|obtained)"
)

ASSIST_VERB = (
    r"(?:assist|assisted|help|helped|support|supported|generate|generated|"
    r"write|wrote|written|draft|drafted|edit|edited|proofread|proofread(?:ing)?|"
    r"correct|corrected|improve|improved|refine|refined|rewrite|rewrote|"
    r"rewritten|translate|translated|summari[sz](?:e|ed)|paraphrase|"
    r"paraphrased|brainstorm|brainstormed|code|coded|debug|debugged|analyse|"
    r"analysed|analyze|analyzed|create|created|produce|produced|structure|"
    r"structured|revise|revised|format|formatted|organize|organized|clarify|"
    r"clarified|transcribe|transcribed)"
)

PRONOUN_REFERENCE = (
    r"(?:it|this\s+(?:tool|model|assistant|system)|that\s+(?:tool|model|assistant)|"
    r"the\s+(?:tool|model|assistant|chatbot|system)|the\s+same\s+(?:tool|model))"
)

PURPOSE_RE = re.compile(
    r"\b(?:writing|drafting|proofread(?:ing)?|grammar|spelling|language|clarity|"
    r"style|wording|editing|translation|summari[sz](?:e|ed|ing)|brainstorm(?:ing)?|"
    r"outline|rewrit(?:e|ing|ten)|paraphras(?:e|ed|ing)|literature\s+search|"
    r"search\s+terms?|synonyms?|feedback|code\s+generation|coding\s+assistance|"
    r"coding|debug(?:ging|ged)?|data\s+analysis|thematic\s+analysis|"
    r"qualitative\s+cod(?:e|ing)|interview\s+questions?|interview\s+guide|"
    r"survey\s+questions?|questionnaire|transcri(?:be|bed|ption)|table|figure|"
    r"image|illustration|synthetic\s+(?:data|text|sentences?)|data\s+generation|"
    r"presentation|formatting|structur(?:e|ing)|idea\s+generation|"
    r"research\s+questions?)\b",
    re.IGNORECASE,
)

DISCLOSURE_CUE_RE = re.compile(
    r"\b(?:acknowledg(?:e|es|ed|ing)|disclos(?:e|es|ed|ure)|"
    r"declar(?:e|es|ed|ation)|thank(?:s|ed|ing)?|assistance|"
    r"with\s+the\s+help\s+of|with\s+the\s+assistance\s+of|limited\s+to|"
    r"solely|exclusively|only|prompt\s+history|prompt\s+log)\b",
    re.IGNORECASE,
)

THIRD_PARTY_RE = re.compile(
    rf"\b(?:participants?|respondents?|interviewees?|students?|pupils?|teachers?|"
    rf"users?|subjects?|previous\s+studies|other\s+authors?)\b.{{0,120}}"
    rf"\b(?:{USE_VERB}|{ASSIST_VERB})\b.{{0,120}}\b{ANY_AI}\b",
    re.IGNORECASE | re.DOTALL,
)

CITATION_USE_RE = re.compile(
    rf"(?:according\s+to\s+[A-Z][A-Za-z'’-]+|"
    rf"[A-Z][A-Za-z'’-]+(?:\s+et\s+al\.)?\s*\(20\d{{2}}[a-z]?\))"
    rf".{{0,140}}\b{ANY_AI}\b.{{0,80}}\b(?:{USE_VERB}|{ASSIST_VERB})\b|"
    rf"(?:according\s+to\s+[A-Z][A-Za-z'’-]+|"
    rf"[A-Z][A-Za-z'’-]+(?:\s+et\s+al\.)?\s*\(20\d{{2}}[a-z]?\))"
    rf".{{0,140}}\b(?:{USE_VERB}|{ASSIST_VERB})\b.{{0,80}}\b{ANY_AI}\b",
    re.IGNORECASE | re.DOTALL,
)

GUIDANCE_RE = re.compile(
    rf"\b(?:if\s+you|you\s+(?:should|must|may|can|could|shall|do\s+not)|"
    rf"students?\s+(?:should|must|may|can|shall)|"
    rf"candidates?\s+(?:should|must|may|can|shall))\b.{{0,180}}\b{ANY_AI}\b",
    re.IGNORECASE | re.DOTALL,
)

EXAMPLE_RE = re.compile(
    r"\b(?:for\s+example|e\.g\.|sample\s+(?:statement|declaration)|template|"
    r"illustrative\s+statement|the\s+policy\s+states?|guidelines?\s+(?:state|say)|"
    r"authors?\s+should\s+(?:write|declare|state)|a\s+declaration\s+may\s+read)\b",
    re.IGNORECASE,
)

HYPOTHETICAL_RE = re.compile(
    rf"(?:\b(?:future\s+work|in\s+the\s+future|future\s+studies)\b.{{0,150}}"
    rf"\b(?:may|might|could|would|will|plan|intend|propose)\b.{{0,100}}\b{ANY_AI}\b|"
    rf"\b{ANY_AI}\b.{{0,50}}\b(?:may|might|could|would|can)\b.{{0,55}}"
    rf"\b(?:be\s+)?(?:used|applied|employed)\b|"
    rf"\b(?:may|might|could|would|can)\b.{{0,50}}\b(?:use|apply|employ)\b"
    rf".{{0,80}}\b{ANY_AI}\b)",
    re.IGNORECASE | re.DOTALL,
)

METHOD_RE = re.compile(
    r"\b(?:fine[-\s]?tun(?:e|ed|ing)|train(?:ed|ing)?|benchmark(?:ed|ing)?|"
    r"evaluat(?:e|ed|ing)\s+(?:the\s+)?(?:model|accuracy|performance)|"
    r"as\s+(?:a\s+|an\s+)?(?:model|classifier|baseline|system\s+component)|"
    r"accuracy\s+(?:of|on)|model\s+performance|inference\s+pipeline|"
    r"dataset|benchmark|classifier|classification\s+model)\b",
    re.IGNORECASE,
)

TOPIC_RE = re.compile(
    r"\b(?:risks?|benefits?|impact|effects?|perceptions?|attitudes?|adoption|"
    r"research\s+topic)\b",
    re.IGNORECASE,
)

DOCUMENTATION_RE = re.compile(
    r"(?:\b(?:appendix|appendices|annex|annexes|footnote|footnotes|"
    r"supplementary\s+(?:material|materials|file|files)|prompt\s+history|"
    r"prompt\s+log|conversation\s+log|chat\s+log|chat\s+transcript|screenshot|"
    r"model\s+version|tool\s+version)\b|"
    r"\b(?:accessed|retrieved|consulted)\s+(?:on\s+)?"
    r"(?:\d{1,2}[./-]\d{1,2}[./-]20\d{2}|"
    r"\d{1,2}\s+[A-Za-z]{3,9}\s+20\d{2}|"
    r"[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})\b|"
    r"https?://(?:chatgpt\.com|chat\.openai\.com|copilot\.microsoft\.com|"
    r"gemini\.google\.com|claude\.ai)\S*)",
    re.IGNORECASE | re.DOTALL,
)


# =============================================================================
# 3. JSON READING AND TEXT PREPARATION
# =============================================================================


def normalize_text(text: object) -> str:
    """Remove common PDF-extraction noise while preserving line breaks.

    Ordinary line-wrap hyphens (e.g. "differen-\\ntial") are deleted so the
    word rejoins cleanly. A short AI-related prefix immediately before a
    line-wrap hyphen (e.g. "AI-\\ngenerated", "LLM-\\nassisted") is different:
    the hyphen is a real compound-word hyphen, not merely a line-wrap
    artifact, so deleting it would glue "AI" onto the next word and destroy
    the word boundary that the retrieval/classification regexes rely on
    (`\\bai\\b` no longer matches "AIgenerated"). A fixed-width alternation of
    known short prefixes is used here (not a variable-length lookbehind
    built from AI_TERM, which Python's re module rejects) and this rule must
    run before the generic dehyphenation rule below.
    """

    value = str(text or "").replace("­", "")
    value = re.sub(
        r"\b(AI|LLM|LLMs|GenAI)-\s*\n\s*(generated|assisted|powered|based|driven|written|"
        r"produced|created|enabled)\b",
        r"\1 \2",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", value)
    value = re.sub(r"[\t\r\f\v]+", " ", value)
    value = re.sub(r" {2,}", " ", value)
    return value.strip()


def compact_text(text: object) -> str:
    """Put a text fragment on one clean line."""

    return re.sub(r"\s+", " ", normalize_text(text)).strip()


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig") as file:
        record = json.load(file)
    if not isinstance(record, dict):
        raise ValueError("The top-level JSON value is not an object.")
    return record


def first_value(record: dict, keys: tuple[str, ...], default: str = "") -> str:
    """Return the first non-empty value among several possible field names."""

    for key in keys:
        value = record.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return default


def top_level_text(record: dict) -> str:
    return first_value(record, ("cleaned_text", "text", "extracted_text", "content"))


def split_long_text(text: str, maximum_characters: int = 1400) -> list[str]:
    """Split abnormally long JSON lines into manageable logical units."""

    text = compact_text(text)
    if not text:
        return []
    if len(text) <= maximum_characters:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if current and len(current) + len(sentence) + 1 > maximum_characters:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)

    # Some extracted text has no punctuation. Split that text by words.
    if len(chunks) == 1 and len(chunks[0]) > maximum_characters:
        chunks = []
        words: list[str] = []
        length = 0
        for word in text.split():
            if words and length + len(word) + 1 > maximum_characters:
                chunks.append(" ".join(words))
                words = [word]
                length = len(word)
            else:
                words.append(word)
                length += len(word) + (1 if length else 0)
        if words:
            chunks.append(" ".join(words))

    return chunks


def units_from_text(text: str) -> list[dict]:
    units: list[dict] = []
    for line in text.splitlines():
        for chunk in split_long_text(line):
            units.append({"text": chunk, "page": None})
    if not units and text.strip():
        for chunk in split_long_text(text):
            units.append({"text": chunk, "page": None})
    return units


def units_from_record(record: dict) -> list[dict]:
    """Read page-aware blocks, but prefer top-level text if it is more complete."""

    block_units: list[dict] = []
    blocks = record.get("blocks")

    if isinstance(blocks, list):
        for block in blocks:
            if isinstance(block, str):
                block_text = block
                page = None
            elif isinstance(block, dict):
                block_text = first_value(block, ("text", "cleaned_text", "content"))
                page = block.get("page", block.get("page_number"))
            else:
                continue

            for chunk in split_long_text(block_text):
                block_units.append({"text": chunk, "page": page})

    complete_text = top_level_text(record)
    text_units = units_from_text(complete_text)

    if not block_units:
        return text_units
    if not text_units:
        return block_units

    block_length = len(compact_text(" ".join(unit["text"] for unit in block_units)))
    text_length = len(compact_text(complete_text))
    return text_units if text_length > block_length * 1.10 else block_units


# =============================================================================
# 4. BROAD RETRIEVAL AND CONTEXT EXTRACTION
# =============================================================================


def _retrieval_window_text(units: list[dict], first: int, last: int | None = None) -> str:
    """Local window (radius 1) around a candidate hit, used only to decide
    whether the hit is declaration-relevant enough to retrieve."""

    last = first if last is None else last
    start = max(0, first - 1)
    end = min(len(units), last + 2)
    return compact_text(" ".join(str(unit["text"]) for unit in units[start:end]))


def _is_declaration_relevant_hit(window_text: str) -> bool:
    """Admission test applied to every ANY_AI_RE hit at retrieval time.

    A declaration heading is always retrieved. An ambiguous named term
    (Claude, Gemini, Bard, Cursor, Llama, Grok, Perplexity, Elicit,
    SciSpace) additionally needs a disambiguating AI-context cue or a
    second, independent ambiguous term nearby -- without it, it is more
    likely a personal name, an oscilloscope cursor, or an unrelated word.
    Every hit (named tool or bare "AI"/"artificial intelligence") also
    needs a positive declaration-relevant connection in the local window:
    explicit authorial use/non-use, thesis preparation, an assistance
    purpose, or declaration/disclosure wording. A named GenAI tool or bare
    "AI" mentioned with none of that context (research method, topic
    discussion, bibliography, third party, policy guidance, future work) is
    not retrieved.
    """

    if DECLARATION_HEADING_RE.search(window_text):
        return True
    if not (AI_RE.search(window_text) or GENERIC_AI_RE.search(window_text)):
        return False
    if ambiguous_hit_unconfirmed(window_text):
        return False
    return has_declaration_relevant_context(window_text)


def candidate_indexes(units: list[dict]) -> list[int]:
    """Return one index per declaration-relevant signal; also check broken
    adjacent lines. Unlike a plain regex sweep, each hit must additionally
    pass ``_is_declaration_relevant_hit`` on its local window before it
    becomes a candidate center (see section 4b)."""

    found: set[int] = set()

    for index, unit in enumerate(units):
        text = compact_text(unit["text"])
        if not (ANY_AI_RE.search(text) or DECLARATION_HEADING_RE.search(text)):
            continue
        if _is_declaration_relevant_hit(_retrieval_window_text(units, index)):
            found.add(index)

    for index in range(len(units) - 1):
        if index in found or index + 1 in found:
            continue
        joined = compact_text(f"{units[index]['text']} {units[index + 1]['text']}")
        if not (ANY_AI_RE.search(joined) or DECLARATION_HEADING_RE.search(joined)):
            continue
        if _is_declaration_relevant_hit(_retrieval_window_text(units, index, index + 1)):
            found.add(index)

    return sorted(found)


def context_window(
    units: list[dict], center: int, radius: int
) -> tuple[int, int, str, list[object]]:
    start = max(0, center - radius)
    end = min(len(units), center + radius + 1)
    selected = units[start:end]
    text = "\n".join(str(unit["text"]) for unit in selected)
    pages = sorted(
        {unit.get("page") for unit in selected if unit.get("page") not in (None, "")},
        key=str,
    )
    return start, end - 1, text, pages


def classification_segments(text: str) -> list[str]:
    """Create sentence and contrast-clause units without cross-sentence joins."""

    normalized = normalize_text(text)
    sentences = [
        compact_text(part)
        for part in re.split(r"(?<=[.!?;])\s+|\n+", normalized)
        if compact_text(part)
    ]

    segments: list[str] = []

    def add(value: str) -> None:
        value = compact_text(value)
        if value and value.casefold() not in {item.casefold() for item in segments}:
            segments.append(value)

    for sentence in sentences:
        add(sentence)
        clauses = re.split(
            r"\s+(?:but|however|whereas|while|although|though|yet|nevertheless)\s+",
            sentence,
            flags=re.IGNORECASE,
        )
        for clause in clauses:
            add(clause)

    if not segments and compact_text(normalized):
        add(normalized[:1400])

    return segments


# =============================================================================
# 5. PROVISIONAL DECLARATION CLASSIFICATION
# =============================================================================



STRONG_CITATION_RE = re.compile(
    r"doi\s*:?\s*10\.\d{4,9}/\S+|"
    r"arxiv[:\s]\s*\d{4}\.\d{4,5}|"
    r"\[\d{1,3}\]\s+[A-Z][A-Za-z'’.\-]+(?:,|\s+and\b|\s+et\s+al)|"
    r"[A-Z][A-Za-z'’-]+,\s*[A-Z]\.(?:\s*[A-Z]\.)*\s*\(\d{4}[a-z]?\)|"
    r"\bvol(?:ume)?\.?\s*\d+.{0,20}(?:no\.|issue)\s*\d+|"
    r"\bpp\.\s*\d+\s*[-–]\s*\d+",
    re.IGNORECASE,
)


def likely_bibliography(text: str) -> bool:
    lowered = text.casefold()
    markers = (
        "bibliography",
        "references",
        "doi:",
        "isbn",
        "issn",
        "springer",
        "ieee",
        "acm",
        "arxiv",
        "journal",
        "proceedings",
        "retrieved from",
        "available at",
    )
    marker_count = sum(marker in lowered for marker in markers)
    citation_count = len(re.findall(r"\[\d{1,3}(?:\s*[,\-–]\s*\d{1,3})*\]", text))
    author_year_count = len(
        re.findall(r"\([A-Z][A-Za-z'’-]+(?:\s+et\s+al\.)?,?\s+20\d{2}[a-z]?\)", text)
    )
    url_count = len(re.findall(r"https?://|www\.", text, re.IGNORECASE))
    if marker_count >= 3 or citation_count >= 3 or author_year_count >= 3 or url_count >= 3:
        return True
    return bool(STRONG_CITATION_RE.search(text))


RESEARCH_OBJECT_RE = re.compile(
    r"\b(?:"
    r"evaluat(?:e|ed|ing)|benchmark(?:ed|ing)?|fine[-\s]?tun(?:e|ed|ing)|"
    r"train(?:ed|ing)?|compar(?:e|ed|ing)|classif(?:y|ied|ier|ication)|"
    r"embedding(?:s)?|inference|model\s+performance|accuracy|baseline|"
    r"system\s+component|architecture|dataset\s+generation|synthetic\s+dataset|"
    r"computational\s+constraints?|parameter\s+versions?|protein\s+embeddings?|"
    r"introduc(?:e|ed|ing)\s+as\s+a\s+tool|time[-\s]?test(?:ed|ing)?|"
    r"select(?:ed|ing)?\s+as\s+the|integrat(?:e|es|ed|ing)\s+an?\b"
    r")\b",
    re.IGNORECASE,
)

THESIS_ASSISTANCE_PURPOSE_RE = re.compile(
    r"\b(?:"
    r"writ(?:e|ing|ten)|draft(?:ed|ing)?|proofread(?:ing)?|grammar|spelling|"
    r"language\s+(?:editing|correction|improvement)|readability|translation|"
    r"paraphras(?:e|ed|ing)|rewrit(?:e|ing|ten)|brainstorm(?:ing)?|"
    r"literature\s+(?:search|review)|search(?:ing|ed)?\s+for\s+(?:papers|sources)|"
    r"coding\s+assistance|code\s+generation|debug(?:ging|ged)?|"
    r"data\s+analysis|thematic\s+analysis|transcri(?:be|bed|ption)|"
    r"figure\s+generation|image\s+generation|formatting|structur(?:e|ing)|"
    r"synthetic\s+(?:data|text|sentences?)|data\s+generation"
    r")\b",
    re.IGNORECASE,
)


# =============================================================================
# 4b. RETRIEVAL-TIME DECLARATION-RELEVANCE GATE
# =============================================================================
#
GENERIC_AI_RE = re.compile(rf"\b{GENERIC_AI}\b", re.IGNORECASE)


NEGATION_USE_CUE_RE = re.compile(
    r"\b(?:no|not|never|neither|without|refrain(?:ed|ing)?\s+from|avoid(?:ed|ing)?)\b"
    r".{0,60}\b(?:use[sd]?|using|utiliz(?:e|ed|ing)|utilis(?:e|ed|ing)|employ(?:ed|ing)?|"
    r"contribut(?:e|ed|ing)|assist(?:ed|ing)?)\b",
    re.IGNORECASE | re.DOTALL,
)

THESIS_PREPARATION_RE = re.compile(
    r"\b(?:prepar(?:e|ed|ing|ation)|writ(?:e|ing|ten)|draft(?:ed|ing)?|complet(?:e|ed|ing))\b"
    r".{0,80}\b(?:this|the)\s+(?:thesis|report|paper|manuscript|study|document|work)\b|"
    r"\b(?:this|the)\s+(?:thesis|report|paper|manuscript|study|document|work)\b"
    r".{0,80}\b(?:prepar(?:e|ed|ing|ation)|writ(?:e|ing|ten)|draft(?:ed|ing)?|complet(?:e|ed|ing))\b",
    re.IGNORECASE | re.DOTALL,
)

_SELF_THEN_USE_RE = re.compile(
    rf"\b{SELF_OR_DOCUMENT}\b.{{0,80}}\b{USE_VERB}\b", re.IGNORECASE | re.DOTALL
)
_USE_THEN_SELF_RE = re.compile(
    rf"\b{USE_VERB}\b.{{0,80}}\b{SELF_OR_DOCUMENT}\b", re.IGNORECASE | re.DOTALL
)


def has_declaration_relevant_context(window_text: str) -> bool:
    """Decide whether a small local window around a retrieval hit is worth
    turning into a candidate: explicit authorial use, explicit authorial
    non-use, thesis/report preparation, an assistance purpose, declaration
    or disclosure wording, or a declaration-related heading. A bare named
    tool or bare "AI"/"artificial intelligence" mention alone is not enough.
    """

    if DECLARATION_HEADING_RE.search(window_text):
        return True
    if AI_ASSISTED_METHOD_RE.search(window_text):
        return True
    if DISCLOSURE_CUE_RE.search(window_text):
        return True
    
    if THESIS_ASSISTANCE_PURPOSE_RE.search(window_text):
        return True
    if THESIS_PREPARATION_RE.search(window_text):
        return True
    if NEGATION_USE_CUE_RE.search(window_text):
        return True
    if _SELF_THEN_USE_RE.search(window_text) or _USE_THEN_SELF_RE.search(window_text):
        return True
    return False


def ambiguous_hit_unconfirmed(window_text: str) -> bool:
    """True when every AI_TERM_PATTERNS hit in the window is an ambiguous,
    homonym-prone name (Claude, Gemini, Bard, Cursor, Llama, Grok,
    Perplexity, Elicit, SciSpace) with no disambiguating AI-context cue and
    no second, independent ambiguous term nearby -- i.e. the hit is more
    likely a personal name, an oscilloscope cursor, a telescope, or an
    ordinary English word than a reference to the AI tool.
    """

    matches = {normalize_ambiguous_match(match.group(0)) for match in AI_RE.finditer(window_text)}
    if not matches:
        return False
    if any(value not in AMBIGUOUS_TERMS for value in matches):
        return False
    if AI_CONTEXT_CUE_RE.search(window_text):
        return False
    return len(matches) < 2


# =============================================================================
# 5b. PARTICIPANT/QUOTATION ATTRIBUTION GUARD
# =============================================================================

PARTICIPANT_ATTRIBUTION_RE = re.compile(
    
    r"\b(?:"
    r"participants?|respondents?|interviewees?|"
    r"survey\s+respondents?|focus[-\s]group\s+members?|"
    r"user[-\s]test\s+participants?|quoted\s+source|third[-\s]part(?:y|ies)|"
    r"participant\s+p?\d+|respondent\s+\d+|interviewee\s+\d+|user\s+\d+|"
    r"P\d+\s*:|R\d+\s*:|ID\d{1,3}\.|"
    r"survey\s+response(?:s)?|open[-\s]ended\s+response(?:s)?|"
    r"thematic\s+axis\s+quotes?|interview\s+quotes?|participant\s+quotes?|"
    r"system\s+usability\s+scale|SUS\s+item(?:s)?|"
    r"questionnaire\s+response(?:s)?|focus[-\s]group\s+transcript(?:s)?"
    r")",
    re.IGNORECASE,
)

AUTHOR_ATTRIBUTION_OVERRIDE_RE = re.compile(
    r"\b(?:"
    r"the\s+author(?:s)?|the\s+researcher(?:s)?|"
    r"we\s+used|we\s+employed|I\s+used|"
    r"our\s+analysis|our\s+methodology|"
    r"in\s+this\s+thesis|in\s+this\s+study|in\s+this\s+project"
    r")\b",
    re.IGNORECASE,
)


def participant_context_suppressed(local_text: str, wider_context: str = "") -> bool:
    """Suppress authorial-use/non-use classification only when the matched
    statement is structurally attributed to a participant, respondent,
    interviewee, survey/questionnaire response, or other third party --
    never merely because quotation marks are present (an author may quote
    their own prompt or statement). Participant markers may sit in the
    wider review window (e.g. a "Thematic Axis Quotes" heading a couple of
    lines away), but an author-attribution override is honoured only when
    it appears in the exact local statement -- an unrelated "we used X"
    elsewhere in the wide window must not un-suppress a different,
    genuinely participant-quoted sentence sharing that window.
    """

    if not PARTICIPANT_ATTRIBUTION_RE.search(f"{local_text} {wider_context}"):
        return False
    if AUTHOR_ATTRIBUTION_OVERRIDE_RE.search(local_text):
        return False
    return True


AI_ASSISTED_METHOD_RE = re.compile(
    r"\b(?:this|the\s+following|our|my)\b(?:\s+\w+){0,4}?\s+"
    r"(?:AI[-\s]assisted|GenAI[-\s]assisted|AI[-\s]supported|GenAI[-\s]supported|"
    r"AI[-\s]enabled|GenAI[-\s]enabled)\b(?:\s+\w+){0,4}?\s+"
    r"(?:analysis|method|methodology|procedure|approach|process|coding|review|workflow)\b",
    re.IGNORECASE,
)


def has_direct_author_use(text: str, wider_context: str = "") -> bool:
    """Detect an author using a tool, including a later pronoun reference."""

    if participant_context_suppressed(text, wider_context):
        return False

    # A clear first-person use statement: "We used ChatGPT ..."
    direct_pattern = re.compile(
        rf"\b{SELF_OR_DOCUMENT}\b(?P<middle>.{{0,60}}?)\b{USE_VERB}\b"
        rf"(?P<after>.{{0,80}}?)\b(?P<tool>{ANY_AI})\b",
        re.IGNORECASE,
    )
    for match in direct_pattern.finditer(text):
        between = f"{match.group('middle')} {match.group('after')}"
        if re.search(
            r"\b(?:not|never|without)\b|\b(?:didn|doesn|don|haven|hasn|hadn)['’]t\b",
            between,
            re.IGNORECASE,
        ):
            continue
        if re.search(
            r"\b(?:refrain(?:ed|s|ing)?\s+from|avoid(?:ed|s|ing)?|"
            r"decid(?:e|ed)\s+not\s+to|chos(?:e|en)\s+not\s+to)\b",
            between,
            re.IGNORECASE,
        ):
            continue
        named_tool = match.group("tool")
       
        if normalize_ambiguous_match(named_tool) in AMBIGUOUS_TERMS and not has_strong_ai_context(text):
            
            following = text[match.end() : match.end() + 100]
            if not re.search(r"^\s+(?:for|to|in\s+order\s+to)\b", following, re.IGNORECASE):
                continue
       
        if ASSISTANT_TOOL_RE.search(named_tool) or THESIS_ASSISTANCE_PURPOSE_RE.search(text) or DISCLOSURE_CUE_RE.search(text):
            return True

    
    def _not_vetoed_as_research_object() -> bool:
        return not (
            RESEARCH_OBJECT_RE.search(text)
            and not (THESIS_ASSISTANCE_PURPOSE_RE.search(text) or DISCLOSURE_CUE_RE.search(text))
        )

    
    coreference_pattern = re.compile(
        rf"\b{ANY_AI}\b.{{0,300}}\b{SELF}\b.{{0,80}}\b{USE_VERB}\b"
        rf".{{0,60}}\b{PRONOUN_REFERENCE}\b",
        re.IGNORECASE | re.DOTALL,
    )
    if (
        coreference_pattern.search(text)
        and has_strong_ai_context(text)
        and _not_vetoed_as_research_object()
    ):
        return True

    
    mixed_reference_pattern = re.compile(
        rf"\b{ANY_AI}\b.{{0,250}}\b{SELF}\b.{{0,80}}\bused\b.{{0,35}}"
        rf"\b{PRONOUN_REFERENCE}\b.{{0,100}}",
        re.IGNORECASE | re.DOTALL,
    )
    return bool(
        mixed_reference_pattern.search(text)
        and PURPOSE_RE.search(text)
        and has_strong_ai_context(text)
        and _not_vetoed_as_research_object()
    )


def has_no_use(text: str, wider_context: str = "") -> bool:
    """Detect explicit author/document statements that GenAI was not used."""

    if participant_context_suppressed(text, wider_context):
        return False
    if GUIDANCE_RE.search(text) or EXAMPLE_RE.search(text):
        return False
    if (THIRD_PARTY_RE.search(text) or CITATION_USE_RE.search(text)) and not re.search(
        rf"\b{SELF}\b", text, re.IGNORECASE
    ):
        return False

    tight_patterns = [
        # The thesis did not use generative AI / I have never used AI tools.
        rf"\b{SELF_OR_DOCUMENT}\b.{{0,70}}\b(?:did|do|does|have|has|had|was|were)\b"
        rf".{{0,25}}\b(?:not|never)\b.{{0,35}}\b(?:use|utilize|utilise|employ|"
        rf"apply|rely|receive|consult)\w*\b.{{0,110}}\b{ANY_AI}\b",
        # I didn't use ChatGPT.
        rf"\b{SELF_OR_DOCUMENT}\b.{{0,70}}\b(?:didn['’]t|don['’]t|doesn['’]t|"
        rf"haven['’]t|hasn['’]t|hadn['’]t|wasn['’]t|weren['’]t)\b.{{0,35}}"
        rf"\b(?:use|utilize|utilise|employ|apply|rely|receive|consult)\w*\b"
        rf".{{0,110}}\b{ANY_AI}\b",
        # We refrained from using / avoided using ChatGPT.
        rf"\b{SELF_OR_DOCUMENT}\b.{{0,70}}\b(?:refrain(?:ed|s|ing)?\s+from|"
        rf"avoid(?:ed|s|ing)?)\b.{{0,55}}\b(?:the\s+use\s+of|using?|utilizing?|"
        rf"utilising?|employing)?\b.{{0,40}}\b{ANY_AI}\b",
        # The report was completed without AI assistance.
        rf"\b(?:{SELF_OR_DOCUMENT}|{DOCUMENT_PART})\b.{{0,120}}\bwithout\b"
        rf".{{0,70}}\b(?:assistance|help|support|using|use)?\b.{{0,50}}\b{ANY_AI}\b",
        # Neither ChatGPT nor other GenAI tools contributed to this work.
        rf"\b(?:no|neither)\b.{{0,80}}\b{AI_TERM}\b.{{0,80}}"
        rf"\b(?:contribut(?:e|ed)|assist(?:ed)?|help(?:ed)?|support(?:ed)?)\b"
        rf".{{0,60}}\b(?:this|the)\s+(?:thesis|report|paper|work|study)\b",
        # No AI tools were used in writing/preparing the thesis.
        rf"\bno\s+(?:{AI_TERM}|(?:ai|artificial\s+intelligence)\s+tools?)\b"
        rf".{{0,45}}\b(?:was|were|have\s+been|had\s+been)?\s*"
        rf"(?:used|utilized|utilised|employed)\b.{{0,80}}"
        rf"\b(?:writing|preparing|preparation|drafting|editing|completing)\b"
        rf".{{0,50}}\b(?:this|the)\s+(?:thesis|report|paper|work|study)\b",
        # No AI was used while preparing this thesis.
        rf"\bno\s+(?:ai|artificial\s+intelligence)\b.{{0,30}}"
        rf"\b(?:was|were|has\s+been|have\s+been)?\s*"
        rf"(?:used|utilized|utilised|employed)\b.{{0,60}}"
        rf"\b(?:writing|preparing|preparation|drafting|editing|completing)\b"
        rf".{{0,40}}\b(?:this|the)\s+(?:thesis|report|paper|work|study)\b",
    ]
    if any(re.search(pattern, text, re.IGNORECASE | re.DOTALL) for pattern in tight_patterns):
        return True

    
    passive_no_use = re.search(
        rf"\b{ANY_AI}\b.{{0,45}}\b(?:was|were|is|are|has\s+been|have\s+been)"
        rf"\s+not\s+.{{0,20}}\b(?:used|utilized|utilised|employed|consulted)\b",
        text,
        re.IGNORECASE,
    )
    if passive_no_use and DISCLOSURE_CUE_RE.search(text) and not RESEARCH_OBJECT_RE.search(text):
        return True
    return False


def has_positive_use(
    text: str,
    declaration_heading_nearby: bool,
    wider_context: str = "",
    full_bibliography_context: bool = False,
) -> bool:
    """Detect clear author/document GenAI use and reject common false positives."""

    if participant_context_suppressed(text, wider_context):
        return False
    if GUIDANCE_RE.search(text) or EXAMPLE_RE.search(text):
        return False
    if THIRD_PARTY_RE.search(text) or CITATION_USE_RE.search(text):
        return False
    direct_use = has_direct_author_use(text, wider_context)

    
    if direct_use:
        return True

    if has_no_use(text, wider_context):
        return False

    if HYPOTHETICAL_RE.search(text):
        return False

    if has_no_use(text, wider_context):
        return False
    if HYPOTHETICAL_RE.search(text):
        return False
    if (METHOD_RE.search(text) or RESEARCH_OBJECT_RE.search(text)) and not declaration_heading_nearby:
        return False
    
    if (full_bibliography_context or likely_bibliography(text)) and not declaration_heading_nearby:
        return False

    tight_positive_patterns = [
        # We acknowledge/disclose the use of Gemini.
        rf"\b(?:acknowledg(?:e|es|ed|ing)|disclos(?:e|es|ed))\b.{{0,70}}"
        rf"\b(?:the\s+)?use\s+of\b.{{0,60}}\b{ANY_AI}\b",
        # We thank ChatGPT for its assistance.
        rf"\b{SELF}\b.{{0,50}}\b(?:would\s+like\s+to\s+)?thank\b.{{0,55}}"
        rf"\b{ANY_AI}\b.{{0,100}}\b(?:assistance|help|support|debugging|writing|"
        rf"editing|translation)\b",
        # Prompts were submitted to ChatGPT.
        rf"\b(?:prompts?|queries|questions|instructions)\b.{{0,60}}"
        rf"\b(?:were|was|have\s+been|had\s+been)\b.{{0,35}}"
        rf"\b(?:submitted|entered|given|sent|provided)\b.{{0,45}}\b(?:to|into)\b"
        rf".{{0,40}}\b{ANY_AI}\b",
        # Our use of ChatGPT was limited to language editing.
        rf"\b(?:my|our|the\s+authors?'?)\s+use\s+of\s+{ANY_AI}\b.{{0,90}}"
        rf"\b(?:limited\s+to|restricted\s+to|confined\s+to|solely|only|included)\b",
    ]

    if any(
        re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        for pattern in tight_positive_patterns
    ):
        return True

    
    loose_positive_patterns = [
        # The manuscript was proofread using Grammarly.
        rf"\b{DOCUMENT_PART}\b.{{0,75}}\b(?:was|were|has\s+been|have\s+been)\b"
        rf".{{0,30}}\b{ASSIST_VERB}\b.{{0,90}}\b(?:using|with|by|through|via)\b"
        rf".{{0,55}}\b{ANY_AI}\b",
        # ChatGPT was used for proofreading / helped us with coding.
        rf"\b{ANY_AI}\b.{{0,60}}\b(?:was|were|has\s+been|have\s+been|helped|"
        rf"assisted|supported|generated|debugged|improved|revised|provided)\b"
        rf".{{0,120}}\b(?:{ASSIST_VERB}|assistance|help|support|feedback|"
        rf"suggestions?|{DOCUMENT_PART})\b",
    ]
    if any(
        re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        for pattern in loose_positive_patterns
    ):
        return has_strong_ai_context(text)
    return False


def classify_text(
    text: str, bibliography_context: bool = False, wider_context: str = ""
) -> tuple[str, str, str]:
    """Return label, self-declaration flag, and a short auditable reason."""

    clean_text = compact_text(text)
    heading_found = bool(DECLARATION_HEADING_RE.search(clean_text))
    ai_method_found = bool(AI_ASSISTED_METHOD_RE.search(clean_text))
    full_bibliography_context = bibliography_context or likely_bibliography(clean_text)
    segments = classification_segments(text)
    has_retrieval_signal = bool(ANY_AI_RE.search(clean_text) or heading_found or ai_method_found)
    if not has_retrieval_signal:
        return "NO_SIGNAL", "NO", "No GenAI declaration signal found."

    
    participant_lookback = f"{clean_text} {wider_context}".strip()

    
    if any(
        has_positive_use(segment, heading_found, participant_lookback, full_bibliography_context)
        for segment in segments
    ):
        return "DECLARED_AI_USE", "YES", "Explicit author/document GenAI-use evidence found."

    if any(has_no_use(segment, participant_lookback) for segment in segments):
        return (
            "DECLARED_NO_AI_USE",
            "YES",
            "Explicit author/document statement that GenAI was not used.",
        )

    if heading_found or ai_method_found:
        
        if (
            ai_method_found
            and not heading_found
            and wider_context
            and has_direct_author_use(wider_context, wider_context)
        ):
            return (
                "DECLARED_AI_USE",
                "YES",
                "Self-referential AI-assisted method statement confirmed by explicit authorial use nearby.",
            )
        return (
            "POSSIBLE_AI_DECLARATION",
            "POSSIBLE",
            "Declaration-like heading or self-referential AI-assisted method found, but nearby use wording is unclear.",
        )

    if GUIDANCE_RE.search(clean_text) or EXAMPLE_RE.search(clean_text):
        return "MENTION_ONLY", "NO", "Guidance/example wording, not author use."

    if HYPOTHETICAL_RE.search(clean_text):
        return "MENTION_ONLY", "NO", "Future, planned, or hypothetical AI use."

    if PARTICIPANT_ATTRIBUTION_RE.search(clean_text) and not AUTHOR_ATTRIBUTION_OVERRIDE_RE.search(
        clean_text
    ):
        return (
            "NOT_DECLARATION",
            "NO",
            "AI use is attributed to a participant, respondent, or other quoted source.",
        )

    if THIRD_PARTY_RE.search(clean_text) or CITATION_USE_RE.search(clean_text):
        return "NOT_DECLARATION", "NO", "AI use is attributed to another source or person."

    if bibliography_context or likely_bibliography(clean_text):
        return "NOT_DECLARATION", "NO", "AI term appears in likely reference context."

    if METHOD_RE.search(clean_text) or RESEARCH_OBJECT_RE.search(clean_text):
        return "NOT_DECLARATION", "NO", "GenAI appears as a research model or method."

    if TOPIC_RE.search(clean_text):
        return "NOT_DECLARATION", "NO", "GenAI appears as the research topic."

    if AI_RE.search(clean_text) and not has_strong_ai_context(clean_text):
        return "NOT_DECLARATION", "NO", "Ambiguous term found without confirmed GenAI-tool context."

    if ANY_AI_RE.search(clean_text):
        return "MENTION_ONLY", "NO", "AI term found without clear author-use evidence."

    return "NO_SIGNAL", "NO", "No GenAI declaration signal found."


def aggregate_self_declaration(passages: list[dict]) -> str:
    """Collapse passage-level flags into one order-independent document flag.

    A confirmed use or non-use declaration is a self-declaration, so both have
    the value YES. POSSIBLE is used only when no confirmed declaration exists.
    """

    values = {
        str(passage.get("self_declaration", "")).strip().upper()
        for passage in passages
        if str(passage.get("self_declaration", "")).strip()
    }
    if "YES" in values:
        return "YES"
    if "POSSIBLE" in values:
        return "POSSIBLE"
    return "NO"


def extract_tools(text: str) -> str:
    tools = {compact_text(match.group(0)).casefold() for match in AI_RE.finditer(text)}
    if re.search(r"\b(?:ai|artificial\s+intelligence)\b", text, re.IGNORECASE):
        tools.add("ai")
    return ", ".join(sorted(tools))


# =============================================================================
# 6. VISIBLE DTU DECLARATION-EVIDENCE SCREENING
# =============================================================================

GENERIC_TOOL_NAMES = {
    "ai",
    "ai assistant",
    "ai assistants",
    "ai chatbot",
    "ai chatbots",
    "ai tool",
    "ai tools",
    "artificial intelligence",
    "generative ai",
    "generative artificial intelligence",
    "gen ai",
    "genai",
    "large language model",
    "large language models",
    "llm",
    "llms",
}


def normalize_tool_name(value: str) -> str:
    value = compact_text(value).casefold()
    value = re.sub(r"[-‐‑‒–—]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def named_tool_found(text: str) -> bool:
    found = {normalize_tool_name(match.group(0)) for match in AI_RE.finditer(text)}
    return any(tool not in GENERIC_TOOL_NAMES for tool in found)


def purpose_found(text: str) -> bool:
    if PURPOSE_RE.search(text):
        return True
    return bool(
        re.search(
            rf"\b(?:for|to|in\s+order\s+to)\b.{{0,90}}\b(?:{ASSIST_VERB}|{DOCUMENT_PART})\b",
            text,
            re.IGNORECASE | re.DOTALL,
        )
    )


def documentation_found(text: str) -> bool:
    if DOCUMENTATION_RE.search(text):
        return True

    
    citation_pattern = re.compile(
        rf"(?:\b{AI_TERM}\b.{{0,50}}(?:\(\s*(?:20\d{{2}}|n\.d\.)|\[\s*\d{{1,3}}\s*\])|"
        rf"\([^)]{{0,50}}\b{AI_TERM}\b[^)]{{0,50}},?\s*20\d{{2}}[^)]*\))",
        re.IGNORECASE | re.DOTALL,
    )
    return bool(citation_pattern.search(text))


def assess_policy(text: str, label: str) -> dict[str, str]:
    """Screen textual evidence; do not treat it as final policy compliance."""

    tool = "YES" if named_tool_found(text) else "NO"
    purpose = "YES" if purpose_found(text) else "NO"
    documentation = "YES" if documentation_found(text) else "NO"

    if label == "DECLARED_NO_AI_USE":
        assessment = "NOT_APPLICABLE_NO_USE_DECLARATION"
        notes = "The passage declares no GenAI use; manually confirm its meaning."
    elif label == "POSSIBLE_AI_DECLARATION":
        assessment = "MANUAL_REVIEW_REQUIRED"
        notes = "Declaration-like wording was found, but author use is unclear."
    elif label != "DECLARED_AI_USE":
        assessment = "NOT_ASSESSED"
        notes = "No explicit positive GenAI-use declaration was classified."
    else:
        missing: list[str] = []
        if tool == "NO":
            missing.append("named tool/model")
        if purpose == "NO":
            missing.append("purpose/how used")
        if documentation == "NO":
            missing.append("documentation/citation evidence")

        if not missing:
            assessment = "PROPER_DECLARATION"
            notes = "Tool, purpose, and documentation evidence were retrieved; manually confirm them."
        elif tool == "YES" and purpose == "YES":
            assessment = "INCOMPLETE_DECLARATION"
            notes = "Missing: " + ", ".join(missing) + "."
        else:
            assessment = "VAGUE_DECLARATION"
            notes = "Missing: " + ", ".join(missing) + "."

    return {
        "tool_mentioned": tool,
        "purpose_explained": purpose,
        "documentation_found": documentation,
        "dtu_policy_assessment": assessment,
        "dtu_policy_notes": notes,
    }


# =============================================================================
# 7. METADATA, DOCUMENT PROCESSING, AND CSV CREATION
# =============================================================================


def identifier_keys(value: str) -> set[str]:
    value = str(value or "").strip().replace("\\", "/")
    if not value:
        return set()
    name = Path(value).name
    stem = Path(name).stem
    return {item.casefold() for item in (value, name, stem) if item}


def find_metadata_files(given_files: list[Path] | None) -> list[Path]:
    if given_files:
        for path in given_files:
            if not path.exists():
                raise SystemExit(f"Metadata file does not exist: {path}")
        return [path.resolve() for path in given_files]

    found = list((PROJECT_ROOT / "data" / "processed").glob("metadata*.csv"))
    raw_folder = PROJECT_ROOT / "data" / "raw" / "metadata"
    if raw_folder.exists():
        found.extend(raw_folder.rglob("*.csv"))
    return sorted({path.resolve() for path in found if path.is_file()})


def load_metadata(files: list[Path]) -> dict[str, dict[str, str]]:
    lookup: dict[str, dict[str, str]] = {}

    for path in files:
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                for raw_row in csv.DictReader(file):
                    row = {
                        str(key).strip(): str(value or "").strip()
                        for key, value in raw_row.items()
                        if key is not None
                    }
                    keys: set[str] = set()
                    for field in ("internal_id", "file_stem", "pdf_filename", "file_name", "source_file"):
                        keys.update(identifier_keys(row.get(field, "")))
                    if re.fullmatch(r"(?:D\d{2}_)?20\d{2}_\d{3}", row.get("id", ""), re.IGNORECASE):
                        keys.update(identifier_keys(row["id"]))

                    for key in keys:
                        saved = lookup.setdefault(key, {})
                        for column, value in row.items():
                            if value and not saved.get(column):
                                saved[column] = value
        except (OSError, csv.Error) as error:
            print(f"Warning: could not read metadata file {path}: {error}")

    return lookup


def metadata_for(json_file: Path, record: dict, lookup: dict[str, dict[str, str]]) -> dict[str, str]:
    possible_names = [
        json_file.stem,
        first_value(record, ("internal_id", "file_stem")),
        first_value(record, ("pdf_filename", "file_name", "source_file")),
    ]
    for name in possible_names:
        for key in identifier_keys(name):
            if key in lookup:
                return lookup[key]
    return {}


def infer_year(record: dict, metadata: dict, relative_path: Path) -> str:
    value = first_value(record, ("year", "publication_year"))
    if not value:
        value = first_value(metadata, ("year", "publication_year"))
    if value:
        match = re.search(r"20\d{2}", value)
        return match.group(0) if match else value
    match = re.search(r"20\d{2}", relative_path.as_posix())
    return match.group(0) if match else ""


def infer_department(record: dict, metadata: dict, relative_path: Path, document_id: str) -> str:
    value = first_value(record, ("department", "publisher"))
    if not value:
        value = first_value(metadata, ("department", "publisher"))
    if value:
        return value

    folders = list(relative_path.parts[:-1])
    non_year_folders = [folder for folder in folders if not re.fullmatch(r"20\d{2}", folder)]
    if non_year_folders:
        return " / ".join(non_year_folders)
    if re.fullmatch(r"20(?:23|24|25)_\d{3}", document_id):
        return "DTU Department of Applied Mathematics and Computer Science"
    return ""


def document_identity(record: dict, metadata: dict, json_file: Path, input_dir: Path) -> dict[str, str]:
    relative_path = json_file.relative_to(input_dir)
    document_id = first_value(metadata, ("internal_id", "file_stem"))
    if not document_id:
        document_id = first_value(record, ("internal_id", "file_stem"), json_file.stem)
    document_id = Path(document_id).stem

    return {
        "department": infer_department(record, metadata, relative_path, document_id),
        "year": infer_year(record, metadata, relative_path),
        "document_id": document_id,
        "relative_path": relative_path.as_posix(),
    }


def source_is_usable(status: str, text: str, units: list[dict]) -> bool:
    if not text.strip() and not units:
        return False
    failure_word = re.search(
        r"(?:^|[_\s-])(?:failed|failure|error|empty|unavailable|corrupt|"
        r"not[_\s-]?analysed|not[_\s-]?analyzed)(?:$|[_\s-])",
        status.strip().casefold(),
    )
    return not bool(failure_word)


def empty_document(identity: dict[str, str], source_status: str, status: str, note: str) -> dict:
    return {
        **identity,
        "source_status": source_status,
        "source_text_length": 0,
        "screening_status": status,
        "analysis_note": note,
        "broad_signal_count": 0,
        "candidate_count": 0,
        "retrieval_normalization_mismatches": 0,
        "provisional_labels": "",
        "self_declaration": "",
        "reason": "",
        "tools_or_terms": "",
        "tool_mentioned": "",
        "purpose_explained": "",
        "documentation_found": "",
        "dtu_policy_assessment": "",
        "dtu_policy_notes": "",
        "all_candidate_passages": "",
        "candidate_details": [],
        "duplicate_json_count": 1,
        "manual_label": "",
        "manual_note": "",
        "LLM_label": "",
        "LLM_note": "",
        "manual_dtu_note": "",
        "source_json": identity.get("relative_path", ""),
    }


def screening_status(labels: list[str], broad_count: int) -> str:
    if "DECLARED_AI_USE" in labels:
        return "PROVISIONAL_DECLARED_AI_USE"
    if "DECLARED_NO_AI_USE" in labels:
        return "PROVISIONAL_DECLARED_NO_AI_USE"
    if "POSSIBLE_AI_DECLARATION" in labels:
        return "POSSIBLE_AI_DECLARATION"
    if broad_count:
        return "AI_TERMS_PRESENT_NO_STRONG_DECLARATION"
    return "NO_AI_TERMS_RETRIEVED"


def _same_evidence_text(first_context: str, second_context: str, minimum_length: int = 40) -> bool:
    """True when two local contexts are identical or one is a near-duplicate
    substring of the other -- the same evidence statement retrieved twice
    (e.g. a repeated figure caption or a boilerplate line appearing on
    several pages), not merely nearby, unrelated text."""

    first = compact_text(first_context).casefold()
    second = compact_text(second_context).casefold()
    if not first or not second:
        return False
    if first == second:
        return True
    shorter, longer = (first, second) if len(first) <= len(second) else (second, first)
    return len(shorter) >= minimum_length and shorter in longer


def add_passage(passages: list[dict], new_passage: dict, units: list[dict]) -> None:
    """Merge only windows that truly overlap in unit-index space, or whose
    local context is the same evidence statement retrieved twice.

    Candidate centres are processed in ascending unit order, so a new window
    can only meaningfully overlap the most recently retained window.
    Unlike the previous design, there is no unit-count cap and no
    proximity-based "bridge the gap" merge: two declaration-relevant windows
    that do not actually overlap and do not repeat the same text are kept as
    separate candidates, even if they sit in the same AI-heavy chapter. This
    preserves distinct declaration statements that happen to occur in
    different paragraphs or sections instead of collapsing an entire chapter
    into one candidate.
    """

    if not passages:
        passages.append(new_passage)
        return

    saved = passages[-1]
    
    true_overlap = new_passage["local_start"] <= saved["local_end"]
    same_evidence = _same_evidence_text(saved["local_context"], new_passage["local_context"])

    if true_overlap or same_evidence:
        merged_start = min(saved["start"], new_passage["start"])
        merged_end = max(saved["end"], new_passage["end"])
        saved["start"] = merged_start
        saved["end"] = merged_end
        saved["text"] = "\n".join(
            str(unit["text"]) for unit in units[merged_start : merged_end + 1]
        )
        saved["pages"] = sorted(
            set(saved["pages"]) | set(new_passage["pages"]), key=str
        )
        if LABEL_PRIORITY[new_passage["label"]] > LABEL_PRIORITY[saved["label"]]:
            saved["label"] = new_passage["label"]
            saved["local_start"] = new_passage["local_start"]
            saved["local_end"] = new_passage["local_end"]
            saved["local_context"] = new_passage["local_context"]
        return

    passages.append(new_passage)


def complete_passage(passage: dict) -> None:
    """Classify the signal-centred local context and keep wider text for review.

    The wider passage (``passage["text"]``) is primarily evidence for manual
    and LLM validation, not the main classification signal: the core
    use/non-use/tool patterns still match only within the local context, so
    unrelated author pronouns, AI terms, and use verbs from other paragraphs
    cannot join together and inflate false positives. It is passed through
    as ``wider_context`` for two narrowly scoped purposes only: (1) finding a
    participant/survey/interview attribution marker (e.g. a "Thematic Axis
    Quotes" heading) that may sit just outside the local window, and (2)
    confirming a self-referential "this AI-assisted analysis" method
    statement with an explicit authorial use sentence nearby.
    """

    label, self_declaration, reason = classify_text(
        passage["local_context"],
        bibliography_context=likely_bibliography(passage["local_context"]),
        wider_context=passage["text"],
    )
    passage["label"] = label
    passage["self_declaration"] = self_declaration
    passage["reason"] = reason
    passage["tools_or_terms"] = extract_tools(passage["local_context"])
    passage.update(assess_policy(passage["local_context"], label))


def best_document_policy(passages: list[dict], preferred_label: str) -> dict[str, str]:
    empty = {
        "tool_mentioned": "",
        "purpose_explained": "",
        "documentation_found": "",
        "dtu_policy_assessment": "",
        "dtu_policy_notes": "",
    }
    if not passages:
        return empty

    eligible = [passage for passage in passages if passage["label"] == preferred_label] or passages
    priority = {
        "PROPER_DECLARATION": 5,
        "INCOMPLETE_DECLARATION": 4,
        "VAGUE_DECLARATION": 3,
        "NOT_APPLICABLE_NO_USE_DECLARATION": 2,
        "MANUAL_REVIEW_REQUIRED": 1,
        "NOT_ASSESSED": 0,
    }
    selected = max(eligible, key=lambda item: priority.get(item["dtu_policy_assessment"], -1))
    return {key: str(selected.get(key, "")) for key in empty}


def format_passages(passages: list[dict]) -> str:
    formatted: list[str] = []
    for number, passage in enumerate(passages, start=1):
        page_text = f" | pages {', '.join(map(str, passage['pages']))}" if passage["pages"] else ""
        formatted.append(
            f"[Candidate {number} | {passage['label']} | units "
            f"{passage['start'] + 1}-{passage['end'] + 1}{page_text}]\n"
            f"Self-declaration: {passage['self_declaration']}\n"
            f"Reason: {passage['reason']}\n"
            f"Tools/terms: {passage['tools_or_terms']}\n"
            f"DTU evidence: tool={passage['tool_mentioned']}; "
            f"purpose={passage['purpose_explained']}; "
            f"documentation={passage['documentation_found']}\n"
            f"DTU assessment: {passage['dtu_policy_assessment']}\n"
            f"DTU notes: {passage['dtu_policy_notes']}\n\n"
            f"{passage['text']}"
        )
    return "\n\n".join(formatted)


def build_candidates(
    units: list[dict], context_size: int, document_id: str = ""
) -> tuple[list[dict], int, int]:
    """Retrieve, merge, and classify candidate passages from a unit list.

    Returns ``(passages, retrieval_normalization_mismatches, broad_signal_count)``.
    Kept separate from JSON-file reading so it can be exercised directly by
    document-level tests without needing a file on disk.

    A candidate is retrieved because its local window passed the
    declaration-relevance gate in ``candidate_indexes``. In rare cases (e.g.
    an AI-related word split across a PDF line-wrap in a way the
    normalization rules do not yet cover) the same text can still classify
    as NO_SIGNAL once its local context is normalized and merged. That is a
    retrieval/normalization mismatch, not a genuine absence of signal, and
    must not silently produce a NO_SIGNAL candidate row or crash the run: it
    is dropped from the returned passages, counted, and reported so the
    mismatch stays visible in the run manifest.
    """

    broad_indexes = candidate_indexes(units)
    passages: list[dict] = []

    for center in broad_indexes:
        local_start, local_end, local_text, _ = context_window(units, center, 1)
        full_start, full_end, full_text, pages = context_window(units, center, context_size)
       
        label, _, _ = classify_text(
            local_text, likely_bibliography(local_text), wider_context=full_text
        )

        
        add_passage(
            passages,
            {
                "label": label,
                "start": full_start,
                "end": full_end,
                "text": full_text,
                "local_start": local_start,
                "local_end": local_end,
                "local_context": local_text,
                "pages": pages,
            },
            units,
        )

    passages.sort(key=lambda item: (item["start"], item["end"]))

    mismatch_count = 0
    kept_passages: list[dict] = []
    for passage in passages:
        complete_passage(passage)
        if passage["label"] == "NO_SIGNAL":
            mismatch_count += 1
            print(
                f"WARNING: retrieval_normalization_mismatch in "
                f"{document_id or '(unknown document)'} at local units "
                f"{passage['local_start'] + 1}-{passage['local_end'] + 1}: "
                "a candidate was retrieved but carries no signal after "
                "normalization; skipped from the candidate CSV.",
                flush=True,
            )
            continue
        kept_passages.append(passage)

    return kept_passages, mismatch_count, len(broad_indexes)


def process_json(json_file: Path, input_dir: Path, metadata_lookup: dict, context_size: int) -> dict:
    try:
        record = read_json(json_file)
    except Exception as error:
        identity = document_identity({}, {}, json_file, input_dir)
        return empty_document(
            identity,
            "json_read_failed",
            "NOT_ANALYSED_JSON_READ_FAILED",
            f"{type(error).__name__}: {error}",
        )

    metadata = metadata_for(json_file, record, metadata_lookup)
    identity = document_identity(record, metadata, json_file, input_dir)
    source_status = first_value(record, ("status", "processing_status"))
    source_text = top_level_text(record)
    units = units_from_record(record)
    source_length = len(source_text.strip()) or sum(len(str(unit["text"])) for unit in units)

    if not source_is_usable(source_status, source_text, units):
        result = empty_document(
            identity,
            source_status,
            "NOT_ANALYSED_EMPTY_TEXT" if not units else "NOT_ANALYSED_EXTRACTION_FAILED",
            "No usable text was found." if not units else f"Unusable source status: {source_status or 'missing'}",
        )
        result["source_text_length"] = source_length
        return result

    passages, mismatch_count, broad_count = build_candidates(
        units, context_size, identity.get("document_id", "")
    )

    labels = [passage["label"] for passage in passages]
    preferred_label = max(labels, key=lambda label: LABEL_PRIORITY[label]) if labels else "NO_SIGNAL"
    # NO_SIGNAL is a document-level outcome only when no retrieved candidate
    # has a substantive rule label. It must not be mixed with other labels.
    substantive_labels = {label for label in labels if label != "NO_SIGNAL"}
    document_labels = (
        sorted(substantive_labels, key=lambda item: -LABEL_PRIORITY[item])
        if substantive_labels
        else ["NO_SIGNAL"]
    )
    policy = best_document_policy(passages, preferred_label)
    candidate_text = "\n\n".join(passage["text"] for passage in passages)

    return {
        **identity,
        "source_status": source_status,
        "source_text_length": source_length,
        "screening_status": screening_status(labels, broad_count),
        "analysis_note": "",
        "broad_signal_count": broad_count,
        "candidate_count": len(passages),
        "retrieval_normalization_mismatches": mismatch_count,
        "provisional_labels": ", ".join(document_labels),
        "self_declaration": aggregate_self_declaration(passages),
        "reason": " | ".join(dict.fromkeys(passage["reason"] for passage in passages)),
        "tools_or_terms": extract_tools(candidate_text),
        **policy,
        "all_candidate_passages": format_passages(passages),
        "candidate_details": passages,
        "duplicate_json_count": 1,
        "manual_label": "",
        "manual_note": "",
        "LLM_label": "",
        "LLM_note": "",
        "manual_dtu_note": "",
        "source_json": identity["relative_path"],
    }


def deduplicate_documents(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = str(row.get("document_id") or row.get("relative_path", "")).casefold()
        groups.setdefault(key, []).append(row)

    selected_rows: list[dict] = []
    for group in groups.values():
        selected = max(
            group,
            key=lambda row: (
                not str(row["screening_status"]).startswith("NOT_ANALYSED"),
                int(row.get("source_text_length", 0)),
                int(row.get("candidate_count", 0)),
            ),
        )
        selected["duplicate_json_count"] = len(group)
        selected_rows.append(selected)
    return selected_rows


def candidate_rows(documents: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for document in documents:
        for number, candidate in enumerate(document.get("candidate_details", []), start=1):
            document_id = str(document["document_id"])
            rows.append(
                {
                    "department": document["department"],
                    "year": document["year"],
                    "document_id": document_id,
                    "candidate_id": f"{document_id}_C{number:03d}",
                    "pages": ", ".join(map(str, candidate.get("pages", []))),
                    "local_context_start": candidate["local_start"] + 1,
                    "local_context_end": candidate["local_end"] + 1,
                    "label": candidate["label"],
                    "self_declaration": candidate["self_declaration"],
                    "reason": candidate["reason"],
                    "tools_or_terms": candidate["tools_or_terms"],
                    "tool_mentioned": candidate["tool_mentioned"],
                    "purpose_explained": candidate["purpose_explained"],
                    "documentation_found": candidate["documentation_found"],
                    "dtu_policy_assessment": candidate["dtu_policy_assessment"],
                    "dtu_policy_notes": candidate["dtu_policy_notes"],
                    "local_context": candidate["local_context"],
                    "full_context_start": candidate["start"] + 1,
                    "full_context_end": candidate["end"] + 1,
                    "full_context": candidate["text"],
                    "manual_label": "",
                    "manual_note": "",
                    "LLM_label": "",
                    "LLM_note": "",
                    "manual_dtu_note": "",
                    "source_json": document.get("source_json", ""),
                }
            )
    return rows


def save_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    """Always write a header, even when there are no candidate rows."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary_path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(path)
    except OSError as error:
        temporary_path.unlink(missing_ok=True)
        raise RuntimeError(f"Could not write {path}: {error}. Close the CSV in Excel.") from error


# =============================================================================
# 8. COMMAND-LINE RUNNER AND BUILT-IN REGRESSION TESTS
# =============================================================================


TEST_CASES = [
    ("We used ChatGPT to improve the wording of this thesis.", "DECLARED_AI_USE"),
    ("The thesis did not use generative AI.", "DECLARED_NO_AI_USE"),
    ("I have never used AI tools in this thesis.", "DECLARED_NO_AI_USE"),
    ("Neither ChatGPT nor other GenAI tools contributed to this work.", "DECLARED_NO_AI_USE"),
    ("We refrained from using ChatGPT.", "DECLARED_NO_AI_USE"),
    ("We avoided using generative AI.", "DECLARED_NO_AI_USE"),
    ("GPT-4 was suitable for language editing. We therefore used the model to improve the wording.", "DECLARED_AI_USE"),
    ("We did not use ChatGPT to write the thesis, but we used it for proofreading.", "DECLARED_AI_USE"),
    ("Previous studies used ChatGPT, while we used Claude to proofread the thesis.", "DECLARED_AI_USE"),
    ("We used ChatGPT, which can be used for language editing.", "DECLARED_AI_USE"),
    ("Participants used ChatGPT during the experiment.", "NOT_DECLARATION"),
    ("Future studies could use ChatGPT for analysis.", "MENTION_ONLY"),
    ("ChatGPT can be used for language editing.", "MENTION_ONLY"),
    ("This thesis evaluates Llama as a classifier.", "NOT_DECLARATION"),
    ("According to Smith (2024), ChatGPT was used for coding.", "NOT_DECLARATION"),
    ("Declaration on the use of generative AI", "POSSIBLE_AI_DECLARATION"),
    ("ChatGPT is widely discussed in higher education.", "MENTION_ONLY"),
    ("We acknowledge the use of Gemini for brainstorming.", "DECLARED_AI_USE"),
    ("The manuscript was proofread using Grammarly.", "DECLARED_AI_USE"),
    ("No artificial intelligence tools were used in preparing the report.", "DECLARED_NO_AI_USE"),

    
    (
        "The consensus allergen that was used for immunization of mice was "
        "designed based on conservation of physicochemical properties. The "
        "structure of the consensus allergen was analyzed and compared to "
        "other nsLTP allergens.",
        "NO_SIGNAL",
    ),
    ("There is no scientific consensus on this topic.", "NO_SIGNAL"),
    (
        "Using the built-in cursor functionality of the oscilloscope, the "
        "time elapsed was measured.",
        "NOT_DECLARATION",
    ),
    ("We used the cursor tool to select the region of interest in Figure 4.2.", "NOT_DECLARATION"),
    (
        "Electrochemist Allen J. Bard was cited for his contributions, and "
        "his textbook was analyzed and compared to other reference works.",
        "NOT_DECLARATION",
    ),
    (
        "The go-e Gemini flex was tested. The Gemini flex was analyzed and "
        "compared to the Schneider EVlink Pro AC across all test parameters.",
        "NOT_DECLARATION",
    ),
    (
        "The perplexity score was calculated and compared across all "
        "candidate models.",
        "NOT_DECLARATION",
    ),
    (
        "The perplexity was very high for this configuration. We used the "
        "model in our simulation to generate the final results.",
        "NOT_DECLARATION",
    ),
    (
        "The log files were parsed with a Grok pattern that was designed "
        "and structured to extract timestamp fields.",
        "NOT_DECLARATION",
    ),

    # Guard cases: a bare mention of an ambiguous term must still be caught
    # as a real declaration when genuine context confirms it.
    ("We used Perplexity for our literature search.", "DECLARED_AI_USE"),
    ("We used Consensus and Perplexity for our literature search.", "DECLARED_AI_USE"),
    ("We used Google Bard to help draft the introduction section.", "DECLARED_AI_USE"),
    ("We used consensus.app to search the literature for relevant papers.", "DECLARED_AI_USE"),
    ("This thesis used ChatGPT for language editing.", "DECLARED_AI_USE"),
    ("The report used Gemini to improve readability.", "DECLARED_AI_USE"),
    ("We used DeepSeek to generate Python code for this thesis.", "DECLARED_AI_USE"),
    ("We used Claude 3.5 Sonnet for coding assistance.", "DECLARED_AI_USE"),

    # Scope boundary: conventional ML and research-object uses are not
    # authorial GenAI declarations.
    ("We trained BERT using PyTorch and evaluated the classifier.", "NO_SIGNAL"),
    ("AI has been used in numerous healthcare applications.", "MENTION_ONLY"),
    ("LLMs were used to create fixed-dimensional protein embeddings.", "NOT_DECLARATION"),
    ("This thesis evaluates Llama as a classifier.", "NOT_DECLARATION"),
    ("The perplexity score was calculated for every language model.", "NOT_DECLARATION"),
    ("There are no visible buttons without moving the cursor.", "NOT_DECLARATION"),
    ("Llama-13B was not used because of computational constraints.", "NOT_DECLARATION"),
    ("Participants used ChatGPT during the experiment.", "NOT_DECLARATION"),
    ("The author used an AI tool to proofread this thesis.", "DECLARED_AI_USE"),
    ("No AI tools were used in writing this thesis.", "DECLARED_NO_AI_USE"),
    ("No AI was used while preparing this thesis.", "DECLARED_NO_AI_USE"),
    ("GPT-4 was evaluated as a classifier in Experiment 2.", "NOT_DECLARATION"),
    ("Llama was benchmarked against BERT on the test dataset.", "NOT_DECLARATION"),
    ("Generative AI presents ethical challenges in higher education.", "MENTION_ONLY"),
    ("Previous studies used ChatGPT for academic writing.", "NOT_DECLARATION"),
    ("Students must declare their use of AI tools.", "MENTION_ONLY"),

    
    ("We used GPT-4 to classify our interview data.", "DECLARED_AI_USE"),
    ("We used ChatGPT to compare our results with prior work.", "DECLARED_AI_USE"),
   
    ("GPT-4 was evaluated as a classifier.", "NOT_DECLARATION"),
    ("ChatGPT is discussed in the literature.", "MENTION_ONLY"),
    ("Llama was benchmarked against another model.", "NOT_DECLARATION"),

   
    (
        'Thematic Axis Quotes: "I use the AI Assistant infrequently, about '
        '1-2 times a month."',
        "NOT_DECLARATION",
    ),  # 2025_282_C086-style participant survey quote
    (
        "Open-Ended Survey Responses - AI Assistant Evaluation. My experience "
        "using the AI Assistant has been almost indistinguishable from using "
        "other AI tools such as chatGPT.",
        "NOT_DECLARATION",
    ),  # 2025_282_C099-style participant survey quote
    (
        "ID8. I am already using chat gpt to uncover a lot of already existing content.",
        "NOT_DECLARATION",
    ),  # D13_2024_046_C139-style ID-tagged interview quote
    (
        "To further structure the analysis, I prompted the AI assistant to "
        "identify convergences and divergences within each theme, estimating "
        "the percentage of agreement and disagreement across interviews.",
        "DECLARED_AI_USE",
    ),  # 2025_282_C054: genuine author research-use declaration
    (
        "The steps of this AI-assisted thematic analysis were as follows:",
        "POSSIBLE_AI_DECLARATION",
    ),  # 2025_282_C022: self-referential method cue, tool/action unclear
    (
        "Llama 3.1 70B was selected in the end, as explained in Section 5.3.9.",
        "NOT_DECLARATION",
    ),  # passive model-selection example (approval message item 2)
    ("GPT-4 was evaluated against the baseline.", "NOT_DECLARATION"),
    (
        "The framework supports prompt engineering with GPT-4 as a system component.",
        "NOT_DECLARATION",
    ),
    ("We used GPT-4 to classify the interview data.", "DECLARED_AI_USE"),
    ("We prompted the AI assistant to identify themes.", "DECLARED_AI_USE"),
    ("We used an LLM to generate synthetic data.", "DECLARED_AI_USE"),
    ("Our analysis employed ChatGPT.", "DECLARED_AI_USE"),
    (
        "Katariya, D. (2023). The evolution of ai-generated content systems "
        "from markov model to chatgpt? [Medium]. Medium, Analytics Vidya, 2.",
        "NOT_DECLARATION",
    ),  # D13_2024_031_C181-style short bibliography entry (single citation marker)
    (
        "ID17. Then I do not use for ex chat gpt.",
        "NOT_DECLARATION",
    ),  # D13_2024_046_C141-style participant non-use statement
    (
        "The author did not use any generative AI tools in preparing this thesis.",
        "DECLARED_NO_AI_USE",
    ),  # explicit author non-use statement
    (
        "Respondent 3 mentioned various tools, but the author did not use "
        "ChatGPT in preparing this thesis.",
        "DECLARED_NO_AI_USE",
    ),  # explicit author-attribution override beats a nearby participant marker
    (
        "Participant survey responses varied, but the author used ChatGPT to "
        "draft this thesis.",
        "DECLARED_AI_USE",
    ),  # explicit author-attribution override beats a nearby participant marker
]


def run_self_test() -> None:
    failures: list[str] = []
    for text, expected in TEST_CASES:
        actual = classify_text(text)[0]
        if actual != expected:
            failures.append(f"Expected {expected}, received {actual}: {text}")

    if failures:
        raise SystemExit("Self-test failed:\n" + "\n".join(failures))
    print(f"Self-test passed: {len(TEST_CASES)} classification cases")


# =============================================================================
# 8b. RETRIEVAL-LEVEL AND DOCUMENT-LEVEL REGRESSION TESTS
# =============================================================================
#

RETRIEVAL_TEST_CASES = [
    ("AI is used in healthcare.", False),
    ("GPT-4 was evaluated as a classifier.", False),
    ("Llama was benchmarked against BERT.", False),
    ("We used GPT-4 to classify interview data.", True),
    ("ChatGPT was used to proofread this thesis.", True),
    ("No generative AI tools were used.", True),
    ("Declaration of generative AI use", True),
    ("The consensus allergen was analysed.", False),
    ("We used Consensus.app for literature search.", True),
    ("Jean-Claude Dussaule", False),
    ("precursor populations", False),
    
    ("pre-\ncursor populations", False),
    ("AI-\ngenerated text was used in preparing the report.", True),
]


def run_retrieval_self_test() -> None:
    failures: list[str] = []
    for text, expect_candidate in RETRIEVAL_TEST_CASES:
        units = units_from_text(text)
        found = bool(candidate_indexes(units))
        if found != expect_candidate:
            failures.append(
                f"Expected candidate={expect_candidate}, got {found}: {text!r}"
            )

    if failures:
        raise SystemExit("Retrieval self-test failed:\n" + "\n".join(failures))
    print(f"Retrieval self-test passed: {len(RETRIEVAL_TEST_CASES)} retrieval cases")



_FILLER_LINES = "\n".join(f"Ordinary sentence number {i} about the study design." for i in range(1, 12))

DOCUMENT_TEST_CASES = [
    (
        
        "Declaration of generative AI use\n"
        "We used ChatGPT to improve the wording of this thesis.\n"
        f"{_FILLER_LINES}\n"
        "GPT-4 was evaluated as a classifier in Experiment 2.\n"
        f"{_FILLER_LINES}\n"
        "This thesis evaluates Llama as a classifier.\n",
        1,
        {"DECLARED_AI_USE"},
    ),
    (
        
        "We used ChatGPT to improve the wording of the introduction of this thesis.\n"
        f"{_FILLER_LINES}\n"
        "We used Claude to proofread the conclusion of this thesis.\n",
        2,
        {"DECLARED_AI_USE"},
    ),
    (
        
        "We used an AI-\ngenerated background image for the figures in this thesis.\n"
        "This is an unrelated sentence about the study methodology.\n"
        "We used an AI-\ngenerated background image for the figures in this thesis.\n",
        1,
        {"DECLARED_AI_USE"},
    ),
]


def run_document_self_test() -> None:
    failures: list[str] = []
    for text, expected_count, expected_labels in DOCUMENT_TEST_CASES:
        units = units_from_text(text)
        passages, mismatches, _ = build_candidates(units, context_size=1, document_id="<self-test>")
        if mismatches:
            failures.append(f"Unexpected retrieval_normalization_mismatches={mismatches}: {text!r}")
        if len(passages) != expected_count:
            failures.append(
                f"Expected {expected_count} candidates, got {len(passages)}: {text!r}"
            )
        found_labels = {passage["label"] for passage in passages}
        missing = expected_labels - found_labels
        if missing:
            failures.append(f"Missing expected labels {missing} in {found_labels}: {text!r}")

    if failures:
        raise SystemExit("Document self-test failed:\n" + "\n".join(failures))
    print(f"Document self-test passed: {len(DOCUMENT_TEST_CASES)} document cases")


def read_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Screen cleaned thesis JSON files for GenAI declarations.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--metadata-file", type=Path, action="append")
    parser.add_argument("--context-units", type=int, default=3)
    parser.add_argument(
        "--progress-every",
        type=int,
        default=1,
        help="Print live status after this many files (default: every file).",
    )
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args()


def format_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:d}h {minutes:02d}m {seconds:02d}s"
    if minutes:
        return f"{minutes:d}m {seconds:02d}s"
    return f"{seconds:d}s"


def write_run_manifest(
    output_dir: Path,
    input_dir: Path,
    documents: list[dict],
    candidates: list[dict],
    context_units: int,
    json_file_count: int,
    runtime_seconds: float,
) -> Path:
    """Write an auditable, machine-readable record of the completed run."""

    manifest = {
        "script_version": SCRIPT_VERSION,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_directory": str(input_dir),
        "output_directory": str(output_dir),
        "context_units": context_units,
        "json_files_read": json_file_count,
        "unique_documents_written": len(documents),
        "candidate_passages_written": len(candidates),
        "candidate_documents": sum(int(row.get("candidate_count", 0)) > 0 for row in documents),
        "not_analysed_documents": sum(
            str(row.get("screening_status", "")).startswith("NOT_ANALYSED")
            for row in documents
        ),
        "document_screening_status_counts": dict(
            Counter(str(row.get("screening_status", "")) for row in documents)
        ),
        "candidate_rule_label_counts": dict(
            Counter(str(row.get("label", "")) for row in candidates)
        ),
        "retrieval_normalization_mismatch_count": sum(
            int(row.get("retrieval_normalization_mismatches", 0) or 0) for row in documents
        ),
        "runtime_seconds": round(runtime_seconds, 3),
        "document_csv": DOCUMENT_CSV_NAME,
        "candidate_csv": CANDIDATE_CSV_NAME,
        "no_signal_review_csv": NO_SIGNAL_REVIEW_CSV_NAME,
        "manual_verification_note": (
            "Automated DTU evidence fields are provisional. manual_dtu_note may be "
            "used to confirm or correct the assessment from the candidate passage, "
            "wider context, cleaned JSON, and original PDF when needed."
        ),
    }
    path = output_dir / RUN_MANIFEST_NAME
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)
        file.write("\n")
    temporary_path.replace(path)
    return path


def no_signal_review_rows(documents: list[dict]) -> list[dict]:
    """Create a minimal queue for independent Gemini full-text review.

    The queue retains only document identity, the cleaned JSON location, the
    rule-based result, and blank Gemini result fields. The thesis text is not
    duplicated in the CSV. Gemini must inspect the complete ``source_json``.
    """

    rows: list[dict] = []
    for document in documents:
        if document.get("screening_status") != "NO_AI_TERMS_RETRIEVED":
            continue
        rows.append(
            {
                "department": document.get("department", ""),
                "year": document.get("year", ""),
                "document_id": document.get("document_id", ""),
                "source_json": document.get("source_json", ""),
                "rule_label": "NO_SIGNAL",
                "LLM_label": "",
                "LLM_note": "",
            }
        )
    return rows


def main() -> None:
    args = read_arguments()

    if args.self_test:
        run_self_test()
        run_retrieval_self_test()
        run_document_self_test()
        return

    if not args.input_dir.is_dir():
        raise SystemExit(f"Input directory does not exist: {args.input_dir}")
    if args.context_units < 0:
        raise SystemExit("--context-units must be zero or greater.")
    if args.progress_every < 1:
        raise SystemExit("--progress-every must be at least 1.")

    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()
    document_path = output_dir / DOCUMENT_CSV_NAME
    candidate_path = output_dir / CANDIDATE_CSV_NAME

    print(f"Input JSON directory       : {input_dir}")
    print(f"Document CSV destination  : {document_path}")
    print(f"Candidate CSV destination : {candidate_path}")

    json_files = sorted(input_dir.rglob("*.json"))
    if not json_files:
        raise SystemExit(f"No JSON files found under: {input_dir}")

    metadata_files = find_metadata_files(args.metadata_file)
    metadata_lookup = load_metadata(metadata_files)

    processed: list[dict] = []
    run_started = time.perf_counter()
    try:
        for number, json_file in enumerate(json_files, start=1):
            print(
                f"[{number}/{len(json_files)}] START {json_file.name}",
                flush=True,
            )
            file_started = time.perf_counter()
            result = process_json(json_file, input_dir, metadata_lookup, args.context_units)
            processed.append(result)
            elapsed = time.perf_counter() - file_started
            total_elapsed = time.perf_counter() - run_started
            average = total_elapsed / number
            eta = average * (len(json_files) - number)

            if number % args.progress_every == 0 or elapsed >= 5 or number == len(json_files):
                print(
                    f"[{number}/{len(json_files)}] DONE  {json_file.name} | "
                    f"file={elapsed:.2f}s | candidates={result.get('candidate_count', 0)} | "
                    f"signals={result.get('broad_signal_count', 0)} | "
                    f"elapsed={format_duration(total_elapsed)} | "
                    f"ETA={format_duration(eta)}",
                    flush=True,
                )

    except KeyboardInterrupt:
        print("\nInterrupted by user. No partial output files were written.", flush=True)
        raise SystemExit(130)

    documents = deduplicate_documents(processed)
    documents.sort(key=lambda row: (str(row["department"]), str(row["year"]), str(row["document_id"])))
    candidates = candidate_rows(documents)

    # Try both files independently. A locked document CSV must not prevent the
    # candidate CSV write attempt.
    errors: list[str] = []
    for path, rows, columns in (
        (document_path, documents, DOCUMENT_COLUMNS),
        (candidate_path, candidates, CANDIDATE_COLUMNS),
    ):
        try:
            save_csv(path, rows, columns)
        except RuntimeError as error:
            errors.append(str(error))
    if errors:
        raise SystemExit("\n".join(errors))

    no_signal_path = output_dir / NO_SIGNAL_REVIEW_CSV_NAME
    no_signal_rows = no_signal_review_rows(documents)
    save_csv(no_signal_path, no_signal_rows, NO_SIGNAL_REVIEW_COLUMNS)

    total_runtime = time.perf_counter() - run_started
    manifest_path = write_run_manifest(
        output_dir=output_dir,
        input_dir=input_dir,
        documents=documents,
        candidates=candidates,
        context_units=args.context_units,
        json_file_count=len(json_files),
        runtime_seconds=total_runtime,
    )

    not_analysed = sum(str(row["screening_status"]).startswith("NOT_ANALYSED") for row in documents)
    candidate_documents = sum(int(row["candidate_count"]) > 0 for row in documents)

    print("=" * 68)
    print("GenAI declaration screening complete")
    print("=" * 68)
    print(f"JSON files read            : {len(json_files)}")
    print(f"Unique theses written     : {len(documents)}")
    print(f"Theses with candidates    : {candidate_documents}")
    print(f"Candidate passages        : {len(candidates)}")
    print(f"Total runtime             : {total_runtime:.1f}s")
    print(f"Not analysed              : {not_analysed}")
    print(f"Document review CSV       : {document_path}")
    print(f"Candidate review CSV      : {candidate_path}")
    print(f"NO_SIGNAL review CSV      : {no_signal_path} ({len(no_signal_rows)} rows)")
    print(f"Run manifest              : {manifest_path}")
    print("Important: manually validate all candidates and a sample of negatives.")


if __name__ == "__main__":
    main()
