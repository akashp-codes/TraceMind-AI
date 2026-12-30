
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.db.dependencies import get_db
from app.schemas.external_log import ExternalLogCreate
from app.schemas.log import LogCreate
from app.services.api_key_service import verify_application_api_key
from app.services.log_service import create_log
from app.websocket.manager import manager


router = APIRouter(
    prefix="/api/integrations",
    tags=["External Integrations"]
)


@router.post(
    "/logs/",
    status_code=status.HTTP_201_CREATED
)
async def receive_external_log(
    log_data: ExternalLogCreate,
    x_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db)
):
    # Require a non-empty API key.
    if not x_api_key or not x_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key is required."
        )

    # Verify the API key.
    api_key_record = verify_application_api_key(db, x_api_key.strip())

    if not api_key_record:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive API key."
        )

    try:
        # Get application ID from the verified API key.
        application_id = api_key_record.application_id

        # Build the existing log schema.
        internal_log = LogCreate(
            application_id=application_id,
            timestamp=log_data.timestamp,
            level=log_data.level,
            source=log_data.source,
            message=log_data.message,
            environment=log_data.environment
        )

        # Save log using existing ingestion logic.
        new_log = create_log(db, internal_log)

        # Broadcast to the application's connected dashboard.
        await manager.broadcast(
            application_id,
            jsonable_encoder(new_log)
        )

        return {
            "message": "Log received successfully.",
            "application_id": application_id,
            "log": jsonable_encoder(new_log)
        }

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        )

    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save external log."
        ) from error
