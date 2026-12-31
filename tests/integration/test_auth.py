"""실제 PostgreSQL에서 회원가입·로그인·쿠키 인증·직위 실시간 반영·초기 계정 스크립트를 검증합니다."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.db.session import close_engine, get_session_factory
from app.db.tables.auth import Role, RoleCode, User
from app.main import app
from scripts.create_users import UserSeedInput, create_or_update_users

ROOT = Path(__file__).resolve().parents[2]
TEST_SECRET = "integration-test-jwt-secret-key-32bytes!"

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="실제 PostgreSQL 컨테이너가 켜진 상태에서 RUN_DB_TESTS=1로 실행합니다.",
    ),
]


@pytest.fixture
def auth_db_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, list[str]]]:
    close_engine()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    created_usernames: list[str] = []

    test_settings = Settings(
        _env_file=None,
        jwt_secret_key=SecretStr(TEST_SECRET),
        auth_cookie_secure=False,
    )
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: test_settings)

    with TestClient(app) as client:
        yield client, created_usernames

    if created_usernames:
        with get_session_factory()() as session:
            session.execute(delete(User).where(User.username.in_(created_usernames)))
            session.commit()
    close_engine()


def test_default_six_roles_are_seeded_by_migration(
    auth_db_client: tuple[TestClient, list[str]],
) -> None:
    _client, _usernames = auth_db_client
    with get_session_factory()() as session:
        roles = session.scalars(select(Role).order_by(Role.display_order)).all()

    codes = {role.code for role in roles}
    expected = {role.value for role in RoleCode}
    assert expected <= codes
    for role in roles:
        if role.code in expected:
            assert role.is_system is True
            assert role.is_active is True


def test_signup_login_me_live_role_update_and_logout_flow(
    auth_db_client: tuple[TestClient, list[str]],
) -> None:
    client, created_usernames = auth_db_client
    username = f"it.{uuid.uuid4().hex[:10]}"
    created_usernames.append(username)

    signup = client.post(
        "/api/v1/auth/signup",
        json={"username": username, "password": "password-1234", "name": "통합시험"},
    )
    assert signup.status_code == 201
    assert signup.json()["role"] is None
    assert signup.json()["is_admin"] is False

    duplicate = client.post(
        "/api/v1/auth/signup",
        json={"username": username, "password": "password-1234", "name": "통합시험"},
    )
    assert duplicate.status_code == 409

    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "password-1234"},
    )
    assert login.status_code == 200
    assert login.json()["role"] is None

    me_before = client.get("/api/v1/auth/me")
    assert me_before.status_code == 200
    assert me_before.json()["role"] is None

    # DB에서 직위를 배정하면 재로그인 없이 다음 /auth/me 요청부터 즉시 반영됩니다.
    with get_session_factory()() as session:
        tech_role = session.scalar(
            select(Role).where(Role.code == RoleCode.TECHNICAL_MANAGER.value)
        )
        assert tech_role is not None
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        user.role_id = tech_role.id
        session.commit()

    me_after_role = client.get("/api/v1/auth/me")
    assert me_after_role.status_code == 200
    assert me_after_role.json()["role"]["code"] == RoleCode.TECHNICAL_MANAGER.value

    # 계정을 비활성화하면 재로그인 없이 즉시 401로 차단됩니다.
    with get_session_factory()() as session:
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        user.is_active = False
        session.commit()

    assert client.get("/api/v1/auth/me").status_code == 401

    logout = client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_create_users_script_is_idempotent_and_unlocks_account(
    auth_db_client: tuple[TestClient, list[str]],
) -> None:
    _client, created_usernames = auth_db_client
    admin_username = f"adm.{uuid.uuid4().hex[:8]}"
    created_usernames.append(admin_username)

    with get_session_factory()() as session:
        created, updated = create_or_update_users(
            session,
            [
                UserSeedInput(
                    username=admin_username,
                    name="초기 관리자",
                    password="admin-password-123",
                    role_code=None,
                    is_admin=True,
                )
            ],
            max_concurrency=1,
        )
        assert (created, updated) == (1, 0)

        user = session.scalar(select(User).where(User.username == admin_username))
        assert user is not None
        user.failed_login_count = 5
        session.commit()

        created_again, updated_again = create_or_update_users(
            session,
            [
                UserSeedInput(
                    username=admin_username,
                    name="갱신 관리자",
                    password="admin-password-456",
                    role_code=RoleCode.QUALITY_MANAGER.value,
                    is_admin=True,
                )
            ],
            max_concurrency=1,
        )
        assert (created_again, updated_again) == (0, 1)

        refreshed = session.scalar(select(User).where(User.username == admin_username))
        assert refreshed is not None
        assert refreshed.name == "갱신 관리자"
        assert refreshed.failed_login_count == 0
        assert refreshed.is_admin is True
        assert refreshed.role_id is not None
