import csv
import io
import json
import ntpath
import posixpath
from dataclasses import dataclass

from app.services.csv_parser import detect_csv_delimiter
from app.services.json_parser import validate_json_depth
from app.services.log_normalizer import FIELD_ALIASES, normalize_key_name
from app.services.parser_exceptions import (
    EmptyFileError,
    FormatDetectionError,
    UnsafeContentError,
    UnsupportedFormatError,
)
from app.services.txt_parser import compile_custom_regex, detect_txt_pattern

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {".txt", ".log", ".csv", ".json", ".jsonl", ".ndjson"}
)

_KNOWN_ALIAS_SET: frozenset[str] = frozenset(
    alias for aliases in FIELD_ALIASES.values() for alias in aliases
)


@dataclass(frozen=True)
class FormatDetectionResult:
    """Result of automatic filename + content format detection."""

    detected_format: str  # "txt", "csv", "json", "jsonl"
    safe_filename: str
    extension: str
    txt_pattern_name: str | None = None


def validate_filename(filename: str | None) -> tuple[str, str]:
    """
    Validate uploaded filename against path traversal and unsupported extensions.

    Returns (safe_basename, lowercase_extension).
    """
    if not filename or not filename.strip():
        raise UnsupportedFormatError("Filename is required.")

    raw = filename.strip()
    if "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
        raise UnsupportedFormatError("Invalid filename.")

    basename = ntpath.basename(posixpath.basename(raw))
    if not basename or basename in {".", ".."}:
        raise UnsupportedFormatError("Invalid filename.")

    dot_idx = basename.rfind(".")
    if dot_idx == -1:
        raise UnsupportedFormatError(
            "File must have a supported extension (.txt, .log, .csv, .json, .jsonl, .ndjson)."
        )

    ext = basename[dot_idx:].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"Unsupported file extension '{ext}'. Supported formats: TXT, CSV, JSON, JSONL/NDJSON."
        )

    return basename, ext


def validate_text_safety(content: str) -> None:
    """Reject empty content or binary control characters."""
    if "\x00" in content:
        raise UnsafeContentError("File contains invalid NUL bytes.")

    stripped = content.lstrip("\ufeff").strip()
    if not stripped:
        raise EmptyFileError("Uploaded file is empty.")

    sample = stripped[:4096]
    disallowed_ctrl = sum(
        1 for ch in sample if ord(ch) < 32 and ch not in ("\n", "\r", "\t")
    )
    if disallowed_ctrl > 0:
        raise UnsafeContentError(
            "File contains unsupported binary or control characters."
        )


def _looks_like_jsonl(non_empty_lines: list[str]) -> bool:
    if not non_empty_lines:
        return False

    json_dict_lines = 0
    checked = 0
    for line in non_empty_lines[:20]:
        if not line.startswith("{"):
            continue
        checked += 1
        try:
            validate_json_depth(line)
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                json_dict_lines += 1
        except Exception:
            continue

    return json_dict_lines >= 1 and checked >= 1


def _looks_like_csv(
    content: str,
    extension: str,
    explicit_mapping: dict[str, str] | None = None,
) -> bool:
    cleaned = content.lstrip("\ufeff")
    non_empty_lines = [line for line in cleaned.splitlines() if line.strip()]
    if not non_empty_lines:
        return False

    # Avoid misclassifying JSON/JSONL or TXT lines that contain commas
    first_line = non_empty_lines[0].strip()
    if first_line.startswith(("{", "[")):
        return False

    if detect_txt_pattern(non_empty_lines[0]) is not None:
        return False

    delimiter = detect_csv_delimiter(cleaned)
    sample_rows = list(csv.reader(io.StringIO("\n".join(non_empty_lines[:10])), delimiter=delimiter))
    if not sample_rows:
        return False

    headers = [cell.strip() for cell in sample_rows[0]]
    if len(headers) < 2:
        return False

    normalized_headers = [normalize_key_name(h) for h in headers]
    has_recognized_header = any(h in _KNOWN_ALIAS_SET for h in normalized_headers)

    mapped_match = False
    if explicit_mapping:
        header_lower = {h.lower() for h in headers}
        mapped_match = any(
            v.strip().lower() in header_lower
            for v in explicit_mapping.values()
            if isinstance(v, str) and v.strip()
        )

    if extension == ".csv":
        return True

    if has_recognized_header or mapped_match:
        return True

    return False


