import re
from datetime import datetime, timezone
from typing import Any

from app.services.parser_exceptions import AmbiguousMappingError

CANONICAL_FIELDS: tuple[str, ...] = ("timestamp", "level", "source", "message")

VALID_ENVIRONMENTS: tuple[str, ...] = (
    "production",
    "development",
    "testing",
    "unknown",
)

ENVIRONMENT_ALIASES: dict[str, str] = {
    "production": "production",
    "prod": "production",
    "development": "development",
    "dev": "development",
    "testing": "testing",
    "test": "testing",
    "unknown": "unknown",
}

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": (
        "timestamp",
        "time",
        "datetime",
        "date",
        "ts",
        "@timestamp",
        "created_at",
        "logged_at",
        "event_time",
        "occurred_at",
    ),
    "level": (
        "level",
        "severity",
        "log_level",
        "loglevel",
        "lvl",
        "priority",
    ),
    "source": (
        "source",
        "module",
        "service",
        "logger",
        "logger_name",
        "component",
        "file",
        "filename",
        "app",
        "application",
        "origin",
    ),
    "message": (
        "message",
        "msg",
        "description",
        "event",
        "log_message",
        "text",
        "body",
        "details",
        "detail",
        "summary",
    ),
}

LEVEL_NORMALIZATION_MAP: dict[str, str] = {
    "TRACE": "TRACE",
    "DEBUG": "DEBUG",
    "DBG": "DEBUG",
    "INFO": "INFO",
    "INFORMATION": "INFO",
    "NOTICE": "INFO",
    "WARN": "WARNING",
    "WARNING": "WARNING",
    "ERR": "ERROR",
    "ERROR": "ERROR",
    "CRIT": "CRITICAL",
    "CRITICAL": "CRITICAL",
    "FATAL": "CRITICAL",
    "SEVERE": "CRITICAL",
    "ALERT": "CRITICAL",
    "EMERG": "CRITICAL",
    "EMERGENCY": "CRITICAL",
}

_FRACTION_RE = re.compile(r"([.,])(\d+)")
_TZ_OFFSET_RE = re.compile(r"([+-]\d{2})(\d{2})$")

_STRPTIME_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S.%f",
    "%d/%b/%Y:%H:%M:%S %z",
    "%d/%b/%Y:%H:%M:%S",
    "%Y-%m-%d",
)


def normalize_key_name(name: str) -> str:
    """Normalize a column or JSON key for alias comparison."""
    cleaned = name.lstrip("\ufeff").strip().lower()
    return re.sub(r"[\s\-]+", "_", cleaned)


def _normalize_timestamp_string(raw: str) -> str:
    text = raw.lstrip("\ufeff").strip()

    # Convert comma fractional separator (e.g., Python logging 15:30:00,123) to '.'
    def _trim_fraction(match: re.Match[str]) -> str:
        digits = match.group(2)[:6]
        return f".{digits}"

    text = _FRACTION_RE.sub(_trim_fraction, text, count=1)

    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    else:
        text = _TZ_OFFSET_RE.sub(r"\1:\2", text)

    return text


def normalize_timestamp(raw_value: Any) -> tuple[datetime | None, str | None]:
    """
    Parse and normalize a timestamp value into a datetime object.

    Returns (datetime_or_none, error_message_or_none).
    Missing/empty values return (None, None) without inventing timestamps.
    """
    if raw_value is None:
        return None, None

    if isinstance(raw_value, bool):
        return None, f"Invalid timestamp value: '{raw_value}'."

    if isinstance(raw_value, datetime):
        return raw_value, None

    if isinstance(raw_value, (int, float)):
        # Support Unix epoch timestamps in seconds or milliseconds
        if 1_000_000_000 <= raw_value <= 10_000_000_000:
            return datetime.fromtimestamp(raw_value, tz=timezone.utc), None
        if 1_000_000_000_000 <= raw_value <= 10_000_000_000_000:
            return datetime.fromtimestamp(raw_value / 1000.0, tz=timezone.utc), None
        return None, f"Invalid numeric timestamp: '{raw_value}'."

    if not isinstance(raw_value, str):
        return None, f"Unsupported timestamp type: {type(raw_value).__name__}."

    cleaned = raw_value.lstrip("\ufeff").strip()
    if not cleaned or cleaned in {"-", "null", "None", "N/A"}:
        return None, None

    iso_candidate = _normalize_timestamp_string(cleaned)
    if len(iso_candidate) > 10:
        try:
            return datetime.fromisoformat(iso_candidate), None
        except ValueError:
            pass

    for fmt in _STRPTIME_FORMATS:
        try:
            return datetime.strptime(iso_candidate, fmt), None
        except ValueError:
            continue

    return None, f"Invalid timestamp format: '{cleaned}'."


def normalize_level(raw_value: Any) -> tuple[str | None, str | None]:
    """
    Normalize severity/level strings (e.g., WARN -> WARNING, FATAL -> CRITICAL).

    Returns (normalized_level_or_none, error_message_or_none).
    """
    if raw_value is None:
        return None, None

    if not isinstance(raw_value, str):
        return None, f"Invalid log level type: {type(raw_value).__name__}."

    cleaned = raw_value.strip().strip("[]()").upper()
    if not cleaned or cleaned in {"-", "NULL", "NONE", "N/A"}:
        return None, None

    normalized = LEVEL_NORMALIZATION_MAP.get(cleaned)
    if normalized is None:
        return None, f"Unsupported log level: '{raw_value.strip()}'."

    return normalized, None


