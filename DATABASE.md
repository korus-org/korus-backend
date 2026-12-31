# 데이터베이스 설계·마이그레이션 규칙

여러 사람과 에이전트가 기능별로 테이블을 나눠 작업해도 스키마가 충돌하지 않도록, 표 정의·컬럼 타입·Alembic 마이그레이션 기준을 하나로 맞춘다. 본보기는 `app/db/tables/files.py`와 `migrations/versions/`다.

## 1. 표 모델 파일 위치와 이름

- 모든 SQLAlchemy 표 모델은 `app/db/tables/<기능>.py`에 둔다. 기능 폴더(`app/features/`) 안에 표 클래스를 만들지 않는다.
- `app/db/base.py`의 `Base`를 상속하고 SQLAlchemy 2.0 스타일(`Mapped`, `mapped_column`)로 적는다.
- `app/db/tables/__init__.py`에는 폴더 설명 문자열만 적는다. `migrations/env.py`가 `app/db/tables/` 아래 모듈을 자동 탐색하므로 별도 import 등록은 필요 없다.
- `app/db/` 안에서는 `app.features`를 import하지 않는다(`ruff`의 `TID251` 규칙).

| 대상 | 규칙 | 예 |
| --- | --- | --- |
| 표 이름 (`__tablename__`) | 소문자 `snake_case`, 복수형 | `stored_files`, `lab_tests`, `readings` |
| 표 클래스 | 단수형 `PascalCase` | `StoredFile`, `LabTest`, `Reading` |
| 컬럼 이름 | 소문자 `snake_case`, 업무 용어 통일 | `file_size_bytes`, `uploaded_by`, `created_at` |

## 2. 컬럼 타입 표준 (PostgreSQL 16)

다른 팀원이 만든 표와 나중에 외래키로 연결할 때 타입이 어긋나지 않도록 아래 타입을 기본으로 쓴다.

| 용도 | SQLAlchemy 타입 | PostgreSQL 타입 | 규칙과 이유 |
| --- | --- | --- | --- |
| 기본키 (`id`) | `BigInteger` (`primary_key=True, autoincrement=True`) | `BIGSERIAL` / `BIGINT` | 모든 표의 PK를 `BigInteger`로 통일해 FK 타입 불일치를 막는다 |
| 외래키 (`*_id`, `*_by`) | `BigInteger` + `ForeignKey(...)` | `BIGINT` | 대상 표의 PK와 같은 타입을 쓴다. 참조 대상 표(`users` 등)가 아직 없으면 `BigInteger, nullable=True`로 먼저 두고 표 도입 시 FK 마이그레이션을 추가한다 |
| 시각 (`*_at`) | `DateTime(timezone=True)` | `TIMESTAMPTZ` | 기본값은 `app.core.clock.now`를 쓴다. `timezone=False`는 금지. API 응답 직렬화 시 `.astimezone(KST)`로 `+09:00`을 보장한다 |
| 날짜 (`*_date`) | `Date` | `DATE` | 오늘 날짜 기본값은 `app.core.clock.today`를 쓴다 |
| 정밀 측정·계산 수치 | `Numeric(18, 6)` 등 (`Decimal`) | `NUMERIC` | 두께·불확도·온습도 등 오차가 허용되지 않는 수치에 `Float`를 쓰지 않는다 |
| 근사 소수 (신뢰도·좌표 비율) | `Float` | `DOUBLE PRECISION` | OCR 신뢰도(`0.0~1.0`), 정규화 좌표처럼 근사 소수에만 쓴다 |
| 짧은 문자열 (코드·상태·MIME·번호) | `String(n)` | `VARCHAR(n)` | 길이를 명시한다. 예: 상태 `String(32)`, MIME `String(100)`, 저장 키 `String(255)` |
| 긴 문자열 (본문·사유·규정 절) | `Text` | `TEXT` | 길이를 미리 정하기 어려운 서술형 글에 쓴다 |
| 상태·직위 등 정해진 값 | `String(32)` + Python `StrEnum` | `VARCHAR(32)` | PostgreSQL 네이티브 `ENUM`은 값 추가·수정 마이그레이션이 까다로우므로 쓰지 않는다. 값은 영어 소문자로 통일한다 |
| 구조화 JSON (좌표 배열 등) | `JSONB` (`sqlalchemy.dialects.postgresql`) | `JSONB` | 단순 `JSON` 대신 조회·인덱스에 유리한 `JSONB`를 쓴다 |
| 참/거짓 (`is_*`, `has_*`, `needs_*`) | `Boolean` (`nullable=False`) | `BOOLEAN` | 가능한 `nullable=False`와 명확한 기본값을 둔다 |
| 벡터 임베딩 (RAG) | `Vector(차원)` (`pgvector.sqlalchemy`) | `vector(n)` | 임베딩 모델 확정 후 차원을 명시한다 |
| 파일 바이너리 | DB 저장 금지 | — | `LargeBinary`(`BYTEA`) 대신 `app/core/storage.py`에 저장하고 `stored_files.id`를 참조한다 |

