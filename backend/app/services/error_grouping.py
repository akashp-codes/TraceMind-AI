
import hashlib
import re

from datetime import datetime

from sqlalchemy.orm import Session
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.models.error_group import ErrorGroup
from app.models.log import Log


GROUPABLE_LEVELS = {"ERROR", "CRITICAL"}
DEFAULT_SIMILARITY_THRESHOLD = 0.75


def normalize_error_message(message: str) -> str:
    """Normalize an error message before comparison."""

    message = message.lower().strip()
    message = re.sub(r"\s+", " ", message)

    return message


def generate_fingerprint(message: str) -> str:
    """Generate a stable fingerprint for a new error group."""

    normalized_message = normalize_error_message(message)

    return hashlib.sha256(
        normalized_message.encode("utf-8")
    ).hexdigest()


def find_similar_error_group(
    db: Session,
    application_id: int,
    message: str,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> ErrorGroup | None:
    """Find an existing error group similar to the incoming message."""

    existing_groups = (
        db.query(ErrorGroup)
        .filter(ErrorGroup.application_id == application_id)
        .all()
    )

    if not existing_groups:
        return None

    messages = [
        group.error_message for group in existing_groups
    ]

    messages.append(message)

    try:
        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            lowercase=True,
            strip_accents="unicode",
        )

        vectors = vectorizer.fit_transform(messages)

    except ValueError:
        return None

    similarities = cosine_similarity(
        vectors[-1],
        vectors[:-1],
    )[0]

    best_index = int(similarities.argmax())
    best_score = float(similarities[best_index])

    if best_score >= similarity_threshold:
        return existing_groups[best_index]

    return None


def group_log(
    db: Session,
    log: Log,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> ErrorGroup | None:
    """
    Assign an ERROR or CRITICAL log to an error group.

    Update an existing group when a sufficiently similar message
    is found. Otherwise, create a new group.
    """

    if (log.level or "").upper() not in GROUPABLE_LEVELS:
        return None

    message = normalize_error_message(log.message)

    if not message:
        return None

    event_time = log.timestamp or log.created_at

    existing_group = find_similar_error_group(
        db=db,
        application_id=log.application_id,
        message=message,
        similarity_threshold=similarity_threshold,
    )

    if existing_group:
        existing_group.occurrence_count += 1

        if event_time:
            if existing_group.first_seen is None:
                existing_group.first_seen = event_time
            else:
                existing_group.first_seen = min(
                    existing_group.first_seen,
                    event_time,
                )

            if existing_group.last_seen is None:
                existing_group.last_seen = event_time
            else:
                existing_group.last_seen = max(
                    existing_group.last_seen,
                    event_time,
                )

        db.commit()
        db.refresh(existing_group)

        return existing_group

    new_group = ErrorGroup(
        application_id=log.application_id,
        fingerprint=generate_fingerprint(message),
        error_message=message,
        occurrence_count=1,
        first_seen=event_time,
        last_seen=event_time,
    )

    db.add(new_group)
    db.commit()
    db.refresh(new_group)

    return new_group