def normalize_source(raw_value: Any) -> tuple[str | None, str | None]:
    """Normalize optional source/module/service identifier."""
    if raw_value is None:
        return None, None

    if isinstance(raw_value, (dict, list)):
        return None, "Log source must be a scalar string value."

    cleaned = str(raw_value).strip()
    if not cleaned or cleaned in {"-", "null", "None", "N/A"}:
        return None, None

    if "\x00" in cleaned:
        return None, "Log source contains invalid NUL bytes."

    if len(cleaned) > 255:
        return None, "Log source exceeds maximum length of 255 characters."

    return cleaned, None


def normalize_message(raw_value: Any) -> tuple[str | None, str | None]:
    """Normalize required log message text."""
    if raw_value is None:
        return None, "Missing log message."

    if isinstance(raw_value, (dict, list)):
        return None, "Log message must be a scalar string value."

    cleaned = str(raw_value).strip()
    if not cleaned:
        return None, "Log message is empty."

    if "\x00" in cleaned:
        return None, "Log message contains invalid NUL bytes."

    return cleaned, None


def normalize_environment(raw_value: Any) -> tuple[str, str | None]:
    """
    Validate and normalize an explicit log environment value.

    Missing or empty values always return 'unknown' and are never inferred
    from filenames, sources, or message keywords.
    """
    if raw_value is None:
        return "unknown", None

    if not isinstance(raw_value, str):
        return (
            "unknown",
            f"Invalid environment type: {type(raw_value).__name__}.",
        )

    cleaned = raw_value.strip().lower()
    if not cleaned or cleaned in {"-", "null", "none", "n/a"}:
        return "unknown", None

    normalized = ENVIRONMENT_ALIASES.get(cleaned)
    if normalized is None:
        allowed = ", ".join(VALID_ENVIRONMENTS)
        return (
            "unknown",
            f"Unsupported environment: '{raw_value.strip()}'. "
            f"Allowed values: {allowed}.",
        )

    return normalized, None


def resolve_field_mapping(
    available_keys: list[str],
    explicit_mapping: dict[str, str] | None = None,
    *,
    strict_available_keys: bool = True,
) -> dict[str, str]:
    """
    Resolve canonical fields (timestamp, level, source, message) to concrete keys.

    Raises AmbiguousMappingError when automatic detection conflicts or cannot
    identify a message field, or when an explicit mapping references missing keys.
    """
    cleaned_keys = [k for k in available_keys if isinstance(k, str) and k.strip()]
    key_lookup_lower = {k.strip().lower(): k for k in cleaned_keys}

    if explicit_mapping:
        resolved: dict[str, str] = {}
        missing_mapped: list[str] = []

        for canonical in CANONICAL_FIELDS:
            target = explicit_mapping.get(canonical)
            if not target:
                continue
            target_stripped = target.strip()
            if target_stripped in cleaned_keys:
                resolved[canonical] = target_stripped
            elif target_stripped.lower() in key_lookup_lower:
                resolved[canonical] = key_lookup_lower[target_stripped.lower()]
            elif not strict_available_keys:
                # Allow nested dot-paths or sparse keys in JSON/JSONL
                resolved[canonical] = target_stripped
            else:
                missing_mapped.append(f"{canonical} -> '{target_stripped}'")

        if missing_mapped:
            raise AmbiguousMappingError(
                "Mapped fields were not found in file headers: "
                + ", ".join(missing_mapped)
                + f". Available fields: {cleaned_keys}.",
                available_fields=cleaned_keys,
            )

        if "message" not in resolved:
            raise AmbiguousMappingError(
                "Custom field mapping must include a 'message' field mapping.",
                available_fields=cleaned_keys,
            )

        return resolved

    # Automatic alias resolution
    resolved = {}
    for canonical, aliases in FIELD_ALIASES.items():
        exact_matches = [k for k in cleaned_keys if normalize_key_name(k) == canonical]
        if len(exact_matches) == 1:
            resolved[canonical] = exact_matches[0]
            continue
        if len(exact_matches) > 1:
            raise AmbiguousMappingError(
                f"Ambiguous columns for '{canonical}': {exact_matches}. "
                "Provide a custom field_mapping to disambiguate.",
                available_fields=cleaned_keys,
            )

        alias_matches = [
            k for k in cleaned_keys if normalize_key_name(k) in aliases
        ]
        if len(alias_matches) == 1:
            resolved[canonical] = alias_matches[0]
        elif len(alias_matches) > 1:
            raise AmbiguousMappingError(
                f"Multiple candidate fields {alias_matches} match '{canonical}'. "
                "Provide a custom field_mapping to disambiguate.",
                available_fields=cleaned_keys,
            )

    if "message" not in resolved:
        raise AmbiguousMappingError(
            "Could not automatically detect a 'message' field from available fields "
            f"{cleaned_keys}. Provide a custom field_mapping.",
            available_fields=cleaned_keys,
        )

    return resolved
