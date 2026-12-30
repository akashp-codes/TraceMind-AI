
from typing import Any


VALID_LEVELS = {
    "TRACE",
    "DEBUG",
    "INFO",
    "WARNING",
    "ERROR",
    "CRITICAL",
}


SEVERITY_RULES = {
    "CRITICAL": [
        "service unavailable",
        "system down",
        "system crash",
        "data loss",
        "fatal",
        "emergency",
        "complete outage",
    ],

    "ERROR": [
        "error",
        "failed",
        "failure",
        "exception",
        "timeout",
        "connection refused",
        "connection failed",
        "unable to",
        "database error",
        "authentication failed",
        "payment failed",
    ],

    "WARNING": [
        "slow",
        "high memory",
        "memory usage is high",
        "high cpu",
        "cpu usage is high",
        "retry",
        "deprecated",
        "approaching limit",
        "resource usage is high",
        "disk space low",
    ],

    "INFO": [
        "started",
        "completed",
        "success",
        "logged in",
        "connected",
        "initialized",
        "request received",
        "shutdown completed",
    ],

    "DEBUG": [
        "debug",
        "debugging",
        "variable value",
        "debug information",
    ],

    "TRACE": [
        "trace",
        "function called",
        "method entered",
    ],
}


def classify_severity(
    message: str,
    existing_level: str | None = None,
) -> dict[str, Any]:
    """
    Classify the severity of an application log.

    Existing valid severity is preserved.
    Missing severity is inferred using keyword-based rules.
    Unknown messages remain unclassified.
    """

    # Step 1: Validate and preserve existing severity.
    if existing_level is not None:
        if not isinstance(existing_level, str):
            return {
                "severity": "UNKNOWN",
                "source": "unclassified",
                "reason": "Existing severity must be a string.",
            }

        level = existing_level.strip().upper()

        if level in VALID_LEVELS:
            return {
                "severity": level,
                "source": "provided",
                "reason": "Existing severity was preserved.",
            }

        if level:
            return {
                "severity": "UNKNOWN",
                "source": "unclassified",
                "reason": f"Unsupported existing severity: {level}.",
            }

    # Step 2: Validate the log message.
    if not isinstance(message, str) or not message.strip():
        return {
            "severity": "UNKNOWN",
            "source": "unclassified",
            "reason": "Log message is empty or invalid.",
        }

    # Step 3: Normalize message for matching.
    text = message.strip().lower()

    # Step 4: Check severity rules.
    for severity, keywords in SEVERITY_RULES.items():

        for keyword in keywords:

            if keyword in text:
                return {
                    "severity": severity,
                    "source": "rule_based",
                    "reason": f"Matched keyword: {keyword}",
                }

    # Step 5: No matching rule found.
    return {
        "severity": "UNKNOWN",
        "source": "unclassified",
        "reason": "No matching severity rule found.",
    }
