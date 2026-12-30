
from datetime import datetime, timezone

import pytest

from app.models.error_group import ErrorGroup
from app.models.log import Log
from app.services.error_grouping import (
    find_similar_error_group,
    generate_fingerprint,
    group_log,
    normalize_error_message,
)


def test_normalize_error_message():
    result = normalize_error_message(
        "  DATABASE   CONNECTION FAILED  "
    )

    assert result == "database connection failed"


def test_generate_fingerprint_is_consistent():
    first = generate_fingerprint("Database connection failed")
    second = generate_fingerprint("Database connection failed")

    assert first == second


def test_generate_fingerprint_changes_for_different_messages():
    first = generate_fingerprint("Database connection failed")
    second = generate_fingerprint("Payment failed")

    assert first != second


def test_create_new_error_group(db_session, test_application):
    log = Log(
        application_id=test_application.id,
        timestamp=datetime.now(timezone.utc),
        level="ERROR",
        source="payment_service",
        message="Database connection failed",
    )

    db_session.add(log)
    db_session.flush()

    group = group_log(db_session, log)

    assert group is not None
    assert group.application_id == test_application.id
    assert group.error_message == "database connection failed"
    assert group.occurrence_count == 1


def test_similar_log_updates_existing_group(
    db_session,
    test_application,
):
    first_log = Log(
        application_id=test_application.id,
        timestamp=datetime.now(timezone.utc),
        level="ERROR",
        source="payment_service",
        message="Database connection failed",
    )

    db_session.add(first_log)
    db_session.flush()

    first_group = group_log(db_session, first_log)

    second_log = Log(
        application_id=test_application.id,
        timestamp=datetime.now(timezone.utc),
        level="ERROR",
        source="payment_service",
        message="Database connection failed",
    )

    db_session.add(second_log)
    db_session.flush()

    second_group = group_log(db_session, second_log)

    assert second_group.id == first_group.id
    assert second_group.occurrence_count == 2


def test_info_log_is_not_grouped(db_session, test_application):
    log = Log(
        application_id=test_application.id,
        timestamp=datetime.now(timezone.utc),
        level="INFO",
        source="payment_service",
        message="Payment completed successfully",
    )

    db_session.add(log)
    db_session.flush()

    result = group_log(db_session, log)

    assert result is None

    group_count = (
        db_session.query(ErrorGroup)
        .filter(
            ErrorGroup.application_id == test_application.id
        )
        .count()
    )

    assert group_count == 0


def test_error_groups_are_isolated_by_application(
    db_session,
    test_application,
):
    first_group = ErrorGroup(
        application_id=test_application.id,
        fingerprint=generate_fingerprint("database connection failed"),
        error_message="database connection failed",
        occurrence_count=1,
    )

    db_session.add(first_group)
    db_session.flush()

    result = find_similar_error_group(
        db_session,
        application_id=test_application.id + 9999,
        message="database connection failed",
    )

    assert result is None
