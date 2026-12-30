
from dataclasses import dataclass
from typing import Any

from app.services.log_normalizer import (
    normalize_level,
    normalize_message,
    normalize_source,
    normalize_timestamp,
)


@dataclass(frozen=True)
class ValidatedLogResult:
    """Validation result for a single extracted log record."""

    is_valid: bool
    is_partial: bool
    normalized: dict[str, Any] | None
    missing_fields: list[str]
    error: str | None = None


def validate_and_normalize_record(
    raw_record: dict[str, Any],
) -> ValidatedLogResult:
    """
    Validate raw extracted fields and produce a normalized DB-ready dict.

    Missing optional fields (timestamp, level, source) are preserved as None
    and flagged via is_partial=True. Malformed values or missing messages
    fail validation.
    """

    message, msg_err = normalize_message(raw_record.get("message"))

    if msg_err:
        return ValidatedLogResult(
            is_valid=False,
            is_partial=False,
            normalized=None,
            missing_fields=[],
            error=msg_err,
        )

    timestamp, ts_err = normalize_timestamp(raw_record.get("timestamp"))

    if ts_err:
        return ValidatedLogResult(
            is_valid=False,
            is_partial=False,
            normalized=None,
            missing_fields=[],
            error=ts_err,
        )

    level, lvl_err = normalize_level(raw_record.get("level"))

    if lvl_err:
        return ValidatedLogResult(
            is_valid=False,
            is_partial=False,
            normalized=None,
            missing_fields=[],
            error=lvl_err,
        )

    source, src_err = normalize_source(raw_record.get("source"))

    if src_err:
        return ValidatedLogResult(
            is_valid=False,
            is_partial=False,
            normalized=None,
            missing_fields=[],
            error=src_err,
        )

    # Identify each missing field independently.
    missing_fields: list[str] = []

    if timestamp is None:
        missing_fields.append("timestamp")

    if level is None:
        missing_fields.append("level")

    if source is None:
        missing_fields.append("source")

    return ValidatedLogResult(
        is_valid=True,
        is_partial=bool(missing_fields),
        normalized={
            "timestamp": timestamp,
            "level": level,
            "source": source,
            "message": message,
        },
        missing_fields=missing_fields,
        error=None,
    )
