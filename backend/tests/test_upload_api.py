import json

from app.api.log_upload import MAX_FILE_SIZE
from app.models.log import Log


def test_health_and_swagger_endpoints(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "healthy"}

    docs = client.get("/docs")
    assert docs.status_code == 200

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/logs/upload/{application_id}" in paths
    assert "/api/logs/formats" in paths
    assert "/api/logs/mappings" in paths
    assert "/api/logs/preview" in paths


def test_formats_endpoint(client):
    resp = client.get("/api/logs/formats")
    assert resp.status_code == 200
    data = resp.json()
    assert set(data["supported_formats"]) == {"txt", "csv", "json", "jsonl"}
    assert len(data["txt_patterns"]) >= 4


def test_upload_txt_backward_compatible_and_saves_to_db(
    client, db_session, test_application
):
    payload = (
        "2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
        "2026-12-18 15:31:00 INFO payment.py Payment service started\n"
    ).encode("utf-8")

    resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("sample_logs.txt", payload, "text/plain")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["filename"] == "sample_logs.txt"
    assert body["detected_format"] == "txt"
    assert body["total_lines"] == 2
    assert body["successful_lines"] == 2
    assert body["invalid_lines"] == []
    assert body["saved_records"] == 2

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .all()
    )
    assert len(rows) == 2

    listed = client.get(f"/api/logs/{test_application.id}")
    assert listed.status_code == 200
    assert len(listed.json()) == 2


def test_upload_mixed_valid_and_invalid_partial_success(
    client, db_session, test_application
):
    payload = (
        "2026-12-18 15:30:00 [ERROR] [payment.py] Database connection failed\n"
        "2026-99-99 15:30:00 [ERROR] [payment.py] Invalid date\n"
        "corrupted unparseable line\n"
        "2026-12-18 15:32:00 [WARN] Retrying connection\n"
    ).encode("utf-8")

    resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("mixed.txt", payload, "text/plain")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "partial_success"
    assert body["total_records"] == 4
    assert body["successfully_parsed_records"] == 2
    assert body["complete_records"] == 1
    assert body["partially_parsed_records"] == 1
    assert body["invalid_records"] == 2
    assert body["saved_records"] == 2
    assert body["invalid_lines"] == [2, 3]
    assert len(body["parsing_errors"]) == 2
    assert body["parsing_errors"][0]["line_number"] == 2
    assert body["parsing_errors"][1]["line_number"] == 3

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .all()
    )
    assert len(rows) == 2


def test_upload_csv_json_jsonl(client, db_session, test_application):
    csv_bytes = (
        "datetime,log_level,module,description\n"
        "2026-12-18T15:30:00Z,FATAL,checkout,Out of memory\n"
    ).encode("utf-8")
    csv_resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("events.csv", csv_bytes, "text/csv")},
    )
    assert csv_resp.status_code == 200
    assert csv_resp.json()["detected_format"] == "csv"
    assert csv_resp.json()["saved_records"] == 1

    json_bytes = json.dumps(
        [
            {
                "timestamp": "2026-12-18 15:31:00",
                "level": "WARN",
                "source": "cache.py",
                "message": "Eviction spike",
            }
        ]
    ).encode("utf-8")
    json_resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("events.json", json_bytes, "application/json")},
    )
    assert json_resp.status_code == 200
    assert json_resp.json()["detected_format"] == "json"
    assert json_resp.json()["saved_records"] == 1

    jsonl_bytes = (
        '{"time": "2026-12-18T15:32:00Z", "severity": "ERROR", "service": "api", "msg": "502 Bad Gateway"}\n'
    ).encode("utf-8")
    jsonl_resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("events.jsonl", jsonl_bytes, "application/x-ndjson")},
    )
    assert jsonl_resp.status_code == 200
    assert jsonl_resp.json()["detected_format"] == "jsonl"
    assert jsonl_resp.json()["saved_records"] == 1

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .all()
    )
    assert len(rows) == 3
    levels = {r.level for r in rows}
    assert levels == {"CRITICAL", "WARNING", "ERROR"}


