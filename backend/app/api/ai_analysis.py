
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, get_owned_application
from app.db.dependencies import get_db
from app.models.ai_analysis import AIAnalysis
from app.models.user import User
from app.services.ai_analysis_service import (
    InvalidEnvironmentFilterError,
    generate_and_save_analysis,
)

router = APIRouter(
    prefix="/api/ai-analysis",
    tags=["AI Analysis"],
)


@router.get("/{application_id}")
def list_application_analyses(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return saved AI analyses for an owned application, newest first."""
    get_owned_application(db, application_id, current_user.id)

    analyses = (
        db.query(AIAnalysis)
        .filter(AIAnalysis.application_id == application_id)
        .order_by(AIAnalysis.created_at.desc(), AIAnalysis.id.desc())
        .limit(20)
        .all()
    )

    return [
        {
            "id": item.id,
            "application_id": item.application_id,
            "possible_cause": item.possible_cause,
            "evidence": item.evidence,
            "recommendation": item.recommendation,
            "model_name": item.model_name,
            "created_at": item.created_at,
        }
        for item in analyses
    ]


@router.post("/{application_id}/analyze")
def analyze_application(
    application_id: int,
    window_hours: int | None = Query(
        default=None,
        ge=0,
        le=8760,
        description="Recent log time window in hours (0 disables cutoff).",
    ),
    environments: str | None = Query(
        default=None,
        description=(
            "Comma-separated environments to include "
            "(production,development,testing,unknown) or 'all'. "
            "Defaults to production,unknown so known dev/testing logs are "
            "excluded while historical 'unknown' logs remain included."
        ),
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_owned_application(db, application_id, current_user.id)

    try:
        analysis, evidence_logs, selection_metadata = (
            generate_and_save_analysis(
                db=db,
                application_id=application_id,
                window_hours=window_hours,
                environments=environments,
                return_metadata=True,
            )
        )

        return {
            "message": "AI analysis generated successfully",
            "id": analysis.id,
            "application_id": analysis.application_id,
            "possible_cause": analysis.possible_cause,
            "evidence": analysis.evidence,
            "recommendation": analysis.recommendation,
            "model_name": analysis.model_name,
            "created_at": analysis.created_at,
            "supporting_log_ids": [item["log_id"] for item in evidence_logs],
            "evidence_logs": evidence_logs,
            "selection_metadata": selection_metadata,
        }

    except InvalidEnvironmentFilterError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Failed to generate AI analysis",
        )
