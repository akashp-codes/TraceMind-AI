from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.ai import root_cause_analyzer
from app.models.ai_analysis import AIAnalysis
from app.models.application import Application
from app.models.log import Log
from app.services import ai_analysis_service
from app.services.log_normalizer import normalize_environment


def _fake_log(
    log_id: int,
    level: str | None,
    source: str | None,
    message: str,
    ts: datetime | None,
    created_at: datetime | None = None,
    environment: str = "unknown",
):
    return SimpleNamespace(
        id=log_id,
        level=level,
        source=source,
        message=message,
        timestamp=ts,
        created_at=created_at,
        environment=environment,
    )


def _mock_ollama_report(cited_id: int, extra_evidence_line: str = "") -> str:
    return f"""
1. Incident Summary
Database connectivity degraded.

2. Possible Root Causes
Database pool exhaustion caused payment failures.

3. Supporting Log Evidence
- [Log #{cited_id}] ERROR observed in payment.py.
{extra_evidence_line}

4. Recommended Troubleshooting Steps
Inspect database connection pool metrics.

5. Prevention Recommendations
Add connection pool alerts.
"""


def test_deduplicate_exact_repeated_logs_same_timestamp():
    same_ts = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    logs = [
        _fake_log(10, "error", "payment.py", "Database  connection failed", same_ts, environment="production"),
        _fake_log(11, "ERROR", "Payment.py", "database connection failed", same_ts, environment="production"),
        _fake_log(12, "ERR", "payment.py", "Database connection failed ", same_ts, environment="production"),
        _fake_log(13, "ERROR", "payment.py", "Different message", same_ts, environment="production"),
    ]

    deduped = ai_analysis_service.deduplicate_logs(logs)
    assert len(deduped) == 2

    repeated = next(item for item in deduped if item["occurrence_count"] == 3)
    assert repeated["log_id"] == 12
    assert repeated["level"] == "ERROR"
    assert repeated["environment"] == "production"
    assert set(repeated["duplicate_log_ids"]) == {10, 11, 12}


def test_identical_messages_with_different_timestamps_remain_separate():
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    logs = [
        _fake_log(1, "ERROR", "payment.py", "Database connection failed", base, environment="production"),
        _fake_log(2, "ERROR", "payment.py", "Database connection failed", base + timedelta(minutes=1), environment="production"),
        _fake_log(3, "ERROR", "payment.py", "Database connection failed", base + timedelta(minutes=2), environment="production"),
    ]

    deduped = ai_analysis_service.deduplicate_logs(logs)
    assert len(deduped) == 3
    assert {item["log_id"] for item in deduped} == {1, 2, 3}
    assert all(item["occurrence_count"] == 1 for item in deduped)


def test_identical_messages_in_different_environments_remain_separate():
    same_ts = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    logs = [
        _fake_log(1, "ERROR", "payment.py", "Database connection failed", same_ts, environment="production"),
        _fake_log(2, "ERROR", "payment.py", "Database connection failed", same_ts, environment="testing"),
    ]

    deduped = ai_analysis_service.deduplicate_logs(logs)
    assert len(deduped) == 2
    assert {item["environment"] for item in deduped} == {"production", "testing"}


