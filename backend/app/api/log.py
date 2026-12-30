
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, get_owned_application
from app.db.dependencies import get_db
from app.models.user import User
from app.schemas.log import LogCreate, LogResponse
from app.services.log_service import create_log, get_application_logs
from app.websocket.manager import manager


router = APIRouter(
    prefix="/api/logs",
    tags=["Logs"]
)


@router.post("/", response_model=LogResponse, status_code=status.HTTP_201_CREATED)
async def create_log_endpoint(
    log_data: LogCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_owned_application(db, log_data.application_id, current_user.id)

    try:
        # Save the log in PostgreSQL
        new_log = create_log(db, log_data)

        # Send the new log to connected dashboards
        await manager.broadcast(
            log_data.application_id,
            jsonable_encoder(new_log)
        )

        return new_log

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        )
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save log."
        ) from error


@router.get("/{application_id}", response_model=list[LogResponse])
def list_application_logs(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_owned_application(db, application_id, current_user.id)

    try:
        return get_application_logs(db, application_id)
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve logs."
        ) from error
