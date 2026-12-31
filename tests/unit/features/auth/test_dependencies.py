import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app.db.tables.auth import RoleCode
from app.features.auth.dependencies import (
    AdminUser,
    AssignedRoleUser,
    get_current_user,
    require_role,
)
from app.features.auth.schemas import RoleSummaryResponse, UserResponse


def _build_test_app(user: UserResponse) -> FastAPI:
    test_app = FastAPI()
    router = APIRouter()

    @router.get("/admin-only")
    def admin_only(current: AdminUser) -> UserResponse:
        return current

    @router.get("/assigned-only")
    def assigned_only(current: AssignedRoleUser) -> UserResponse:
        return current

    @router.get(
        "/tech-only",
        dependencies=[Depends(require_role(RoleCode.TECHNICAL_MANAGER))],
    )
    def tech_only() -> dict[str, str]:
        return {"ok": "tech"}

    @router.get(
        "/tech-or-admin",
        dependencies=[
            Depends(require_role(RoleCode.TECHNICAL_MANAGER, allow_admin=True))
        ],
    )
    def tech_or_admin() -> dict[str, str]:
        return {"ok": "tech-or-admin"}

    @router.get(
        "/custom-role",
        dependencies=[Depends(require_role("calibration_manager"))],
    )
    def custom_role() -> dict[str, str]:
        return {"ok": "custom"}

    test_app.include_router(router)
    test_app.dependency_overrides[get_current_user] = lambda: user
    return test_app


def _make_user(
    *,
    is_admin: bool = False,
    role_code: str | None = None,
    role_name: str = "직위",
) -> UserResponse:
    role = (
        None
        if role_code is None
        else RoleSummaryResponse(id=1, code=role_code, name=role_name)
    )
    return UserResponse(
        id=10,
        username="tester",
        name="홍길동",
        is_admin=is_admin,
        role=role,
    )


def test_require_admin_allows_admin_and_blocks_non_admin() -> None:
    admin_client = TestClient(_build_test_app(_make_user(is_admin=True)))
    assert admin_client.get("/admin-only").status_code == 200

    operator_client = TestClient(
        _build_test_app(_make_user(role_code=RoleCode.QUALIFIED_OPERATOR))
    )
    assert operator_client.get("/admin-only").status_code == 403


def test_require_assigned_role_blocks_unassigned_even_if_admin() -> None:
    unassigned_client = TestClient(_build_test_app(_make_user()))
    assert unassigned_client.get("/assigned-only").status_code == 403

    admin_without_role_client = TestClient(_build_test_app(_make_user(is_admin=True)))
    assert admin_without_role_client.get("/assigned-only").status_code == 403

    assigned_client = TestClient(
        _build_test_app(_make_user(role_code=RoleCode.QUALIFIED_OPERATOR))
    )
    assert assigned_client.get("/assigned-only").status_code == 200


def test_require_role_checks_business_role_and_allow_admin_policy() -> None:
    tech_client = TestClient(
        _build_test_app(_make_user(role_code=RoleCode.TECHNICAL_MANAGER))
    )
    assert tech_client.get("/tech-only").status_code == 200

    operator_client = TestClient(
        _build_test_app(_make_user(role_code=RoleCode.QUALIFIED_OPERATOR))
    )
    assert operator_client.get("/tech-only").status_code == 403

    # 기본값(allow_admin=False)에서는 시스템 관리자라도 해당 업무 직위가 없으면 차단합니다.
    admin_client = TestClient(_build_test_app(_make_user(is_admin=True)))
    assert admin_client.get("/tech-only").status_code == 403
    assert admin_client.get("/tech-or-admin").status_code == 200

    # 추후 roles 테이블에 추가될 동적 직위 코드 문자열도 그대로 지원합니다.
    custom_client = TestClient(
        _build_test_app(_make_user(role_code="calibration_manager"))
    )
    assert custom_client.get("/custom-role").status_code == 200


def test_require_role_empty_codes_raises_value_error() -> None:
    with pytest.raises(ValueError):
        require_role()