def test_select_prioritizes_critical_and_error_with_context_and_chronological_order():
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    logs = []
    log_id = 1
    for i in range(5):
        logs.append(_fake_log(log_id, "CRITICAL", "srv.py", f"Critical {i}", base + timedelta(minutes=log_id)))
        log_id += 1
    for i in range(6):
        logs.append(_fake_log(log_id, "ERROR", "pay.py", f"Error {i}", base + timedelta(minutes=log_id)))
        log_id += 1
    for i in range(4):
        logs.append(_fake_log(log_id, "WARNING", "db.py", f"Warn {i}", base + timedelta(minutes=log_id)))
        log_id += 1
    for i in range(4):
        logs.append(_fake_log(log_id, "INFO", "app.py", f"Info {i}", base + timedelta(minutes=log_id)))
        log_id += 1

    selected, stats = ai_analysis_service.select_logs_for_analysis(
        logs, max_logs=10, max_high_priority=7
    )

    assert len(selected) == 10
    assert stats["candidate_count"] == 19
    assert stats["duplicates_collapsed"] == 0

    levels = [item["level"] for item in selected]
    assert levels.count("CRITICAL") == 5
    assert levels.count("ERROR") == 2
    assert levels.count("WARNING") == 3
    assert levels.count("INFO") == 0

    timestamps = [item["last_seen"] for item in selected]
    assert timestamps == sorted(timestamps)


def test_select_elastic_backfill_fills_all_slots():
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    mostly_info = [
        _fake_log(1, "ERROR", "api.py", "Err 1", base + timedelta(minutes=1)),
        _fake_log(2, "ERROR", "api.py", "Err 2", base + timedelta(minutes=2)),
    ] + [
        _fake_log(i, "INFO", "api.py", f"Info {i}", base + timedelta(minutes=i))
        for i in range(3, 15)
    ]
    selected_a, _ = ai_analysis_service.select_logs_for_analysis(
        mostly_info, max_logs=10, max_high_priority=7
    )
    assert len(selected_a) == 10
    assert sum(1 for x in selected_a if x["level"] == "ERROR") == 2
    assert sum(1 for x in selected_a if x["level"] == "INFO") == 8

    mostly_errors = [
        _fake_log(i, "ERROR", "api.py", f"Err {i}", base + timedelta(minutes=i))
        for i in range(1, 13)
    ] + [_fake_log(99, "WARNING", "api.py", "Warn 1", base + timedelta(minutes=99))]
    selected_b, _ = ai_analysis_service.select_logs_for_analysis(
        mostly_errors, max_logs=10, max_high_priority=7
    )
    assert len(selected_b) == 10
    assert sum(1 for x in selected_b if x["level"] == "ERROR") == 9
    assert sum(1 for x in selected_b if x["level"] == "WARNING") == 1


def test_sanitize_removes_fabricated_ollama_log_ids():
    evidence_logs = [
        {
            "log_id": 405,
            "timestamp": "2026-12-21T10:00:00+00:00",
            "level": "ERROR",
            "source": "payment.py",
            "message": "Transaction failed",
            "environment": "production",
            "occurrence_count": 1,
        }
    ]
    ai_text = (
        "- [Log #405] Confirmed payment failure.\n"
        "- [Log #99999] Fabricated event not in DB.\n"
        "- Log #88888 Also fabricated."
    )

    formatted, removed = ai_analysis_service.format_evidence_with_log_ids(
        evidence_logs, ai_text
    )
    assert "[Log #405" in formatted
    assert "99999" not in formatted
    assert "88888" not in formatted
    assert removed == [88888, 99999]
    assert "[unverified log reference removed]" in formatted


def test_root_cause_analyzer_prompt_includes_env_log_ids_counts_and_truncation(monkeypatch):
    captured = {}

    class _DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": _mock_ollama_report(405)}

    def _fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _DummyResponse()

    monkeypatch.setattr(root_cause_analyzer.requests, "post", _fake_post)

    res = root_cause_analyzer.analyze_root_cause(
        [
            {
                "log_id": 405,
                "occurrence_count": 3,
                "timestamp": "2026-12-21T10:00:00+00:00",
                "environment": "production",
                "level": "ERROR",
                "source": "payment.py",
                "message": "A" * 700,
            }
        ]
    )

    assert res["success"] is True
    prompt = captured["json"]["prompt"]
    assert "[Log #405 | x3 | 2026-12-21T10:00:00+00:00] Env: production | Level: ERROR" in prompt
    assert "A" * 500 in prompt
    assert "A" * 501 not in prompt
    assert "never invent log IDs" in prompt


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, "unknown"),
        ("", "unknown"),
        ("production", "production"),
        ("PROD", "production"),
        ("development", "development"),
        ("dev", "development"),
        ("testing", "testing"),
        ("Test", "testing"),
        ("unknown", "unknown"),
    ],
)
def test_normalize_environment_explicit_values(raw, expected):
    val, err = normalize_environment(raw)
    assert err is None
    assert val == expected