def detect_log_format(
    filename: str | None,
    content: str,
    *,
    custom_regex: str | None = None,
    field_mapping: dict[str, str] | None = None,
) -> FormatDetectionResult:
    """
    Identify the true log format using extension validation and content inspection.

    Does not trust file extension alone.
    """
    safe_filename, ext = validate_filename(filename)
    validate_text_safety(content)

    if custom_regex is not None:
        compile_custom_regex(custom_regex)
        return FormatDetectionResult(
            detected_format="txt",
            safe_filename=safe_filename,
            extension=ext,
            txt_pattern_name="custom_regex",
        )

    stripped = content.lstrip("\ufeff").strip()
    non_empty_lines = [
        line.lstrip("\ufeff").strip()
        for line in content.splitlines()
        if line.strip()
    ]

    # 1. Inspect JSON vs JSONL by content
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            validate_json_depth(stripped)
            parsed = json.loads(stripped)
            if isinstance(parsed, (dict, list)):
                if ext in {".jsonl", ".ndjson"} and isinstance(parsed, dict):
                    return FormatDetectionResult(
                        detected_format="jsonl",
                        safe_filename=safe_filename,
                        extension=ext,
                    )
                return FormatDetectionResult(
                    detected_format="json",
                    safe_filename=safe_filename,
                    extension=ext,
                )
        except UnsafeContentError:
            raise
        except json.JSONDecodeError:
            if len(non_empty_lines) >= 1 and _looks_like_jsonl(non_empty_lines):
                return FormatDetectionResult(
                    detected_format="jsonl",
                    safe_filename=safe_filename,
                    extension=ext,
                )
            if ext in {".jsonl", ".ndjson"}:
                return FormatDetectionResult(
                    detected_format="jsonl",
                    safe_filename=safe_filename,
                    extension=ext,
                )
            if ext == ".json":
                return FormatDetectionResult(
                    detected_format="json",
                    safe_filename=safe_filename,
                    extension=ext,
                )

    if ext in {".jsonl", ".ndjson"}:
        if _looks_like_jsonl(non_empty_lines):
            return FormatDetectionResult(
                detected_format="jsonl",
                safe_filename=safe_filename,
                extension=ext,
            )
        raise FormatDetectionError(
            "File has a JSONL/NDJSON extension but does not contain valid JSON log lines."
        )

    if ext == ".json":
        raise FormatDetectionError(
            "File has a .json extension but content is not valid JSON."
        )

    # 2. Inspect TXT patterns vs CSV headers
    txt_pattern = detect_txt_pattern(content)
    if txt_pattern is not None and ext != ".csv":
        return FormatDetectionResult(
            detected_format="txt",
            safe_filename=safe_filename,
            extension=ext,
            txt_pattern_name=txt_pattern.name,
        )

    if _looks_like_csv(content, ext, explicit_mapping=field_mapping):
        return FormatDetectionResult(
            detected_format="csv",
            safe_filename=safe_filename,
            extension=ext,
        )

    if txt_pattern is not None:
        return FormatDetectionResult(
            detected_format="txt",
            safe_filename=safe_filename,
            extension=ext,
            txt_pattern_name=txt_pattern.name,
        )

    raise FormatDetectionError(
        "Unable to detect a supported log format from file content. "
        "Ensure the file matches a supported TXT, CSV, JSON, or JSONL format, "
        "or supply a custom field_mapping or custom_regex."
    )
