
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.log import Log
from app.schemas.log import LogCreate
from app.services.error_grouping import group_log


def create_log(db: Session, log_data: LogCreate):
    application = (
        db.query(Application)
        .filter(Application.id == log_data.application_id)
        .first()
    )

    if not application:
        raise ValueError("Application not found")

    new_log = Log(
        application_id=log_data.application_id,
        timestamp=log_data.timestamp,
        level=log_data.level.upper() if log_data.level else None,
        source=log_data.source,
        message=log_data.message,
        environment=log_data.environment or "unknown",
    )

    db.add(new_log)
    db.commit()
    db.refresh(new_log)

    # Automatically group ERROR and CRITICAL logs.
    if group_log(db, new_log) is not None:
        db.refresh(new_log)

    return new_log


def get_application_logs(db: Session, application_id: int):
    return (
        db.query(Log)
        .filter(Log.application_id == application_id)
        .order_by(Log.id.desc())
        .all()
    )