def test_normalize_environment_rejects_invalid_values():
    val, err = normalize_environment("staging_invalid")
    assert val == "unknown"
    assert err is not None
    assert "Unsupported environment" in err


def test_individual_log_submission_environment_and_no_keyword_inference(
    client, test_application
):
    # Omitted environment MUST be 'unknown', even with 'test' in source and message
    r_default = client.post(
        "/api/logs/",
        json={
            "application_id": test_application.id,
            "level": "ERROR",
            "source": "test_runner.py",
            "message": "Testing payment failure keyword",
        },
    )
    assert r_default.status_code == 201
    assert r_default.json()["environment"] == "unknown"

    # Explicit environments accepted and normalized
    for raw_env, expected in [
        ("production", "production"),
        ("dev", "development"),
        ("testing", "testing"),
        ("unknown", "unknown"),
    ]:
        r = client.post(
            "/api/logs/",
            json={
                "application_id": test_application.id,
                "level": "INFO",
                "source": "service.py",
                "message": f"Env {raw_env}",
                "environment": raw_env,
            },
        )
        assert r.status_code == 201
        assert r.json()["environment"] == expected

    # Invalid environment rejected with 422
    r_bad = client.post(
        "/api/logs/",
        json={
            "application_id": test_application.id,
            "level": "INFO",
            "source": "service.py",
            "message": "Bad env",
            "environment": "staging_nope",
        },
    )
    assert r_bad.status_code == 422


def test_bulk_upload_environment_handling_and_backward_compatibility(
    client, db_session, test_application
):
    payload = (
        "2026-12-21 10:00:00 ERROR test_module.py Testing upload line\n"
        "2026-12-21 10:01:00 INFO app.py Normal line\n"
    ).encode("utf-8")

    # Without environment form field -> saved as 'unknown' (no keyword/filename inference)
    r_default = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("test_sample.txt", payload, "text/plain")},
    )
    assert r_default.status_code == 200
    assert r_default.json()["environment"] == "unknown"

    # With explicit environment='testing'
    r_testing = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("prod_named.txt", payload, "text/plain")},
        data={"environment": "testing"},
    )
    assert r_testing.status_code == 200
    assert r_testing.json()["environment"] == "testing"

    # With invalid environment -> 400
    r_invalid = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("sample.txt", payload, "text/plain")},
        data={"environment": "qa_custom"},
    )
    assert r_invalid.status_code == 400

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .all()
    )
    assert len(rows) == 4
    assert sum(1 for r in rows if r.environment == "unknown") == 2
    assert sum(1 for r in rows if r.environment == "testing") == 2


