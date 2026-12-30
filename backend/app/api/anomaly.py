
from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, get_owned_application
from app.db.dependencies import get_db
from app.models.anomaly_result import AnomalyResult
from app.models.user import User
from app.services.anomaly_service import run_anomaly_detection
from app.websocket.manager import manager


router = APIRouter(
    prefix="/api/anomalies",
    tags=["Anomalies"],
)


@router.get("/{application_id}")
def list_application_anomalies(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return previously detected anomalies for an owned application."""
    get_owned_application(db, application_id, current_user.id)

    results = (
        db.query(AnomalyResult)
        .filter(AnomalyResult.application_id == application_id)
        .order_by(AnomalyResult.detected_at.desc(), AnomalyResult.id.desc())
        .all()
    )

    anomalies = [
        {
            "id": result.id,
            "anomaly_score": result.anomaly_score,
            "severity": result.severity,
            "description": result.description,
            "detected_at": result.detected_at,
        }
        for result in results
    ]

    return {
        "application_id": application_id,
        "total_anomalies": len(anomalies),
        "anomalies": anomalies,
    }


@router.post("/{application_id}/detect")
async def detect_application_anomalies(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run anomaly detection and broadcast results through WebSocket."""
    get_owned_application(db, application_id, current_user.id)

    try:
        results = run_anomaly_detection(
            db=db,
            application_id=application_id,
        )

        anomalies = [
            {
                "id": result.id,
                "anomaly_score": result.anomaly_score,
                "severity": result.severity,
                "description": result.description,
                "detected_at": result.detected_at,
            }
            for result in results
        ]

        response = {
            "application_id": application_id,
            "total_anomalies": len(anomalies),
            "anomalies": anomalies,
        }

        # Broadcast anomaly results to connected dashboards
        if anomalies:
            await manager.broadcast(
                application_id,
                jsonable_encoder({
                    "type": "anomaly_detected",
                    **response,
                }),
            )

        return response

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Anomaly detection failed.",
        ) from exc
