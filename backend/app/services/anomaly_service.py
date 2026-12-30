
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.log import Log
from app.models.anomaly_result import AnomalyResult
from app.ml.anomaly_detector import (
    detect_anomalies,
    detect_log_volume_anomalies,
)


def run_anomaly_detection(
    db: Session,
    application_id: int,
):
    """Detect anomalies in an application's stored logs."""

    application = (
        db.query(Application)
        .filter(Application.id == application_id)
        .first()
    )

    if not application:
        raise ValueError("Application not found")

    logs = (
        db.query(Log)
        .filter(Log.application_id == application_id)
        .order_by(Log.timestamp.asc())
        .all()
    )

    log_data = [
        {
            "id": log.id,
            "timestamp": log.timestamp,
            "level": log.level,
            "source": log.source,
            "message": log.message,
        }
        for log in logs
    ]

    severity_anomalies = detect_anomalies(log_data)
    volume_anomalies = detect_log_volume_anomalies(log_data)

    # Replace previous results so this represents the latest run.
    db.query(AnomalyResult).filter(
        AnomalyResult.application_id == application_id
    ).delete(synchronize_session=False)

    results = []

    for anomaly in severity_anomalies:
        log = anomaly["log"]

        result = AnomalyResult(
            application_id=application_id,
            anomaly_score=anomaly["anomaly_score"],
            severity=(
                "CRITICAL"
                if str(log.get("level", "")).upper() == "CRITICAL"
                else "WARNING"
            ),
            description=(
                f'{anomaly["reason"]}. '
                f'Log ID: {log["id"]}. '
                f'Message: {log["message"]}'
            ),
            detected_at=anomaly["detected_at"],
        )

        results.append(result)

    for anomaly in volume_anomalies:
        result = AnomalyResult(
            application_id=application_id,
            anomaly_score=anomaly["anomaly_score"],
            severity=(
                "CRITICAL"
                if anomaly["critical_logs"] > 0
                else "WARNING"
            ),
            description=(
                f'{anomaly["reason"]}. '
                f'Total logs: {anomaly["total_logs"]}, '
                f'Errors: {anomaly["error_logs"]}, '
                f'Critical: {anomaly["critical_logs"]}.'
            ),
            detected_at=anomaly["detected_at"],
        )

        results.append(result)

    db.add_all(results)
    db.commit()

    for result in results:
        db.refresh(result)

    return results
