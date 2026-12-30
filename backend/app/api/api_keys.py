
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.db.dependencies import get_db
from app.models.user import User
from app.api.auth import get_current_user, get_owned_application
from app.services.api_key_service import (
    revoke_application_api_key,
    rotate_application_api_key,
)


router = APIRouter(
    prefix="/api/applications",
    tags=["Application API Keys"]
)


@router.post("/{application_id}/api-key/regenerate")
def regenerate_api_key(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify the application exists and belongs to the logged-in user.
    get_owned_application(db, application_id, current_user.id)

    try:
        new_api_key = rotate_application_api_key(
            db,
            application_id
        )

        return {
            "message": "API key regenerated successfully.",
            "application_id": application_id,
            "api_key": new_api_key
        }

    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to regenerate API key."
        ) from error


@router.post("/{application_id}/api-key/revoke")
def revoke_api_key(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify the application exists and belongs to the logged-in user.
    get_owned_application(db, application_id, current_user.id)

    try:
        revoked = revoke_application_api_key(db, application_id)
        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="API key not found for this application."
            )

        return {
            "message": "API key revoked successfully.",
            "application_id": application_id,
        }

    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to revoke API key."
        ) from error
