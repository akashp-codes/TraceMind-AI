import re
from dataclasses import dataclass
from typing import Any

from app.schemas.log_upload import ParsingErrorDetail
from app.services.log_normalizer import LEVEL_NORMALIZATION_MAP
from app.services.log_validator import validate_and_normalize_record
from app.services.parser_exceptions import CustomRegexError, FormatDetectionError

_TS_RE = (
    r"\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:[.,]\d+)?(?:Z|z|[+-]\d{2}:?\d{2})?"
)
_LVL_RE = r"[A-Za-z]+"

_NESTED_QUANTIFIER_RE = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*?{]")


@dataclass(frozen=True)
class TxtPattern:
    """Named regex pattern definition for unstructured/semi-structured TXT logs."""

    name: str
    description: str
    example: str
    regex: re.Pattern[str]


TXT_PATTERNS: tuple[TxtPattern, ...] = (
    TxtPattern(
        name="pattern_c_pipe_delimited",
        description="Pipe-delimited timestamp | level | source | message",
        example="2026-12-18T15:30:00Z | ERROR | payment.py | Database connection failed",
        regex=re.compile(
            rf"^(?P<timestamp>{_TS_RE})\s*\|\s*(?P<level>{_LVL_RE})\s*\|\s*"
            r"(?:(?P<source>[^|]*?)\s*\|\s*)?(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_d_bracketed_level_source",
        description="Timestamp followed by [LEVEL] [source] message",
        example="2026-12-18 15:30:00 [ERROR] [payment.py] Database connection failed",
        regex=re.compile(
            rf"^(?P<timestamp>{_TS_RE})\s+\[(?P<level>{_LVL_RE})\]\s+"
            r"(?:[\[\(](?P<source>[^\]\)]*)[\]\)]\s*(?:[-:]\s*)?)?(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_b_level_first",
        description="[LEVEL] timestamp - message (with optional source)",
        example="[ERROR] 2026-12-18 15:30:00 - Database connection failed",
        regex=re.compile(
            rf"^\[(?P<level>{_LVL_RE})\]\s+(?P<timestamp>{_TS_RE})\s+"
            r"(?:(?P<source>\S+)\s+-\s+|-\s+|:\s+)?(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_g_dash_separated",
        description="Timestamp - source - LEVEL - message",
        example="2026-12-18 15:30:00,123 - payment.py - ERROR - Database connection failed",
        regex=re.compile(
            rf"^(?P<timestamp>{_TS_RE})\s+-\s+(?P<source>.+?)\s+-\s+"
            rf"(?P<level>{_LVL_RE})\s+-\s+(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_e_bracketed_timestamp",
        description="[timestamp] [LEVEL] [source] message",
        example="[2026-12-18 15:30:00] [ERROR] [payment.py] Database connection failed",
        regex=re.compile(
            rf"^\[(?P<timestamp>{_TS_RE})\]\s+\[?(?P<level>{_LVL_RE})\]?\s+"
            r"(?:\[(?P<source>[^\]]+)\]\s*)?(?:-\s*)?(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_a_standard",
        description="Timestamp LEVEL source message",
        example="2026-12-18 15:30:00 ERROR payment.py Database connection failed",
        regex=re.compile(
            rf"^(?P<timestamp>{_TS_RE})\s+(?P<level>{_LVL_RE})\s+"
            r"(?P<source>\S+)\s+(?P<message>.+)$"
        ),
    ),
    TxtPattern(
        name="pattern_f_timestamp_level_colon",
        description="Timestamp LEVEL: message (no source)",
        example="2026-12-18 15:30:00 ERROR: Database connection failed",
        regex=re.compile(
            rf"^(?P<timestamp>{_TS_RE})\s+(?:-\s+)?(?P<level>{_LVL_RE})\s*[:\-]\s+(?P<message>.+)$"
        ),
    ),
)

_PATTERN_BY_NAME: dict[str, TxtPattern] = {p.name: p for p in TXT_PATTERNS}


def compile_custom_regex(pattern_str: str) -> re.Pattern[str]:
    """Compile and validate a user-provided regex with named capture groups."""
    if not pattern_str or not pattern_str.strip():
        raise CustomRegexError("Custom regular expression cannot be empty.")

    if len(pattern_str) > 1000:
        raise CustomRegexError("Custom regular expression exceeds 1000 characters.")

    if _NESTED_QUANTIFIER_RE.search(pattern_str):
        raise CustomRegexError(
            "Custom regular expression contains unsafe nested quantifiers."
        )

    try:
        compiled = re.compile(pattern_str)
    except re.error as exc:
        raise CustomRegexError(f"Invalid custom regular expression: {exc}") from exc

    if "message" not in compiled.groupindex:
        raise CustomRegexError(
            "Custom regular expression must define a named '(?P<message>...)' group."
        )

    return compiled


def _is_known_level(raw_level: str | None) -> bool:
    if not raw_level:
        return False
    return raw_level.strip().strip("[]()").upper() in LEVEL_NORMALIZATION_MAP


def detect_txt_pattern(content: str, sample_limit: int = 30) -> TxtPattern | None:
    """
    Detect the best matching built-in TXT log pattern across sample lines.

    Requires extracted level to be a known severity during detection so
    arbitrary dated prose is not misidentified as structured logs.
    """
    sample_lines: list[str] = []
    for raw_line in content.splitlines():
        cleaned = raw_line.lstrip("\ufeff").strip()
        if cleaned:
            sample_lines.append(cleaned)
            if len(sample_lines) >= sample_limit:
                break

    if not sample_lines:
        return None

    best_pattern: TxtPattern | None = None
    best_score = 0

    for pattern in TXT_PATTERNS:
        score = 0
        for line in sample_lines:
            match = pattern.regex.match(line)
            if match and _is_known_level(match.groupdict().get("level")):
                score += 1
        if score > best_score:
            best_score = score
            best_pattern = pattern

    if best_pattern is not None:
        return best_pattern

    # Secondary pass: allow structurally matching timestamp+level lines so invalid
    # timestamps/levels on single-line files still produce clear record-level errors
    for pattern in TXT_PATTERNS:
        for line in sample_lines:
            if pattern.regex.match(line):
                return pattern

    return None


def _match_line_against_patterns(
    line: str,
    primary_pattern: TxtPattern,
) -> tuple[re.Match[str], TxtPattern] | None:
    match = primary_pattern.regex.match(line)
    if match:
        return match, primary_pattern

    for candidate in TXT_PATTERNS:
        if candidate.name == primary_pattern.name:
            continue
        alt_match = candidate.regex.match(line)
        if alt_match and _is_known_level(alt_match.groupdict().get("level")):
            return alt_match, candidate

    return None


def parse_txt_content(
    content: str,
    *,
    custom_regex: str | None = None,
    pattern_name: str | None = None,
) -> dict[str, Any]:
    """Parse TXT log content using auto-detected patterns or a user custom regex."""
    compiled_custom: re.Pattern[str] | None = None
    primary_pattern: TxtPattern | None = None

    if custom_regex is not None:
        compiled_custom = compile_custom_regex(custom_regex)
        detected_name = "custom_regex"
        detected_description = "User-configured regular expression"
    else:
        if pattern_name and pattern_name in _PATTERN_BY_NAME:
            primary_pattern = _PATTERN_BY_NAME[pattern_name]
        else:
            primary_pattern = detect_txt_pattern(content)

        if primary_pattern is None:
            raise FormatDetectionError(
                "Could not recognize TXT log format. Supported TXT patterns include "
                "standard space-delimited, [LEVEL] timestamp - message, pipe-delimited "
                "(|), and timestamp [LEVEL] [source] message, or provide a custom_regex."
            )
        detected_name = primary_pattern.name
        detected_description = primary_pattern.description

    lines = content.splitlines()
    valid_records: list[dict[str, Any]] = []
    parsing_errors: list[ParsingErrorDetail] = []
    invalid_lines: list[int] = []
    pattern_counts: dict[str, int] = {}
    complete_count = 0
    partial_count = 0
    total_records = 0

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.lstrip("\ufeff").strip()
        if not line:
            continue

        total_records += 1

        if compiled_custom is not None:
            match = compiled_custom.match(line)
            matched_pattern_name = "custom_regex"
        else:
            assert primary_pattern is not None
            matched = _match_line_against_patterns(line, primary_pattern)
            match = matched[0] if matched else None
            matched_pattern_name = matched[1].name if matched else None

        if not match:
            invalid_lines.append(line_number)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=line_number,
                    record_number=total_records,
                    reason="Line did not match expected log pattern.",
                    raw_preview=line[:200],
                )
            )
            continue

        data = match.groupdict()
        validated = validate_and_normalize_record(
            {
                "timestamp": data.get("timestamp"),
                "level": data.get("level"),
                "source": data.get("source"),
                "message": data.get("message"),
            }
        )

        if not validated.is_valid or validated.normalized is None:
            invalid_lines.append(line_number)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=line_number,
                    record_number=total_records,
                    reason=validated.error or "Invalid log record.",
                    raw_preview=line[:200],
                )
            )
            continue

        valid_records.append(validated.normalized)
        if matched_pattern_name is not None:
            pattern_counts[matched_pattern_name] = (
                pattern_counts.get(matched_pattern_name, 0) + 1
            )
        if validated.is_partial:
            partial_count += 1
        else:
            complete_count += 1

    detected_patterns = list(pattern_counts.keys())
    if compiled_custom is not None:
        summary_pattern_name = "custom_regex"
        summary_pattern_desc = "User-configured regular expression"
    elif len(detected_patterns) > 1:
        summary_pattern_name = "mixed_txt_patterns"
        summary_pattern_desc = (
            f"Multiple TXT patterns detected ({len(detected_patterns)} patterns)"
        )
    elif len(detected_patterns) == 1:
        only_pattern = _PATTERN_BY_NAME[detected_patterns[0]]
        summary_pattern_name = only_pattern.name
        summary_pattern_desc = only_pattern.description
    else:
        summary_pattern_name = detected_name
        summary_pattern_desc = detected_description

    return {
        "valid_records": valid_records,
        "total_records": total_records,
        "complete_records": complete_count,
        "partially_parsed_records": partial_count,
        "invalid_records": len(parsing_errors),
        "parsing_errors": parsing_errors,
        "total_lines": len(lines),
        "invalid_lines": invalid_lines,
        "pattern_name": summary_pattern_name,
        "pattern_description": summary_pattern_desc,
        "detected_patterns": detected_patterns,
        "pattern_distribution": pattern_counts,
        "field_mapping": None,
        "available_fields": None,
        "custom_regex_used": compiled_custom is not None,
    }
