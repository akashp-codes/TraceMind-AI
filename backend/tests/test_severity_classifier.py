
import pytest

from app.services.severity_classifier import classify_severity


def test_classify_database_failure():
    result = classify_severity("Database connection failed")

    assert result["severity"] == "ERROR"
    assert result["source"] == "rule_based"


def test_classify_memory_warning():
    result = classify_severity("Memory usage is high")

    assert result["severity"] == "WARNING"


def test_classify_application_started():
    result = classify_severity("Application started")

    assert result["severity"] == "INFO"


def test_preserve_existing_severity():
    result = classify_severity(
        "Database response is slow",
        "WARNING"
    )

    assert result["severity"] == "WARNING"
    assert result["source"] == "provided"


def test_unknown_message():
    result = classify_severity("Unknown event")

    assert result["severity"] == "UNKNOWN"


def test_empty_message():
    result = classify_severity("")

    assert result["severity"] == "UNKNOWN"


def test_unsupported_existing_level():
    result = classify_severity(
        "Application started",
        "INVALID"
    )

    assert result["severity"] == "UNKNOWN"


@pytest.mark.parametrize(
    "level",
    ["TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
)
def test_preserve_all_valid_levels(level):
    result = classify_severity("Sample message", level)

    assert result["severity"] == level
    assert result["source"] == "provided"