## 3. 컬럼 접미사·제약·인덱스

- 접미사 규칙은 [AGENTS.md](AGENTS.md#이름-짓기)와 맞춘다: 업무 번호 `_no`, 외래키 `_id`, 날짜 `_date`, 시각 `_at`, 행위자 `_by`, 개수 `_count`, 단위 `_bytes`·`_um`·`_c`·`_seconds`.
- 외래키 `ondelete` 정책을 반드시 명시한다.
  - **부모와 생명주기가 같은 자식 데이터** (예: 보고서의 측정값): `ondelete="CASCADE"`
  - **선택적 근거·첨부 참조** (부모 삭제 시 연결만 끊기): `ondelete="SET NULL"` (`nullable=True` 필수)
  - **승인·감사·이력 등 임의 삭제를 막아야 하는 참조**: `ondelete="RESTRICT"`
- 외래키 컬럼, 업무 번호(`*_no`), 주요 검색·정렬 조건 컬럼에는 인덱스(`index=True` 또는 `sa.Index`)를 둔다.
- 중복을 허용하지 않는 업무 키(`storage_key`, `intake_no`, `regulation_no + revision_no` 등)에는 `UniqueConstraint`를 건다.

## 4. Alembic 마이그레이션 규칙

- 스키마 생성·변경은 항상 Alembic(`migrations/`)으로 관리한다. 앱 코드에서 `Base.metadata.create_all()`을 호출하지 않는다.
- 표를 추가하거나 수정할 때의 순서:
  1. `app/db/tables/<기능>.py` 작성 또는 수정
  2. `uv run alembic revision --autogenerate -m "<짧은 영어 설명>"` 실행
  3. `migrations/versions/`에 생성된 파일을 직접 읽고 검수
     - 컬럼 이름 변경이 `drop_column` + `add_column`으로 생성되지 않았는지 확인 (필요하면 `op.alter_column(..., new_column_name=...)`으로 수정)
     - `downgrade()`가 `upgrade()`를 안전하게 되돌리는지 확인
     - `uv run ruff check .`와 `uv run ruff format --check .` 통과 확인
  4. 로컬 PostgreSQL(`docker compose up -d`)에서 `uv run alembic upgrade head`와 `uv run alembic check`로 실제 적용 검증
  5. 모델 코드와 마이그레이션 파일을 같은 PR에 함께 커밋
- **이미 `develop`에 병합된 마이그레이션 파일은 절대 수정하지 않는다.** 변경이 필요하면 새 마이그레이션 파일을 추가한다.
- **Head 분기 금지**: `tests/unit/db/test_migrations.py`의 `test_alembic_has_single_head`가 CI에서 head가 1개인지 검사한다. 다른 PR이 먼저 머지돼 충돌이 나면 최신 `develop`을 반영한 뒤 내 마이그레이션 파일의 `down_revision`을 최신 리비전으로 이어 맞춘다.
- **시드·테스트 데이터 분리**: 가상 직원, 시연용 시험 기록 같은 데이터는 `migrations/`가 아니라 `scripts/`에 둔다. 운영 DB에 테스트 데이터가 섞이지 않게 하기 위해서다. 단, 기본 `roles`처럼 앱 동작에 필수적인 시스템 기준 코드는 마이그레이션에서 멱등하게(`ON CONFLICT DO NOTHING`) 시드할 수 있다.

## 5. 트랜잭션·보안 규칙

- `app/db/session.py`의 `hide_parameters=True`를 유지해 SQL 로그·오류에 의뢰자 정보나 입력값이 남지 않게 한다.
- 외부 저장소(`app/core/storage.py`)와 DB에 함께 쓸 때는 DB 커밋 실패 시 `db.rollback()`과 저장소 정리(`storage.delete_file(...)`)를 함께 실행해 고아 파일이 남지 않게 한다.
- `alembic.ini`에는 DB 접속 URL이나 비밀번호를 적지 않는다. `migrations/env.py`가 `.env`의 `DATABASE_URL`을 읽는다.
