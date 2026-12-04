import os
import tempfile
import pytest

# When running locally without CI_USE_EXTERNAL_DB=true, isolate tests from backend/.env
# so we never mutate a developer's local or RDS database.
_TEMP_DB_FILE = None
if os.environ.get("CI_USE_EXTERNAL_DB") != "true":
    _fd, _TEMP_DB_FILE = tempfile.mkstemp(prefix="theoria_test_", suffix=".db")
    os.close(_fd)
    os.environ["DATABASE_URL"] = f"sqlite:///{_TEMP_DB_FILE}"
    os.environ["NEO4J_ENABLED"] = "false"
    os.environ.setdefault("SECRET_KEY", "test_secret_key_for_ci_system_tests_32chars")

from app.main import app, health_check  # noqa: E402
from app.db.session import SessionLocal, init_db, engine  # noqa: E402
from app.api.deps import get_current_user  # noqa: E402
from app.api.v1.endpoints.auth import signup, login, refresh  # noqa: E402
from app.api.v1.endpoints.users import read_current_user  # noqa: E402
from app.api.v1.endpoints.engine import get_user_usage_endpoint  # noqa: E402
from app.api.v1.endpoints.graph import get_graph_visualization_endpoint  # noqa: E402
from app.schemas.auth import UserSignup, UserLogin, RefreshTokenRequest  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    init_db()
    yield
    engine.dispose()
    if _TEMP_DB_FILE and os.path.exists(_TEMP_DB_FILE):
        try:
            os.remove(_TEMP_DB_FILE)
        except OSError:
            pass


def test_health_endpoint():
    body = health_check()
    assert body["status"] == "ok"
    assert body["service"] == "Theoria AI Engine API"
    assert "version" in body


def test_openapi_schema_routes_registered():
    schema = app.openapi()
    paths = schema.get("paths", {})
    assert "/health" in paths
    assert "/api/v1/health" in paths
    assert "/api/v1/auth/signup" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/auth/refresh" in paths
    assert "/api/v1/users/me" in paths
    assert "/api/v1/engine/generate" in paths
    assert "/api/v1/engine/usage" in paths
    assert "/api/v1/graph/visualization" in paths


def test_auth_signup_login_me_usage_and_refresh_flow():
    email = f"ci_user_{os.getpid()}@example.com"
    password = "StrongPassword123!"

    with SessionLocal() as db:
        signup_token = signup(
            UserSignup(email=email, password=password, full_name="CI Test User"),
            db=db,
        )
        assert signup_token.access_token
        assert signup_token.refresh_token
        assert signup_token.user.email == email

        login_token = login(
            UserLogin(email=email, password=password),
            db=db,
        )
        assert login_token.access_token

        current_user = get_current_user(token=login_token.access_token, db=db)
        me = read_current_user(current_user=current_user)
        assert me.email == email

        usage = get_user_usage_endpoint(db=db, current_user=current_user)
        assert usage.usage_count == 0

        refreshed = refresh(
            RefreshTokenRequest(refresh_token=login_token.refresh_token),
            db=db,
        )
        assert refreshed.access_token


def test_graph_visualization_graceful_fallback():
    vis = get_graph_visualization_endpoint(center_concept=None, current_user=None)
    assert isinstance(vis.nodes, list)
    assert isinstance(vis.edges, list)
