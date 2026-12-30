
import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.log import Log
from app.models.ai_analysis import AIAnalysis
from app.ai.root_cause_analyzer import analyze_root_cause
from app.services.log_normalizer import VALID_ENVIRONMENTS, normalize_environment


class InvalidEnvironmentFilterError(ValueError):
    """Raised when an AI analysis environment filter contains invalid values."""


def _get_int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, value)


DEFAULT_ANALYSIS_WINDOW_HOURS = _get_int_env(
    "AI_ANALYSIS_WINDOW_HOURS", 24, minimum=0
)
DEFAULT_MAX_CANDIDATE_LOGS = _get_int_env(
    "AI_ANALYSIS_MAX_CANDIDATES", 200, minimum=1
)
DEFAULT_MAX_LOGS = _get_int_env(
    "AI_ANALYSIS_MAX_LOGS", 10, minimum=1
)
DEFAULT_MAX_HIGH_PRIORITY_LOGS = _get_int_env(
    "AI_ANALYSIS_MAX_HIGH_PRIORITY", 7, minimum=0
)


def parse_environment_filter(raw: str | list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """
    Parse and validate an environment filter specification.

    - None / empty defaults to ('production', 'unknown') so known
      development/testing logs are excluded by default while existing
      historical logs (classified as 'unknown') remain analyzable.
    - 'all' includes all four valid environments explicitly.
    """
    if raw is None:
        return ("production", "unknown")

    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return ("production", "unknown")
        if stripped.lower() == "all":
            return VALID_ENVIRONMENTS
        tokens = [part.strip() for part in stripped.split(",") if part.strip()]
    else:
        tokens = [str(part).strip() for part in raw if str(part).strip()]

    if not tokens:
        return ("production", "unknown")

    resolved: list[str] = []
    for token in tokens:
        if token.lower() == "all":
            return VALID_ENVIRONMENTS
        normalized, error = normalize_environment(token)
        if error:
            raise InvalidEnvironmentFilterError(error)
        if normalized not in resolved:
            resolved.append(normalized)

    return tuple(resolved)


DEFAULT_ANALYSIS_ENVIRONMENTS: tuple[str, ...] = parse_environment_filter(
    os.getenv("AI_ANALYSIS_ENVIRONMENTS")
)

_LOG_ID_REF_RE = re.compile(r"\[?\bLog\s*#\s*(\d+)\b\]?", re.IGNORECASE)

_LEVEL_ALIASES = {
    "FATAL": "CRITICAL",
    "CRIT": "CRITICAL",
    "ERR": "ERROR",
    "WARN": "WARNING",
}

_HIGH_PRIORITY_RANK = {
    "CRITICAL": 0,
    "ERROR": 1,
}

_CONTEXT_RANK = {
    "WARNING": 0,
    "INFO": 1,
    "DEBUG": 2,
    "TRACE": 3,
}


def _normalize_level(level: str | None) -> str:
    raw = str(level or "").strip().upper()
    if not raw:
        return "UNKNOWN"
    return _LEVEL_ALIASES.get(raw, raw)


def _effective_timestamp(log: Log) -> datetime | None:
    ts = log.timestamp if log.timestamp is not None else log.created_at
    if ts is None:
        return None
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _normalize_log_environment(log: Log) -> str:
    raw = getattr(log, "environment", None)
    normalized, error = normalize_environment(raw)
    if error:
        return "unknown"
    return normalized


def normalize_log_for_dedup(log: Log) -> tuple[str, str, str, str | None, str]:
    """
    Return a canonical in-memory key for collapsing exact repeated log
    submissions. Includes the normalized timestamp and environment so
    identical messages at different timestamps or in different environments
    remain separate.
    """
    level = _normalize_level(log.level)
    source = str(log.source or "").strip().lower()
    message = re.sub(r"\s+", " ", str(log.message or "").strip().lower())
    eff_ts = _effective_timestamp(log)
    timestamp_key = eff_ts.isoformat() if eff_ts is not None else None
    environment = _normalize_log_environment(log)
    return (level, source, message, timestamp_key, environment)


def deduplicate_logs(logs: list[Log]) -> list[dict]:
    """
    Collapse exact duplicate log rows in memory without mutating the database.

    Identical messages with different timestamps or different environments
    remain separate entries.
    """
    groups: dict[tuple[str, str, str, str | None, str], dict] = {}

    for log in logs:
        key = normalize_log_for_dedup(log)
        eff_ts = _effective_timestamp(log)
        normalized_level = key[0]
        environment = key[4]

        existing = groups.get(key)
        if existing is None:
            groups[key] = {
                "log_id": log.id,
                "timestamp": eff_ts.isoformat() if eff_ts else None,
                "level": normalized_level,
                "source": log.source or "Unknown",
                "message": log.message,
                "environment": environment,
                "occurrence_count": 1,
                "first_seen": eff_ts,
                "last_seen": eff_ts,
                "duplicate_log_ids": [log.id],
            }
            continue

        existing["occurrence_count"] += 1
        if len(existing["duplicate_log_ids"]) < 20:
            existing["duplicate_log_ids"].append(log.id)

        if log.id > existing["log_id"]:
            existing["log_id"] = log.id

    return list(groups.values())


def _sort_key_recency(entry: dict) -> tuple[float, int]:
    last_seen = entry.get("last_seen")
    ts_score = last_seen.timestamp() if isinstance(last_seen, datetime) else float("-inf")
    return (ts_score, entry["log_id"])


def select_logs_for_analysis(
    logs: list[Log],
    max_logs: int = DEFAULT_MAX_LOGS,
    max_high_priority: int = DEFAULT_MAX_HIGH_PRIORITY_LOGS,
) -> tuple[list[dict], dict]:
    """
    Deduplicate candidate logs, prioritize CRITICAL/ERROR entries while
    retaining WARNING/INFO context, and return selected entries ordered
    chronologically for root-cause analysis.
    """
    deduped = deduplicate_logs(logs)
    max_total = max(1, max_logs)
    high_quota = max(0, min(max_high_priority, max_total))
    context_quota = max_total - high_quota

    high_priority = [
        item for item in deduped if item["level"] in _HIGH_PRIORITY_RANK
    ]
    context = [
        item for item in deduped if item["level"] not in _HIGH_PRIORITY_RANK
    ]

    high_priority.sort(
        key=lambda item: (
            _HIGH_PRIORITY_RANK[item["level"]],
            -_sort_key_recency(item)[0],
            -_sort_key_recency(item)[1],
        )
    )
    context.sort(
        key=lambda item: (
            _CONTEXT_RANK.get(item["level"], 4),
            -_sort_key_recency(item)[0],
            -_sort_key_recency(item)[1],
        )
    )

    selected_high = high_priority[:high_quota]
    selected_context = context[:context_quota]

    remaining = max_total - (len(selected_high) + len(selected_context))
    if remaining > 0 and len(high_priority) > len(selected_high):
        extra_high = high_priority[len(selected_high) : len(selected_high) + remaining]
        selected_high.extend(extra_high)
        remaining -= len(extra_high)

    if remaining > 0 and len(context) > len(selected_context):
        extra_context = context[
            len(selected_context) : len(selected_context) + remaining
        ]
        selected_context.extend(extra_context)

    selected = selected_high + selected_context
    selected.sort(key=lambda item: _sort_key_recency(item))

    stats = {
        "candidate_count": len(logs),
        "deduplicated_count": len(deduped),
        "duplicates_collapsed": len(logs) - len(deduped),
        "selected_count": len(selected),
    }
    return selected, stats


def build_evidence_logs(selected_entries: list[dict]) -> list[dict]:
    """Build deterministic evidence records backed by real database Log IDs."""
    return [
        {
            "log_id": entry["log_id"],
            "timestamp": entry["timestamp"],
            "level": entry["level"],
            "source": entry["source"],
            "message": entry["message"],
            "environment": entry["environment"],
            "occurrence_count": entry["occurrence_count"],
        }
        for entry in selected_entries
    ]


def sanitize_ai_evidence_references(
    ai_evidence_text: str | None,
    valid_log_ids: set[int],
) -> tuple[str | None, list[int]]:
    """
    Remove fabricated or out-of-scope [Log #<id>] citations from Ollama's
    evidence text so only verified database Log IDs appear as evidence.
    """
    if not ai_evidence_text:
        return None, []

    removed_ids: set[int] = set()

    def _replace(match: re.Match[str]) -> str:
        cited_id = int(match.group(1))
        if cited_id in valid_log_ids:
            return match.group(0)
        removed_ids.add(cited_id)
        return "[unverified log reference removed]"

    sanitized = _LOG_ID_REF_RE.sub(_replace, ai_evidence_text).strip()
    return sanitized or None, sorted(removed_ids)


def format_evidence_with_log_ids(
    evidence_logs: list[dict],
    ai_evidence_text: str | None,
) -> tuple[str | None, list[int]]:
    """
    Combine verified database Log ID references with sanitized Ollama
    supporting evidence text so fabricated IDs never appear as verified
    database evidence.
    """
    valid_ids = {item["log_id"] for item in evidence_logs}
    sanitized_ai_text, removed_ids = sanitize_ai_evidence_references(
        ai_evidence_text,
        valid_ids,
    )

    ref_lines = []
    for item in evidence_logs:
        count_tag = (
            f" | x{item['occurrence_count']}"
            if item["occurrence_count"] > 1
            else ""
        )
        ts_tag = f" | {item['timestamp']}" if item["timestamp"] else ""
        env_tag = f" | {item['environment']}"
        msg_preview = str(item["message"])[:300]
        ref_lines.append(
            f"- [Log #{item['log_id']}{count_tag}{ts_tag}{env_tag}] "
            f"{item['level']} | {item['source']}: {msg_preview}"
        )

    parts = []
    if ref_lines:
        parts.append("Verified Database Log References:\n" + "\n".join(ref_lines))
    if sanitized_ai_text:
        parts.append(
            "AI Evidence Summary (cross-checked against selected Log IDs):\n"
            + sanitized_ai_text
        )

    return ("\n\n".join(parts) or None), removed_ids


def extract_sections(text: str) -> dict:
    """Extract AI report sections using their heading names."""

    headings = [
        "Incident Summary",
        "Possible Root Causes",
        "Supporting Log Evidence",
        "Recommended Troubleshooting Steps",
        "Prevention Recommendations",
    ]

    pattern = re.compile(
        r"(?im)^\s*(?:\d+\.\s*)?\**\s*("
        + "|".join(re.escape(h) for h in headings)
        + r")\s*\**\s*:?\s*$"
    )

    matches = list(pattern.finditer(text))
    sections = {}

    for index, match in enumerate(matches):
        start = match.end()

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        sections[match.group(1)] = text[start:end].strip()

    return sections


def generate_and_save_analysis(
    db: Session,
    application_id: int,
    window_hours: int | None = None,
    max_logs: int | None = None,
    environments: str | list[str] | tuple[str, ...] | None = None,
    return_metadata: bool = False,
):
    """Generate AI root-cause analysis and save it to PostgreSQL."""

    application = (
        db.query(Application)
        .filter(Application.id == application_id)
        .first()
    )

    if not application:
        raise ValueError("Application not found")

    resolved_window_hours = (
        DEFAULT_ANALYSIS_WINDOW_HOURS
        if window_hours is None
        else max(0, window_hours)
    )
    resolved_max_logs = (
        DEFAULT_MAX_LOGS if max_logs is None else max(1, max_logs)
    )
    resolved_environments = (
        DEFAULT_ANALYSIS_ENVIRONMENTS
        if environments is None
        else parse_environment_filter(environments)
    )

    effective_ts = func.coalesce(Log.timestamp, Log.created_at)
    query = (
        db.query(Log)
        .filter(Log.application_id == application_id)
        .filter(Log.environment.in_(resolved_environments))
    )

    if resolved_window_hours > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(
            hours=resolved_window_hours
        )
        query = query.filter(effective_ts >= cutoff)

    logs = (
        query.order_by(effective_ts.desc(), Log.id.desc())
        .limit(DEFAULT_MAX_CANDIDATE_LOGS)
        .all()
    )

    if not logs:
        env_label = ", ".join(resolved_environments)
        if resolved_window_hours > 0:
            raise ValueError(
                f"No logs found for this application in the last "
                f"{resolved_window_hours} hours for environments: {env_label}"
            )
        raise ValueError(
            f"No logs found for this application for environments: {env_label}"
        )

    selected_entries, stats = select_logs_for_analysis(
        logs=logs,
        max_logs=resolved_max_logs,
        max_high_priority=DEFAULT_MAX_HIGH_PRIORITY_LOGS,
    )
    evidence_logs = build_evidence_logs(selected_entries)

    ai_result = analyze_root_cause(
        evidence_logs,
        max_logs=resolved_max_logs,
    )

    if not ai_result["success"]:
        raise RuntimeError(ai_result["error"])

    full_analysis = ai_result["analysis"]

    sections = extract_sections(full_analysis)

    possible_cause = sections.get("Possible Root Causes")

    ai_evidence = sections.get("Supporting Log Evidence")
    evidence, removed_ai_log_ids = format_evidence_with_log_ids(
        evidence_logs, ai_evidence
    )

    troubleshooting = sections.get(
        "Recommended Troubleshooting Steps"
    )

    prevention = sections.get("Prevention Recommendations")

    recommendation_parts = [
        part
        for part in [troubleshooting, prevention]
        if part
    ]

    recommendation = "\n\n".join(recommendation_parts) or None

    if not possible_cause:
        possible_cause = full_analysis

    new_analysis = AIAnalysis(
        application_id=application_id,
        possible_cause=possible_cause,
        evidence=evidence,
        recommendation=recommendation,
        model_name=ai_result.get("model"),
    )

    try:
        db.add(new_analysis)
        db.commit()
        db.refresh(new_analysis)

    except Exception:
        db.rollback()
        raise

    if return_metadata:
        selection_metadata = {
            "window_hours": resolved_window_hours,
            "environments_included": list(resolved_environments),
            "unknown_logs_included": "unknown" in resolved_environments,
            "unverified_ai_log_ids_removed": removed_ai_log_ids,
            **stats,
        }
        return new_analysis, evidence_logs, selection_metadata

    return new_analysis
