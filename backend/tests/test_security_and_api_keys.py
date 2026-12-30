from datetime import datetime, timedelta, timezone
import os

import jwt
import pytest
from starlette.websockets import WebSocketDisconnect

from app.models.application import Application
from app.models.application_api_key import ApplicationAPIKey
from app.services import ai_analysis_service
from app.services.api_key_service import hash_api_key
from app.services.auth_service import create_access_token


# ---------------------------------------------------------------------------
# Authentication & JWT tests
# ---------------------------------------------------------------------------

def test_login_success_and_me_endpoint(anon_client, test_user):
    login_resp = anon_client.post(
        "/api/auth/login",
        data={
            "username": test_user.email.upper(),  # case-insensitive check
            "password": "OwnerTestPass123!",
        },
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0

    me_resp = anon_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_resp.status_code == 200
    me = me_resp.json()
    assert me["id"] == test_user.id
    assert me["email"] == test_user.email
    assert "hashed_password" not in me


def test_login_wrong_password_returns_401(anon_client, test_user):
    resp = anon_client.post(
        "/api/auth/login",
        data={"username": test_user.email, "password": "WrongPassword!"},
    )
    assert resp.status_code == 401


def test_expired_and_invalid_jwt_return_401(anon_client, test_user):
    # Invalid signature/format
    bad_resp = anon_client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert bad_resp.status_code == 401

    # Expired token
    secret = os.getenv("JWT_SECRET_KEY")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")
    expired = jwt.encode(
        {
            "sub": str(test_user.id),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        secret,
        algorithm=algorithm,
    )
    expired_resp = anon_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert expired_resp.status_code == 401


def test_protected_endpoints_require_jwt(anon_client, test_application):
    assert anon_client.get("/api/auth/me").status_code == 401
    assert anon_client.get("/api/applications/").status_code == 401
    assert anon_client.post("/api/applications/", json={"name": "Nope"}).status_code == 401
    assert anon_client.get(f"/api/logs/{test_application.id}").status_code == 401
    assert anon_client.post(
        "/api/logs/",
        json={"application_id": test_application.id, "message": "Unauth"},
    ).status_code == 401
    assert anon_client.post(
        f"/api/logs/upload/{test_application.id}",
        files={"file": ("a.txt", b"2026-12-18 15:30:00 INFO app.py ok", "text/plain")},
    ).status_code == 401
    assert anon_client.post(
        f"/api/anomalies/{test_application.id}/detect"
    ).status_code == 401
    assert anon_client.post(
        f"/api/ai-analysis/{test_application.id}/analyze"
    ).status_code == 401
    assert anon_client.post(
        f"/api/applications/{test_application.id}/api-key/regenerate"
    ).status_code == 401
    assert anon_client.post(
        f"/api/applications/{test_application.id}/api-key/revoke"
    ).status_code == 401


# ---------------------------------------------------------------------------
# Ownership & tenant isolation tests
# ---------------------------------------------------------------------------

def test_user_cannot_access_another_users_application(
    anon_client,
    test_application,
    other_auth_headers,
):
    app_id = test_application.id

    assert anon_client.get(
        f"/api/logs/{app_id}", headers=other_auth_headers
    ).status_code == 404

    assert anon_client.post(
        "/api/logs/",
        json={"application_id": app_id, "message": "cross tenant"},
        headers=other_auth_headers,
    ).status_code == 404

    assert anon_client.post(
        f"/api/logs/upload/{app_id}",
        files={"file": ("a.txt", b"2026-12-18 15:30:00 INFO app.py ok", "text/plain")},
        headers=other_auth_headers,
    ).status_code == 404

    assert anon_client.post(
        f"/api/anomalies/{app_id}/detect", headers=other_auth_headers
    ).status_code == 404

    assert anon_client.post(
        f"/api/ai-analysis/{app_id}/analyze", headers=other_auth_headers
    ).status_code == 404

    assert anon_client.post(
        f"/api/applications/{app_id}/api-key/regenerate",
        headers=other_auth_headers,
    ).status_code == 404

    assert anon_client.post(
        f"/api/applications/{app_id}/api-key/revoke",
        headers=other_auth_headers,
    ).status_code == 404

    # Listing apps only returns the requester's own apps
    list_resp = anon_client.get("/api/applications/", headers=other_auth_headers)
    assert list_resp.status_code == 200
    assert all(item["id"] != app_id for item in list_resp.json())


# ---------------------------------------------------------------------------
# API key lifecycle & rotation matrix
# ---------------------------------------------------------------------------

def test_api_key_lifecycle_and_rotation_matrix(
    anon_client,
    db_session,
    auth_headers,
):
    payload = {
        "level": "ERROR",
        "source": "checkout.py",
        "message": "Payment gateway timeout",
        "environment": "production",
    }

    # 1. Missing API key -> 401
    assert anon_client.post("/api/integrations/logs/", json=payload).status_code == 401

    # 2. Invalid / whitespace API key -> 401
    assert anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": "   "},
        json=payload,
    ).status_code == 401
    assert anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": "tm_live_definitely_invalid"},
        json=payload,
    ).status_code == 401

    # Create application -> returns raw key once
    create_resp = anon_client.post(
        "/api/applications/",
        headers=auth_headers,
        json={"name": "Rotation Test App", "description": "API key test"},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    app_id = created["id"]
    first_key = created["api_key"]
    assert first_key.startswith("tm_live_")

    # Verify DB stores only the SHA-256 hash, never raw key
    key_row = (
        db_session.query(ApplicationAPIKey)
        .filter(ApplicationAPIKey.application_id == app_id)
        .first()
    )
    assert key_row is not None
    assert key_row.key_hash == hash_api_key(first_key)
    assert key_row.key_hash != first_key

    # Ordinary app listings never expose api_key or key_hash
    list_resp = anon_client.get("/api/applications/", headers=auth_headers)
    assert list_resp.status_code == 200
    listed_app = next(item for item in list_resp.json() if item["id"] == app_id)
    assert "api_key" not in listed_app
    assert "key_hash" not in listed_app

    # 3. Valid API key -> 201
    valid_resp = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": first_key},
        json=payload,
    )
    assert valid_resp.status_code == 201
    assert valid_resp.json()["application_id"] == app_id

    # Regenerate API key
    regen_resp = anon_client.post(
        f"/api/applications/{app_id}/api-key/regenerate",
        headers=auth_headers,
    )
    assert regen_resp.status_code == 200
    second_key = regen_resp.json()["api_key"]
    assert second_key != first_key

    # 4. Old key after regeneration -> 401
    old_key_resp = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": first_key},
        json=payload,
    )
    assert old_key_resp.status_code == 401

    # 5. New key after regeneration -> 201
    new_key_resp = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": second_key},
        json=payload,
    )
    assert new_key_resp.status_code == 201
    assert new_key_resp.json()["application_id"] == app_id

    # 6. Revoke key -> 401
    revoke_resp = anon_client.post(
        f"/api/applications/{app_id}/api-key/revoke",
        headers=auth_headers,
    )
    assert revoke_resp.status_code == 200
    revoked_use = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": second_key},
        json=payload,
    )
    assert revoked_use.status_code == 401


