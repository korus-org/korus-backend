"""초기 시스템 관리자 및 시연용 직원 계정을 생성하거나 갱신합니다.

비밀번호가 포함된 계정 목록은 Git에서 제외된 `data/users.json`에 두고 실행합니다.
다시 실행하면 이름, 직위, 시스템 관리자 여부, 비밀번호, 활성 상태를 맞추고 로그인 잠금을 풉니다.

예시 JSON (`data/users.json`):
[
  {
    "username": "admin",
    "name": "시스템 관리자",
    "password": "change-me-at-least-8-chars",
    "role_code": null,
    "is_admin": true,
    "is_active": true
  },
  {
    "username": "tech.lead",
    "name": "홍길동",
    "password": "change-me-at-least-8-chars",
    "role_code": "technical_manager",
    "is_admin": false,
    "is_active": true
  }
]

실행:
    uv run python -m scripts.create_users
    uv run python -m scripts.create_users --file data/users.json
"""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import now
from app.core.config import get_settings
from app.db.session import close_engine, get_session_factory
from app.db.tables.auth import Role, User
from app.features.auth.passwords import hash_password

DEFAULT_USERS_FILE = Path("data/users.json")


@dataclass(frozen=True)
class UserSeedInput:
    """초기화할 직원 계정 1건의 입력 정보입니다."""

    username: str
    name: str
    password: str
    role_code: str | None = None
    is_admin: bool = False
    is_active: bool = True


def _parse_user_seed(item: dict[str, Any]) -> UserSeedInput:
    username = str(item["username"]).strip()
    name = str(item["name"]).strip()
    password = str(item["password"])
    if not username or not name or len(password) < 8:
        raise ValueError(
            "각 계정에는 username, name, 8자 이상의 password가 필요합니다."
        )
    raw_role_code = item.get("role_code")
    role_code = None if raw_role_code in (None, "") else str(raw_role_code).strip()
    return UserSeedInput(
        username=username,
        name=name,
        password=password,
        role_code=role_code,
        is_admin=bool(item.get("is_admin", False)),
        is_active=bool(item.get("is_active", True)),
    )


def create_or_update_users(
    db: Session,
    entries: list[UserSeedInput],
    *,
    max_concurrency: int = 2,
) -> tuple[int, int]:
    """계정 목록을 DB에 멱등하게 생성·갱신하고 (생성 건수, 갱신 건수)를 반환합니다."""
    role_map = {role.code: role.id for role in db.scalars(select(Role)).all()}
    created_count = 0
    updated_count = 0
    current_time = now()

    for entry in entries:
        role_id: int | None = None
        if entry.role_code is not None:
            role_id = role_map.get(entry.role_code)
            if role_id is None:
                raise ValueError(
                    f"roles 테이블에 없는 직위 코드입니다: {entry.role_code}"
                )

        password_hash = hash_password(entry.password, max_concurrency=max_concurrency)
        existing = db.scalar(select(User).where(User.username == entry.username))
        if existing is None:
            db.add(
                User(
                    username=entry.username,
                    name=entry.name,
                    role_id=role_id,
                    is_admin=entry.is_admin,
                    password_hash=password_hash,
                    is_active=entry.is_active,
                    failed_login_count=0,
                    lock_expires_at=None,
                    created_at=current_time,
                    updated_at=current_time,
                )
            )
            created_count += 1
        else:
            existing.name = entry.name
            existing.role_id = role_id
            existing.is_admin = entry.is_admin
            existing.password_hash = password_hash
            existing.is_active = entry.is_active
            existing.failed_login_count = 0
            existing.lock_expires_at = None
            existing.updated_at = current_time
            updated_count += 1

    db.commit()
    return created_count, updated_count


def load_user_seeds(file_path: Path) -> list[UserSeedInput]:
    """JSON 파일에서 계정 목록을 읽어 검증합니다."""
    raw = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError("계정 목록 JSON은 배열 형태여야 합니다.")
    return [_parse_user_seed(item) for item in raw]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="초기 시스템 관리자 및 시연용 직원 계정을 생성·갱신합니다."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_USERS_FILE,
        help=f"계정 목록 JSON 파일 경로 (기본값: {DEFAULT_USERS_FILE})",
    )
    args = parser.parse_args()

    entries = load_user_seeds(args.file)
    settings = get_settings()
    with get_session_factory()() as session:
        created_count, updated_count = create_or_update_users(
            session,
            entries,
            max_concurrency=settings.auth_password_max_concurrency,
        )
    print(f"계정 동기화 완료: 생성 {created_count}건, 갱신 {updated_count}건")


if __name__ == "__main__":
    try:
        main()
    finally:
        close_engine()
