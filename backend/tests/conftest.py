import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.dependencies import get_db
from app.db.session import engine
from app.main import app
from app.models.application import Application
from app.models.user import User
from app.services.auth_service import create_access_token, pwd_context
from app.services.mapping_registry import MappingRegistry, get_mapping_registry


@pytest.fixture()
def db_session():
    """
    Provide a PostgreSQL session wrapped in an outer rolled-back transaction.

    Ensures tests exercise real PostgreSQL column constraints without modifying
    or deleting any existing database records.
    """
    connection = engine.connect()
    outer_tx = connection.begin()
    TestingSession = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=connection,
        join_transaction_mode="create_savepoint",
    )
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


@pytest.fixture()
def test_registry(tmp_path):
    """Provide an isolated MappingRegistry per test."""
    return MappingRegistry(storage_path=tmp_path / "mappings.json")


@pytest.fixture()
def test_user(db_session) -> User:
    """Create an isolated owner user inside the rolled-back transaction."""
    user = User(
        username="pytest_owner_user",
        email="pytest_owner_user@example.com",
        hashed_password=pwd_context.hash("OwnerTestPass123!"),
    )
    db_session.add(user)
    db_session.flush()
    return user


@pytest.fixture()
def other_user(db_session) -> User:
    """Create a second isolated user to verify tenant/ownership isolation."""
    user = User(
        username="pytest_other_user",
        email="pytest_other_user@example.com",
        hashed_password=pwd_context.hash("OtherTestPass456!"),
    )
    db_session.add(user)
    db_session.flush()
    return user


@pytest.fixture()
def auth_headers(test_user) -> dict[str, str]:
    token, _ = create_access_token(test_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def other_auth_headers(other_user) -> dict[str, str]:
    token, _ = create_access_token(other_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def test_application(db_session, test_user) -> Application:
    """Create an isolated application row owned by test_user."""
    app_row = Application(
        name="Pytest Parser App",
        description="Temporary application for automated tests",
        user_id=test_user.id,
    )
    db_session.add(app_row)
    db_session.flush()
    return app_row


@pytest.fixture()
def client(db_session, test_registry, auth_headers):
    """
    Authenticated FastAPI TestClient wired to the isolated DB session
    and mapping registry for backward-compatible endpoint tests.
    """

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_mapping_registry] = lambda: test_registry
    with TestClient(app, headers=auth_headers) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def anon_client(db_session, test_registry):
    """Unauthenticated FastAPI TestClient for explicit auth/API-key tests."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_mapping_registry] = lambda: test_registry
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
