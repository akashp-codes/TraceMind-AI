
import hashlib
import hmac
import secrets

from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models.application_api_key import ApplicationAPIKey


def generate_api_key() -> str:
    return "tm_live_" + secrets.token_urlsafe(32)


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def create_application_api_key(
    db: Session,
    application_id: int
) -> str:

    raw_api_key = generate_api_key()

    api_key_record = ApplicationAPIKey(
        application_id=application_id,
        key_hash=hash_api_key(raw_api_key),
        is_active=True
    )

    db.add(api_key_record)
    db.flush()

    return raw_api_key


def rotate_application_api_key(
    db: Session,
    application_id: int
) -> str:
    """Replace an application's existing API key, or create one for legacy apps."""

    raw_api_key = generate_api_key()
    new_hash = hash_api_key(raw_api_key)

    api_key_record = (
        db.query(ApplicationAPIKey)
        .filter(
            ApplicationAPIKey.application_id == application_id
        )
        .first()
    )

    if not api_key_record:
        api_key_record = ApplicationAPIKey(
            application_id=application_id,
            key_hash=new_hash,
            is_active=True,
            revoked_at=None,
        )
        db.add(api_key_record)
    else:
        api_key_record.key_hash = new_hash
        api_key_record.is_active = True
        api_key_record.revoked_at = None

    db.commit()

    return raw_api_key


def revoke_application_api_key(
    db: Session,
    application_id: int
) -> bool:
    """Revoke an application's active API key."""

    api_key_record = (
        db.query(ApplicationAPIKey)
        .filter(
            ApplicationAPIKey.application_id == application_id
        )
        .first()
    )

    if not api_key_record:
        return False

    api_key_record.is_active = False
    api_key_record.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return True


def verify_application_api_key(
    db: Session,
    raw_api_key: str
):
    if not raw_api_key or not raw_api_key.strip():
        return None

    hashed_key = hash_api_key(raw_api_key.strip())

    record = (
        db.query(ApplicationAPIKey)
        .filter(
            ApplicationAPIKey.key_hash == hashed_key,
            ApplicationAPIKey.is_active.is_(True),
            ApplicationAPIKey.revoked_at.is_(None),
        )
        .first()
    )

    if not record or not hmac.compare_digest(record.key_hash, hashed_key):
        return None

    return record
