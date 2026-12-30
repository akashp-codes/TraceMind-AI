from typing import Any

from app.schemas.log_upload import DetectedMappingInfo
from app.services.csv_parser import parse_csv_content
from app.services.format_detector import detect_log_format
from app.services.json_parser import parse_json_content, parse_jsonl_content
from app.services.mapping_registry import MappingRegistry, get_mapping_registry
from app.services.parser_exceptions import FormatDetectionError
from app.services.txt_parser import parse_txt_content


def parse_txt_logs(content: str) -> dict[str, Any]:
    """
    Backward-compatible TXT log parser supporting all built-in TXT patterns.

    Preserves legacy return keys (`parsed_logs`, `total_lines`,
    `successful_lines`, `invalid_lines`) while exposing extended metadata.
    """
    if not content or not content.strip():
        return {
            "parsed_logs": [],
            "total_lines": 0,
            "successful_lines": 0,
            "invalid_lines": [],
            "partially_parsed_records": 0,
            "parsing_errors": [],
            "pattern_name": None,
            "detected_patterns": [],
            "pattern_distribution": {},
        }

    result = parse_txt_content(content)
    return {
        "parsed_logs": result["valid_records"],
        "total_lines": result["total_lines"],
        "successful_lines": len(result["valid_records"]),
        "invalid_lines": result["invalid_lines"],
        "partially_parsed_records": result["partially_parsed_records"],
        "parsing_errors": result["parsing_errors"],
        "pattern_name": result["pattern_name"],
        "detected_patterns": result["detected_patterns"],
        "pattern_distribution": result["pattern_distribution"],
    }


def parse_log_file(
    *,
    filename: str | None,
    content: str,
    field_mapping: dict[str, str] | None = None,
    custom_regex: str | None = None,
    mapping_name: str | None = None,
    registry: MappingRegistry | None = None,
) -> dict[str, Any]:
    """
    Detect format, resolve optional custom mappings, parse, and validate logs.

    Returns a normalized result dictionary ready for database insertion and
    upload report generation.
    """
    active_registry = registry or get_mapping_registry()
    effective_mapping = dict(field_mapping) if field_mapping else None
    effective_regex = custom_regex
    preset_used: str | None = None

    if mapping_name:
        preset = active_registry.get(mapping_name)
        if preset is None:
            raise FormatDetectionError(
                f"Mapping preset '{mapping_name}' was not found."
            )
        preset_used = preset.name
        if effective_mapping is None and preset.field_mapping is not None:
            effective_mapping = preset.field_mapping.to_compact_dict() or None
        if effective_regex is None and preset.custom_regex is not None:
            effective_regex = preset.custom_regex

    detection = detect_log_format(
        filename,
        content,
        custom_regex=effective_regex,
        field_mapping=effective_mapping,
    )

    if detection.detected_format == "txt":
        parsed = parse_txt_content(
            content,
            custom_regex=effective_regex,
            pattern_name=detection.txt_pattern_name,
        )
    elif detection.detected_format == "csv":
        parsed = parse_csv_content(
            content,
            field_mapping=effective_mapping,
        )
    elif detection.detected_format == "json":
        parsed = parse_json_content(
            content,
            field_mapping=effective_mapping,
        )
    elif detection.detected_format == "jsonl":
        parsed = parse_jsonl_content(
            content,
            field_mapping=effective_mapping,
        )
    else:
        raise FormatDetectionError(
            f"Unsupported detected log format: '{detection.detected_format}'."
        )

    valid_count = len(parsed["valid_records"])
    raw_pattern_name = parsed.get("pattern_name")
    detected_patterns = parsed.get("detected_patterns")
    if detected_patterns is None:
        detected_patterns = (
            [raw_pattern_name] if (raw_pattern_name and valid_count > 0) else []
        )

    pattern_distribution = parsed.get("pattern_distribution")
    if pattern_distribution is None:
        pattern_distribution = (
            {raw_pattern_name: valid_count}
            if (raw_pattern_name and valid_count > 0)
            else {}
        )

    mapping_info = DetectedMappingInfo(
        pattern_name=raw_pattern_name,
        pattern_description=parsed.get("pattern_description"),
        detected_patterns=detected_patterns,
        pattern_distribution=pattern_distribution,
        field_mapping=parsed.get("field_mapping"),
        available_fields=parsed.get("available_fields"),
        custom_regex_used=bool(parsed.get("custom_regex_used")),
        mapping_preset_used=preset_used,
    )

    return {
        "filename": detection.safe_filename,
        "detected_format": detection.detected_format,
        "detected_patterns": detected_patterns,
        "pattern_distribution": pattern_distribution,
        "valid_records": parsed["valid_records"],
        "total_records": parsed["total_records"],
        "successfully_parsed_records": valid_count,
        "complete_records": parsed["complete_records"],
        "partially_parsed_records": parsed["partially_parsed_records"],
        "invalid_records": parsed["invalid_records"],
        "parsing_errors": parsed["parsing_errors"],
        "detected_pattern_or_mapping": mapping_info,
        "total_lines": parsed["total_lines"],
        "successful_lines": valid_count,
        "invalid_lines": parsed["invalid_lines"],
    }