def test_regenerate_api_key_for_legacy_app_without_existing_key_row(
    anon_client,
    test_application,
    auth_headers,
):
    # test_application fixture has no ApplicationAPIKey row (mirrors legacy DB apps)
    regen_resp = anon_client.post(
        f"/api/applications/{test_application.id}/api-key/regenerate",
        headers=auth_headers,
    )
    assert regen_resp.status_code == 200
    new_key = regen_resp.json()["api_key"]
    assert new_key.startswith("tm_live_")

    ingest_resp = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": new_key},
        json={"level": "INFO", "source": "legacy.py", "message": "Legacy app works"},
    )
    assert ingest_resp.status_code == 201
    assert ingest_resp.json()["application_id"] == test_application.id


def test_api_key_is_scoped_to_its_own_application(
    anon_client,
    test_user,
    auth_headers,
):
    app_a = anon_client.post(
        "/api/applications/", headers=auth_headers, json={"name": "Service A"}
    ).json()
    app_b = anon_client.post(
        "/api/applications/", headers=auth_headers, json={"name": "Service B"}
    ).json()

    resp = anon_client.post(
        "/api/integrations/logs/",
        headers={"x-api-key": app_a["api_key"]},
        json={
            "level": "INFO",
            "source": "svc_a.py",
            "message": "Belongs strictly to A",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["application_id"] == app_a["id"]

    logs_a = anon_client.get(f"/api/logs/{app_a['id']}", headers=auth_headers).json()
    logs_b = anon_client.get(f"/api/logs/{app_b['id']}", headers=auth_headers).json()
    assert len(logs_a) == 1
    assert len(logs_b) == 0


# ---------------------------------------------------------------------------
# WebSocket auth & isolation tests
# ---------------------------------------------------------------------------

def test_websocket_rejects_missing_invalid_and_cross_tenant_tokens(
    anon_client,
    test_application,
    other_user,
):
    # Missing token
    with pytest.raises(WebSocketDisconnect) as exc_missing:
        with anon_client.websocket_connect(f"/ws/logs/{test_application.id}"):
            pass
    assert exc_missing.value.code == 1008

    # Invalid token
    with pytest.raises(WebSocketDisconnect) as exc_invalid:
        with anon_client.websocket_connect(
            f"/ws/logs/{test_application.id}?token=bad_token"
        ):
            pass
    assert exc_invalid.value.code == 1008

    # Valid token for DIFFERENT user (must not subscribe to test_application)
    other_token, _ = create_access_token(other_user.id)
    with pytest.raises(WebSocketDisconnect) as exc_cross:
        with anon_client.websocket_connect(
            f"/ws/logs/{test_application.id}?token={other_token}"
        ):
            pass
    assert exc_cross.value.code == 1008


def test_websocket_owner_receives_live_log_isolated_by_app(
    anon_client,
    db_session,
    test_user,
    test_application,
    auth_headers,
):
    other_app = Application(name="Sibling App", user_id=test_user.id)
    db_session.add(other_app)
    db_session.flush()

    token, _ = create_access_token(test_user.id)

    with anon_client.websocket_connect(
        f"/ws/logs/{test_application.id}?token={token}"
    ) as ws_target:
        # Send log to target app
        post_resp = anon_client.post(
            "/api/logs/",
            headers=auth_headers,
            json={
                "application_id": test_application.id,
                "level": "ERROR",
                "source": "ws_test.py",
                "message": "Live event for target app",
            },
        )
        assert post_resp.status_code == 201
        received = ws_target.receive_json()
        assert received["application_id"] == test_application.id
        assert received["message"] == "Live event for target app"


# ---------------------------------------------------------------------------
# Graceful AI failure when Ollama is unavailable
# ---------------------------------------------------------------------------

def test_ai_analysis_fails_gracefully_when_ollama_unavailable(
    client,
    test_application,
    monkeypatch,
):
    # Ensure at least one recent log exists
    client.post(
        "/api/logs/",
        json={
            "application_id": test_application.id,
            "level": "ERROR",
            "source": "api.py",
            "message": "Upstream connection refused",
            "environment": "production",
        },
    )

    monkeypatch.setattr(
        ai_analysis_service,
        "analyze_root_cause",
        lambda logs, max_logs=10: {
            "success": False,
            "analysis": None,
            "error": "Cannot connect to Ollama. Check whether Ollama is running.",
        },
    )

    resp = client.post(f"/api/ai-analysis/{test_application.id}/analyze")
    assert resp.status_code == 503
    assert "Ollama" in resp.json()["detail"]
