from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db.dependencies import get_db
from app.models.user import User
from app.api.auth import get_current_user

from app.schemas.application import (
    ApplicationCreate,
    ApplicationResponse,
    ApplicationCreatedResponse
)

from app.services.application_service import (
    create_application,
    get_applications
)


router = APIRouter(
    prefix="/api/applications",
    tags=["Applications"]
)


@router.post(
    "/",
    response_model=ApplicationCreatedResponse,
    status_code=status.HTTP_201_CREATED
)
def create_application_endpoint(
    application_data: ApplicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        return create_application(
            db,
            application_data,
            current_user.id
        )

    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to create application due to invalid data."
        ) from error

    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create application."
        ) from error


@router.get(
    "/",
    response_model=list[ApplicationResponse]
)
def list_applications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        return get_applications(db, current_user.id)

    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve applications."
        ) from error