def test_upload_validation_failures(client, test_application):
    # Empty file
    empty_resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty_resp.status_code == 400

    # Invalid UTF-8
    bad_utf8 = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("bad.txt", b"\xff\xfe\x00\x80", "text/plain")},
    )
    assert bad_utf8.status_code == 400
    assert "UTF-8" in bad_utf8.json()["detail"]

    # Unsupported extension
    bad_ext = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("logs.xml", b"<log>bad</log>", "application/xml")},
    )
    assert bad_ext.status_code == 400

    # Exceeds 2 MB limit
    oversized = b"a" * (MAX_FILE_SIZE + 1)
    too_big = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("big.txt", oversized, "text/plain")},
    )
    assert too_big.status_code == 413

    # Path traversal filename
    traversal = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={
            "file": (
                "../../secret.txt",
                b"2026-12-18 15:30:00 INFO app.py ok",
                "text/plain",
            )
        },
    )
    assert traversal.status_code == 400

    # All invalid records -> 400 with structured error details
    all_bad = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={
            "file": (
                "bad_ts.txt",
                b"2026-99-99 15:30:00 ERROR app.py broken\n",
                "text/plain",
            )
        },
    )
    assert all_bad.status_code == 400
    assert all_bad.json()["detail"]["invalid_records"] == 1


def test_reusable_custom_mapping_and_regex_presets(client, test_application):
    # Save a reusable CSV mapping preset
    create_preset = client.post(
        "/api/logs/mappings",
        json={
            "name": "legacy-csv",
            "file_format": "csv",
            "field_mapping": {
                "timestamp": "when",
                "level": "sev",
                "source": "comp",
                "message": "body",
            },
            "description": "Legacy CSV exporter format",
        },
    )
    assert create_preset.status_code == 201

    list_presets = client.get("/api/logs/mappings")
    assert list_presets.status_code == 200
    assert any(p["name"] == "legacy-csv" for p in list_presets.json())

    csv_payload = (
        "when,sev,comp,body\n"
        "2026-12-18 15:30:00,ERROR,billing,Invoice failed\n"
    ).encode("utf-8")

    upload_with_preset = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("legacy.csv", csv_payload, "text/csv")},
        data={"mapping_name": "legacy-csv"},
    )
    assert upload_with_preset.status_code == 200
    assert (
        upload_with_preset.json()["detected_pattern_or_mapping"]["mapping_preset_used"]
        == "legacy-csv"
    )

    # Preview + save custom regex during upload, then reuse it
    regex_payload = (
        "2026-12-18 15:30:00 ;; WARN ;; gateway ;; Upstream slow\n"
    ).encode("utf-8")
    custom_regex = (
        r"^(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ;; "
        r"(?P<level>\w+) ;; (?P<source>\S+) ;; (?P<message>.+)$"
    )

    preview = client.post(
        "/api/logs/preview",
        files={"file": ("custom.txt", regex_payload, "text/plain")},
        data={"custom_regex": custom_regex},
    )
    assert preview.status_code == 200
    assert preview.json()["sample_records"][0]["level"] == "WARNING"

    first_upload = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("custom.txt", regex_payload, "text/plain")},
        data={"custom_regex": custom_regex, "save_mapping_as": "semicolon-txt"},
    )
    assert first_upload.status_code == 200

    reused_upload = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("custom2.txt", regex_payload, "text/plain")},
        data={"mapping_name": "semicolon-txt"},
    )
    assert reused_upload.status_code == 200
    assert (
        reused_upload.json()["detected_pattern_or_mapping"]["custom_regex_used"]
        is True
    )
    assert (
        reused_upload.json()["detected_pattern_or_mapping"]["mapping_preset_used"]
        == "semicolon-txt"
    )


