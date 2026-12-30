import csv
import io
from typing import Any

from app.schemas.log_upload import ParsingErrorDetail
from app.services.log_normalizer import resolve_field_mapping
from app.services.log_validator import validate_and_normalize_record
from app.services.parser_exceptions import FormatDetectionError


def detect_csv_delimiter(content: str) -> str:
    """Detect whether standard comma or an alternative delimiter (;, \\t) is used."""
    sample_lines = [
        line.lstrip("\ufeff")
        for line in content.splitlines()
        if line.strip()
    ][:5]

    if not sample_lines:
        return ","

    for delimiter in (",", ";", "\t"):
        parsed_rows = list(csv.reader(sample_lines, delimiter=delimiter))
        col_counts = [len(row) for row in parsed_rows if row]
        if col_counts and col_counts[0] >= 2 and all(c == col_counts[0] for c in col_counts):
            return delimiter

    return ","


def parse_csv_content(
    content: str,
    *,
    field_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse CSV log content with automatic column alias resolution or custom mapping."""
    cleaned_content = content.lstrip("\ufeff")
    delimiter = detect_csv_delimiter(cleaned_content)
    reader = csv.reader(io.StringIO(cleaned_content), delimiter=delimiter)

    raw_rows = list(reader)
    if not raw_rows:
        raise FormatDetectionError("CSV file contains no header row.")

    headers = [cell.strip() for cell in raw_rows[0]]
    if len(headers) < 2 or not any(headers):
        raise FormatDetectionError(
            "CSV file must contain a header row with at least two columns."
        )

    resolved_mapping = resolve_field_mapping(
        headers,
        explicit_mapping=field_mapping,
        strict_available_keys=True,
    )

    header_index = {header: idx for idx, header in enumerate(headers)}
    valid_records: list[dict[str, Any]] = []
    parsing_errors: list[ParsingErrorDetail] = []
    invalid_lines: list[int] = []
    complete_count = 0
    partial_count = 0
    total_records = 0

    for row_idx, row in enumerate(raw_rows[1:], start=2):
        if not row or all(not cell.strip() for cell in row):
            continue

        total_records += 1
        raw_preview = delimiter.join(row)[:200]

        if len(row) > len(headers):
            invalid_lines.append(row_idx)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=row_idx,
                    record_number=total_records,
                    reason=(
                        f"CSV column count mismatch: expected {len(headers)}, "
                        f"got {len(row)}."
                    ),
                    raw_preview=raw_preview,
                )
            )
            continue

        def _get_col(canonical: str) -> str | None:
            col_name = resolved_mapping.get(canonical)
            if not col_name:
                return None
            idx = header_index[col_name]
            if idx >= len(row):
                return None
            return row[idx]

        validated = validate_and_normalize_record(
            {
                "timestamp": _get_col("timestamp"),
                "level": _get_col("level"),
                "source": _get_col("source"),
                "message": _get_col("message"),
            }
        )

        if not validated.is_valid or validated.normalized is None:
            invalid_lines.append(row_idx)
            parsing_errors.append(
                ParsingErrorDetail(
                    line_number=row_idx,
                    record_number=total_records,
                    reason=validated.error or "Invalid CSV log record.",
                    raw_preview=raw_preview,
                )
            )
            continue

        valid_records.append(validated.normalized)
        if validated.is_partial:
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
        "total_lines": len(raw_rows),
        "invalid_lines": invalid_lines,
        "pattern_name": "csv_header_mapping",
        "pattern_description": f"CSV log table (delimiter '{delimiter}')",
        "field_mapping": resolved_mapping,
        "available_fields": headers,
        "custom_regex_used": False,
    }