def test_api_analysis_dedups_filters_env_isolates_and_strips_fake_ids(
    client, db_session, test_application, monkeypatch
):
    now = datetime.now(timezone.utc)
    same_dup_ts = now - timedelta(minutes=10)

    other_app = Application(
        name="Other Isolated App",
        user_id=test_application.user_id,
    )
    db_session.add(other_app)
    db_session.flush()

    other_log = Log(
        application_id=other_app.id,
        timestamp=now - timedelta(minutes=1),
        level="CRITICAL",
        source="other.py",
        message="OTHER_APP_LEAK",
        environment="production",
    )
    stale_log = Log(
        application_id=test_application.id,
        timestamp=now - timedelta(hours=48),
        level="CRITICAL",
        source="legacy.py",
        message="STALE_OUT_OF_WINDOW",
        environment="production",
    )
    # Exact duplicate production ERRORs (same timestamp -> collapse to 1, x2)
    prod_dup_1 = Log(
        application_id=test_application.id,
        timestamp=same_dup_ts,
        level="ERROR",
        source="payment.py",
        message="DB timeout",
        environment="production",
    )
    prod_dup_2 = Log(
        application_id=test_application.id,
        timestamp=same_dup_ts,
        level="ERROR",
        source="payment.py",
        message="DB timeout",
        environment="production",
    )
    # Identical message at DIFFERENT timestamp -> remains separate
    prod_diff_ts = Log(
        application_id=test_application.id,
        timestamp=same_dup_ts - timedelta(minutes=5),
        level="ERROR",
        source="payment.py",
        message="DB timeout",
        environment="production",
    )
    # Historical unknown log (included in default filter)
    unknown_log = Log(
        application_id=test_application.id,
        timestamp=None,
        level="WARNING",
        source="test_legacy.py",
        message="Legacy unknown record",
        environment="unknown",
    )
    # Testing and development logs (excluded by default)
    testing_log = Log(
        application_id=test_application.id,
        timestamp=now - timedelta(minutes=2),
        level="CRITICAL",
        source="payment.py",
        message="SYNTHETIC_TEST_CRASH",
        environment="testing",
    )
    dev_log = Log(
        application_id=test_application.id,
        timestamp=now - timedelta(minutes=3),
        level="ERROR",
        source="payment.py",
        message="DEV_ONLY_ERROR",
        environment="development",
    )

    db_session.add_all(
        [
            other_log,
            stale_log,
            prod_dup_1,
            prod_dup_2,
            prod_diff_ts,
            unknown_log,
            testing_log,
            dev_log,
        ]
    )
    db_session.flush()

    initial_count = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .count()
    )

    monkeypatch.setattr(
        ai_analysis_service,
        "analyze_root_cause",
        lambda logs, max_logs=10: {
            "success": True,
            "analysis": _mock_ollama_report(
                prod_dup_2.id,
                extra_evidence_line="- [Log #777777] Hallucinated event.",
            ),
            "model": "llama3.2:3b",
            "error": None,
        },
    )

    # Default filter: production + unknown (excludes testing, development, stale, other_app)
    resp = client.post(f"/api/ai-analysis/{test_application.id}/analyze")
    assert resp.status_code == 200
    body = resp.json()

    # Backward-compatible keys intact
    for key in (
        "message",
        "id",
        "application_id",
        "possible_cause",
        "evidence",
        "recommendation",
        "model_name",
        "created_at",
    ):
        assert key in body

    sent_ids = set(body["supporting_log_ids"])
    assert other_log.id not in sent_ids
    assert stale_log.id not in sent_ids
    assert testing_log.id not in sent_ids
    assert dev_log.id not in sent_ids
    assert prod_dup_2.id in sent_ids
    assert prod_diff_ts.id in sent_ids
    assert unknown_log.id in sent_ids
    assert len(sent_ids) == 3

    # Exact duplicate collapsed to x2 while different timestamp stayed separate
    dup_entry = next(e for e in body["evidence_logs"] if e["log_id"] == prod_dup_2.id)
    assert dup_entry["occurrence_count"] == 2
    diff_entry = next(e for e in body["evidence_logs"] if e["log_id"] == prod_diff_ts.id)
    assert diff_entry["occurrence_count"] == 1

    # Fabricated ID stripped from verified evidence
    assert "777777" not in body["evidence"]
    assert body["selection_metadata"]["unverified_ai_log_ids_removed"] == [777777]
    assert body["selection_metadata"]["environments_included"] == ["production", "unknown"]
    assert body["selection_metadata"]["unknown_logs_included"] is True

    # Opt-in to production only (explicitly excludes unknown)
    resp_prod = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?environments=production"
    )
    assert resp_prod.status_code == 200
    assert unknown_log.id not in resp_prod.json()["supporting_log_ids"]
    assert resp_prod.json()["selection_metadata"]["unknown_logs_included"] is False

    # Opt-in to testing only
    resp_test = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?environments=testing"
    )
    assert resp_test.status_code == 200
    assert resp_test.json()["supporting_log_ids"] == [testing_log.id]

    # Opt-in to all environments
    resp_all = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?environments=all"
    )
    assert resp_all.status_code == 200
    all_ids = set(resp_all.json()["supporting_log_ids"])
    assert {prod_dup_2.id, prod_diff_ts.id, unknown_log.id, testing_log.id, dev_log.id} == all_ids

    # Invalid environments query param -> 400
    resp_bad = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?environments=invalid_env"
    )
    assert resp_bad.status_code == 400

    # Zero mutation of historical logs
    after_count = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .count()
    )
    assert after_count == initial_count