def test_db_commit_failure_rolls_back_without_leaking_tracebacks(
    client, db_session, test_application, monkeypatch
):
    def _boom():
        raise RuntimeError("sensitive internal connection string leaked")

    monkeypatch.setattr(db_session, "commit", _boom)

    payload = b"2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
    resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("sample.txt", payload, "text/plain")},
    )
    assert resp.status_code == 500
    assert resp.json()["detail"] == "Unable to save uploaded logs."
    assert "sensitive internal connection string" not in resp.text


def test_existing_application_and_log_crud_endpoints_remain_intact(
    client, test_application
):
    create_log_resp = client.post(
        "/api/logs/",
        json={
            "application_id": test_application.id,
            "level": "warn",
            "source": "manual.py",
            "message": "Direct log creation still works",
        },
    )
    assert create_log_resp.status_code == 201
    assert create_log_resp.json()["level"] == "WARN"

    list_resp = client.get(f"/api/logs/{test_application.id}")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1


def test_upload_and_preview_mixed_txt_patterns_and_missing_source(
    client, db_session, test_application
):
    payload = (
        "2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
        "[ERROR] 2026-12-18 15:31:00 - Authentication failed\n"
        "2026-12-18T15:32:00Z | WARN | cache.py | Cache miss\n"
        "2026-12-18 15:33:00 [INFO] [worker.py] Job finished\n"
    ).encode("utf-8")

    preview_resp = client.post(
        "/api/logs/preview",
        files={"file": ("mixed.txt", payload, "text/plain")},
    )
    assert preview_resp.status_code == 200
    preview_body = preview_resp.json()
    assert preview_body["detected_format"] == "txt"
    assert preview_body["detected_pattern_or_mapping"]["pattern_name"] == "mixed_txt_patterns"
    assert len(preview_body["detected_patterns"]) == 4
    assert sum(preview_body["pattern_distribution"].values()) == 4

    upload_resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("mixed.txt", payload, "text/plain")},
    )
    assert upload_resp.status_code == 200
    body = upload_resp.json()
    assert body["status"] == "success"
    assert body["total_records"] == 4
    assert body["successfully_parsed_records"] == 4
    assert body["complete_records"] == 3
    assert body["partially_parsed_records"] == 1
    assert body["invalid_records"] == 0
    assert body["saved_records"] == 4
    assert body["detected_pattern_or_mapping"]["pattern_name"] == "mixed_txt_patterns"
    assert body["pattern_distribution"] == {
        "pattern_a_standard": 1,
        "pattern_b_level_first": 1,
        "pattern_c_pipe_delimited": 1,
        "pattern_d_bracketed_level_source": 1,
    }
    assert set(body["detected_patterns"]) == set(body["pattern_distribution"].keys())
    assert sum(body["pattern_distribution"].values()) == body["saved_records"]

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .order_by(Log.id.asc())
        .all()
    )
    assert len(rows) == 4
    assert rows[1].level == "ERROR"
    assert rows[1].source is None
    assert rows[1].message == "Authentication failed"


def test_upload_pattern_b_only_missing_source_saved_as_partial_not_invalid(
    client, db_session, test_application
):
    payload = (
        "[ERROR] 2026-12-18 15:31:00 - Authentication failed\n"
        "[WARN] 2026-12-18 15:32:00 - Retrying login\n"
    ).encode("utf-8")

    resp = client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("pattern_b.txt", payload, "text/plain")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["total_records"] == 2
    assert body["successfully_parsed_records"] == 2
    assert body["complete_records"] == 0
    assert body["partially_parsed_records"] == 2
    assert body["invalid_records"] == 0
    assert body["invalid_lines"] == []
    assert body["saved_records"] == 2
    assert body["detected_patterns"] == ["pattern_b_level_first"]
    assert body["pattern_distribution"] == {"pattern_b_level_first": 2}
    assert body["detected_pattern_or_mapping"]["pattern_name"] == "pattern_b_level_first"

    rows = (
        db_session.query(Log)
        .filter(Log.application_id == test_application.id)
        .all()
    )
    assert len(rows) == 2
    assert all(r.source is None for r in rows)
