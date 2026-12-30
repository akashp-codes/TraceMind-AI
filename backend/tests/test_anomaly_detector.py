
from datetime import datetime, timedelta, timezone

from app.ml.anomaly_detector import (
    detect_anomalies,
    detect_log_volume_anomalies,
)


def test_returns_empty_for_less_than_five_logs():
    logs = [
        {"level": "INFO"},
        {"level": "ERROR"},
        {"level": "WARNING"},
    ]

    result = detect_anomalies(logs)

    assert result == []


def test_detects_unusual_severity():
    logs = [
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "INFO"},
        {"level": "CRITICAL"},
    ]

    result = detect_anomalies(logs)

    assert len(result) >= 1
    assert all(
        item["reason"] == "Unusual log severity detected"
        for item in result
    )


def test_detects_unusual_log_volume():
    start_time = datetime(
        2026, 12, 19, 10, 0, tzinfo=timezone.utc
    )

    logs = []

    # Normal activity: 2 INFO logs per minute.
    for minute in range(9):
        for _ in range(2):
            logs.append({
                "timestamp": start_time + timedelta(minutes=minute),
                "level": "INFO",
            })

    # Unusual activity: 20 ERROR logs in one minute.
    for _ in range(20):
        logs.append({
            "timestamp": start_time + timedelta(minutes=9),
            "level": "ERROR",
        })

    result = detect_log_volume_anomalies(logs)

    assert len(result) >= 1
    assert any(
        item["reason"] == "Unusual log volume detected"
        for item in result
    )


def test_returns_empty_for_insufficient_time_windows():
    start_time = datetime(
        2026, 12, 19, 10, 0, tzinfo=timezone.utc
    )

    logs = [
        {
            "timestamp": start_time + timedelta(minutes=minute),
            "level": "INFO",
        }
        for minute in range(3)
    ]

    result = detect_log_volume_anomalies(logs)

    assert result == []
