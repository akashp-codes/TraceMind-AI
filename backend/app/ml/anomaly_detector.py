
from datetime import datetime, timezone

import numpy as np
from sklearn.ensemble import IsolationForest


def detect_anomalies(logs: list[dict]) -> list[dict]:
    """
    Identify CRITICAL logs without incorrectly flagging
    normal INFO and WARNING messages.
    """

    anomalies = []
    detected_at = datetime.now(timezone.utc)

    for index, log in enumerate(logs):
        level = str(log.get("level") or "").upper()

        if level == "CRITICAL":
            anomalies.append({
                "log_index": index,
                "log": log,
                "reason": "Unusual log severity detected",
                "anomaly_score": 1.0,
                "detected_at": detected_at,
            })

    return anomalies


def detect_log_volume_anomalies(
    logs: list[dict],
) -> list[dict]:
    """Detect unusual increases in log volume per minute."""

    minute_counts = {}

    for log in logs:
        timestamp = log.get("timestamp")

        if isinstance(timestamp, str):
            try:
                timestamp = datetime.fromisoformat(
                    timestamp.replace("Z", "+00:00")
                )
            except ValueError:
                continue

        if not isinstance(timestamp, datetime):
            continue

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)

        minute = timestamp.astimezone(timezone.utc).replace(
            second=0,
            microsecond=0,
        )

        if minute not in minute_counts:
            minute_counts[minute] = {
                "total": 0,
                "errors": 0,
                "critical": 0,
            }

        minute_counts[minute]["total"] += 1

        level = str(log.get("level") or "INFO").upper()

        if level in ("ERROR", "CRITICAL"):
            minute_counts[minute]["errors"] += 1

        if level == "CRITICAL":
            minute_counts[minute]["critical"] += 1

    if len(minute_counts) < 5:
        return []

    minutes = sorted(minute_counts)

    features = []

    for minute in minutes:
        counts = minute_counts[minute]

        features.append([
            counts["total"],
            counts["errors"],
            counts["critical"],
        ])

    data = np.array(features, dtype=float)

    if np.all(data == data[0]):
        return []

    model = IsolationForest(
        n_estimators=100,
        contamination=0.1,
        random_state=42,
    )

    predictions = model.fit_predict(data)
    decision_scores = model.decision_function(data)

    anomalies = []
    detected_at = datetime.now(timezone.utc)

    for index, prediction in enumerate(predictions):
        if prediction == -1:
            counts = minute_counts[minutes[index]]

            anomalies.append({
                "minute": minutes[index],
                "total_logs": counts["total"],
                "error_logs": counts["errors"],
                "critical_logs": counts["critical"],
                "reason": "Unusual log volume detected",
                "anomaly_score": float(-decision_scores[index]),
                "detected_at": detected_at,
            })

    return anomalies
