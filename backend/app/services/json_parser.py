import json
from typing import Any

from app.schemas.log_upload import ParsingErrorDetail
from app.services.log_normalizer import resolve_field_mapping
from app.services.log_validator import validate_and_normalize_record
from app.services.parser_exceptions import (
    AmbiguousMappingError,
    FormatDetectionError,
    UnsafeContentError,
)

MAX_JSON_DEPTH = 20


def validate_json_depth(raw_text: str, max_depth: int = MAX_JSON_DEPTH) -> None:
    """
    Scan JSON structural nesting depth in O(n) before json.loads().

    Protects against deeply nested payloads that could trigger RecursionError
    or excessive memory/CPU overhead.
    """
    depth = 0
    in_string = False
    escaped = False

    for ch in raw_text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch in ("{", "["):
            depth += 1
            if depth > max_depth:
                raise UnsafeContentError(
                    f"JSON exceeds maximum allowed nesting depth of {max_depth}."
                )
        elif ch in ("}", "]"):
            depth = max(0, depth - 1)


def _reject_nonstandard_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON constant '{value}' is not allowed.")


def _safe_json_loads(raw_text: str) -> Any:
    validate_json_depth(raw_text, MAX_JSON_DEPTH)
    try:
        return json.loads(raw_text, parse_constant=_reject_nonstandard_constant)
    except RecursionError as exc:
        raise UnsafeContentError(
            f"JSON exceeds maximum allowed nesting depth of {MAX_JSON_DEPTH}."
        ) from exc


def _extract_nested_value(obj: dict[str, Any], key_path: str) -> Any:
    if key_path in obj:
        return obj[key_path]

    if "." not in key_path:
        return None

    current: Any = obj
    for segment in key_path.split("."):
        if not isinstance(current, dict) or segment not in current:
            return None
        current = current[segment]
    return current


def _extract_record_fields(
    obj: dict[str, Any],
    explicit_mapping: dict[str, str] | None,
) -> tuple[dict[str, Any], dict[str, str]]:
    keys = [str(k) for k in obj.keys()]
    resolved = resolve_field_mapping(
        keys,
        explicit_mapping=explicit_mapping,
        strict_available_keys=False,
    )
    raw_fields = {
        canonical: _extract_nested_value(obj, target_key)
        for canonical, target_key in resolved.items()
    }
    return raw_fields, resolved


def _process_json_object_item(
    item: Any,
    *,
    line_number: int | None,
    record_number: int,
    explicit_mapping: dict[str, str] | None,
    raw_preview: str,
) -> tuple[dict[str, Any] | None, bool, dict[str, str] | None, ParsingErrorDetail | None]:
    if not isinstance(item, dict):
        return (
            None,
            False,
            None,
            ParsingErrorDetail(
                line_number=line_number,
                record_number=record_number,
                reason=f"Expected a JSON object, got {type(item).__name__}.",
                raw_preview=raw_preview,
            ),
        )

    try:
        raw_fields, resolved = _extract_record_fields(item, explicit_mapping)
    except AmbiguousMappingError as exc:
        return (
            None,
            False,
            None,
            ParsingErrorDetail(
                line_number=line_number,
                record_number=record_number,
                reason=str(exc),
                raw_preview=raw_preview,
            ),
        )

    validated = validate_and_normalize_record(raw_fields)
    if not validated.is_valid or validated.normalized is None:
        return (
            None,
            False,
            resolved,
            ParsingErrorDetail(
                line_number=line_number,
                record_number=record_number,
                reason=validated.error or "Invalid JSON log record.",
                raw_preview=raw_preview,
            ),
        )

    return validated.normalized, validated.is_partial, resolved, None


