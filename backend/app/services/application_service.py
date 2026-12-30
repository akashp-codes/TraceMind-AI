from sqlalchemy.orm import Session

from app.models.application import Application
from app.schemas.application import ApplicationCreate
from app.services.api_key_service import create_application_api_key


def create_application(
    db: Session,
    application_data: ApplicationCreate,
    user_id: int
):
    new_application = Application(
        name=application_data.name.strip(),
        description=(
            application_data.description.strip()
            if application_data.description
            else None
        ),
        user_id=user_id
    )

    try:
        db.add(new_application)
        db.flush()

        raw_api_key = create_application_api_key(
            db,
            new_application.id
        )

        db.commit()
        db.refresh(new_application)

        new_application.api_key = raw_api_key

        return new_application

    except Exception:
        db.rollback()
        raise


def get_applications(db: Session, user_id: int):
    return (
        db.query(Application)
        .filter(Application.user_id == user_id)
        .order_by(Application.id.desc())
        .all()
    )