def test_db_check_constraint_rejects_invalid_environment(db_session, test_application):
    bad_log = Log(
        application_id=test_application.id,
        level="INFO",
        source="constraint.py",
        message="Invalid DB environment value",
        environment="bogus_env",
    )
    db_session.add(bad_log)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_existing_historical_logs_remain_unknown(db_session):
    rows = db_session.execute(
        text("SELECT environment, COUNT(*) FROM logs GROUP BY environment")
    ).fetchall()
    # In the current DB before any user submits tagged logs, all historical rows are 'unknown'
    assert dict(rows).get("unknown", 0) >= 1


def test_api_analysis_window_hours_override_and_empty_window(
    client, db_session, test_application, monkeypatch
):
    now = datetime.now(timezone.utc)
    old_log = Log(
        application_id=test_application.id,
        timestamp=now - timedelta(hours=72),
        level="ERROR",
        source="legacy.py",
        message="Three day old failure",
        environment="unknown",
    )
    db_session.add(old_log)
    db_session.flush()

    monkeypatch.setattr(
        ai_analysis_service,
        "analyze_root_cause",
        lambda logs, max_logs=10: {
            "success": True,
            "analysis": _mock_ollama_report(old_log.id),
            "model": "llama3.2:3b",
            "error": None,
        },
    )

    # Default 24h window excludes 72h-old log -> 404 with clear message
    r_narrow = client.post(f"/api/ai-analysis/{test_application.id}/analyze")
    assert r_narrow.status_code == 404
    assert "24 hours" in r_narrow.json()["detail"]

    # window_hours=0 disables cutoff and analyzes historical log
    r_all = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?window_hours=0"
    )
    assert r_all.status_code == 200
    assert old_log.id in r_all.json()["supporting_log_ids"]
    assert r_all.json()["selection_metadata"]["window_hours"] == 0

    # Invalid negative window_hours -> 422
    r_invalid = client.post(
        f"/api/ai-analysis/{test_application.id}/analyze?window_hours=-1"
    )
    assert r_invalid.status_code == 422


def test_generate_and_save_analysis_default_return_remains_orm_instance(
    db_session, test_application, monkeypatch
):
    now = datetime.now(timezone.utc)
    log_row = Log(
        application_id=test_application.id,
        timestamp=now - timedelta(minutes=5),
        level="ERROR",
        source="service.py",
        message="Backward compatibility check",
    )
    db_session.add(log_row)
    db_session.flush()

    monkeypatch.setattr(
        ai_analysis_service,
        "analyze_root_cause",
        lambda logs, max_logs=10: {
            "success": True,
            "analysis": _mock_ollama_report(log_row.id),
            "model": "llama3.2:3b",
            "error": None,
        },
    )

    result = ai_analysis_service.generate_and_save_analysis(
        db=db_session,
        application_id=test_application.id,
    )
    assert isinstance(result, AIAnalysis)
    assert result.application_id == test_application.id
    assert f"[Log #{log_row.id}" in result.evidence