def parse_json_content(
    content: str,
    *,
    field_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse a JSON array of log objects or a single JSON log object."""
    cleaned = content.lstrip("\ufeff").strip()
    try:
        parsed = _safe_json_loads(cleaned)
    except UnsafeContentError:
        raise
    except (json.JSONDecodeError, ValueError) as exc:
        raise FormatDetectionError(f"Invalid JSON syntax: {exc}") from exc

    if isinstance(parsed, dict):
        items: list[Any] = [parsed]
        pattern_name = "json_single_object"
        pattern_desc = "Single JSON log object"
    elif isinstance(parsed, list):
        items = parsed
        pattern_name = "json_array"
        pattern_desc = "JSON array of log objects"
    else:
        raise FormatDetectionError(
            "JSON log content must be a JSON object or an array of JSON objects."
        )

    valid_records: list[dict[str, Any]] = []
    parsing_errors: list[ParsingErrorDetail] = []
    invalid_lines: list[int] = []
    complete_count = 0
    partial_count = 0
    detected_mapping: dict[str, str] | None = None
    available_keys: list[str] = []

    for idx, item in enumerate(items, start=1):
        if isinstance(item, dict):
            for k in item.keys():
                key_str = str(k)
                if key_str not in available_keys:
                    available_keys.append(key_str)

        preview = json.dumps(item, default=str)[:200] if item is not None else "null"
        normalized, is_partial, resolved, err = _process_json_object_item(
            item,
            line_number=None,
            record_number=idx,
            explicit_mapping=field_mapping,
            raw_preview=preview,
        )
        if resolved and detected_mapping is None:
            detected_mapping = resolved

        if err is not None or normalized is None:
            invalid_lines.append(idx)
            if err is not None:
                parsing_errors.append(err)
            continue

        valid_records.append(normalized)
        if is_partial:
            partial_count += 1
        else:
            complete_count += 1

    # Surface mapping ambiguity directly when no records succeeded and ambiguity occurred
    if not valid_records and parsing_errors and available_keys and field_mapping is None:
        resolve_field_mapping(available_keys, explicit_mapping=None, strict_available_keys=False)

    return {
        "valid_records": valid_records,
        "total_records": len(items),
        "complete_records": complete_count,
        "partially_parsed_records": partial_count,
        "invalid_records": len(parsing_errors),
        "parsing_errors": parsing_errors,
        "total_lines": len(content.splitlines()),
        "invalid_lines": invalid_lines,
        "pattern_name": pattern_name,
        "pattern_description": pattern_desc,
        "field_mapping": detected_mapping or field_mapping,
        "available_fields": available_keys or None,
        "custom_regex_used": False,
    }


def parse_jsonl_content(
    content: str,
    *,
    field_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse JSONL / NDJSON content containing one JSON log object per line."""
    lines = content.splitlines()
    valid_records: list[dict[str, Any]] = []
    parsing_errors: list[ParsingErrorDetail] = []
    invalid_lines: list[int] = []
    complete_count = 0
    partial_count = 0
    total_records = 0
    detected_mapping: dict[str, str] | None = None
    available_keys: list[str] = []

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.lstrip("\ufeff").strip()
        if not line:
            continue

        total_records += 1
        try:
            item = _safe_json_loads(line)
        except UnsafeContentError as exc:
            invalid_lines.append(line_number)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=line_number,
                    record_number=total_records,
                    reason=str(exc),
                    raw_preview=line[:200],
                )
            )
            continue
        except (json.JSONDecodeError, ValueError) as exc:
            invalid_lines.append(line_number)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=line_number,
                    record_number=total_records,
                    reason=f"Malformed JSON line: {exc.args[0]}",
                    raw_preview=line[:200],
                )
            )
            continue

        if isinstance(item, dict):
            for k in item.keys():
                key_str = str(k)
                if key_str not in available_keys:
                    available_keys.append(key_str)

        normalized, is_partial, resolved, err = _process_json_object_item(
            item,
            line_number=line_number,
            record_number=total_records,
            explicit_mapping=field_mapping,
            raw_preview=line[:200],
        )
        if resolved and detected_mapping is None:
            detected_mapping = resolved

        if err is not None or normalized is None:
            invalid_lines.append(line_number)
            if err is not None:
                parsing_errors.append(err)
            continue

        valid_records.append(normalized)
        if is_partial:
            partial_count += 1
        else:
            complete_count += 1

    return {
        "valid_records": valid_records,
        "total_records": total_records,
        "complete_records": complete_count,
        "partially_parsed_records": partial_count,
        "invalid_records": len(parsing_errors),
        "parsing_errors": parsing_errors,
        "total_lines": len(lines),
        "invalid_lines": invalid_lines,
        "pattern_name": "jsonl_ndjson",
        "pattern_description": "JSONL / NDJSON line-delimited JSON objects",
        "field_mapping": detected_mapping or field_mapping,
        "available_fields": available_keys or None,
        "custom_regex_used": False,
    }
