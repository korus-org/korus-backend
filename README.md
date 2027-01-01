# korus-backend

korus 백엔드 API 서버입니다. Python 3.13과 [FastAPI](https://fastapi.tiangolo.com/ko/)를 쓰고, 패키지는 [uv](https://docs.astral.sh/uv/)로 관리합니다.

현재 서비스 버전은 `0.1.0`입니다. 버전은 `pyproject.toml`의 `version`에서 관리합니다.

## 처음 세팅하기

아무것도 설치되지 않은 컴퓨터를 기준으로 설명합니다. Python은 uv가 알아서 받아 오므로 따로 설치하지 않아도 됩니다.

명령어는 터미널에 한 줄씩 붙여 넣고 Enter를 누릅니다.

- **Windows**: 시작 메뉴에서 `PowerShell`을 검색해 엽니다.
- **macOS**: `Cmd + Space`를 누르고 `터미널`을 검색해 엽니다.

### 1. Git 설치

Git은 코드를 내려받고 변경 이력을 관리하는 도구입니다.

**Windows**

```powershell
winget install --id Git.Git -e
```

`winget`을 찾을 수 없다고 나오면 [Git 다운로드 페이지](https://git-scm.com/downloads)에서 설치 파일을 받아 기본 설정으로 설치합니다.

**macOS**

```bash
xcode-select --install
```

설치 창이 뜨면 **설치**를 누르고 끝날 때까지 기다립니다. 이미 설치됐다는 메시지가 나오면 넘어가도 됩니다.

### 2. uv 설치

uv는 Python과 필요한 라이브러리를 설치해 주는 도구입니다.

**Windows**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**macOS**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 3. 설치 확인

**터미널을 완전히 닫았다가 새로 연 뒤** 확인합니다. 새로 열어야 방금 설치한 명령어를 찾을 수 있습니다.

```bash
git --version
uv --version
```

두 명령 모두 버전 번호가 나오면 됩니다.

### 4. 코드 내려받기

코드를 둘 폴더로 이동한 뒤 실행합니다. 아래는 홈 폴더에 받는 예시입니다.

```bash
cd ~
git clone https://github.com/korus-org/korus-backend.git
cd korus-backend
git switch develop
```

개발 중인 최신 코드는 `develop` 브랜치에 있습니다. 이후 명령은 모두 이 `korus-backend` 폴더 안에서 실행합니다.

### 5. 라이브러리 설치

```bash
uv sync
```

Python 3.13이 없으면 함께 내려받고, 프로젝트 전용 가상환경(`.venv` 폴더)에 라이브러리를 설치합니다. 앞에 `uv run`을 붙이면 이 가상환경에서 실행되므로 가상환경을 직접 켤 필요가 없습니다.

### 6. 환경 설정 파일(`.env`) 만들기

예시 파일을 복사합니다.

**Windows**

```powershell
Copy-Item .env.example .env
```

**macOS**

```bash
cp .env.example .env
```

로컬 개발은 복사한 그대로 시작할 수 있습니다. `.env`는 Git에 올라가지 않습니다.

| 변수 | 적는 때 |
| --- | --- |
| `CLOVA_OCR_API_URL`, `CLOVA_OCR_SECRET_KEY` | OCR을 쓸 때만 적습니다. 값은 팀원에게 따로 받고, 저장소·이슈·PR에는 올리지 않습니다. |
| `DATABASE_URL` | 기본 Docker DB를 쓰면 주석으로 둡니다. |
| `POSTGRES_PORT` | 5432 포트가 겹칠 때만 바꿉니다([문제가 생겼을 때](#문제가-생겼을-때) 참고). |

이미 `.env`를 만들었다면 `DATABASE_URL=`처럼 값이 빈 줄이 있는지 확인하고 지웁니다. 이 줄이 있으면 DB 연결이 꺼져 `/health/db`가 `disabled`를 보여 줍니다.

### 7. 로컬 DB 켜기

[Docker Desktop](https://docs.docker.com/get-started/get-docker/)을 설치하고 실행한 뒤 아래 명령을 실행합니다. DB가 필요 없는 작업이면 건너뜁니다.

```bash
docker compose up -d
```

### 8. 서버 실행

```bash
uv run fastapi dev
```

서버가 켜지면 브라우저에서 아래 주소를 엽니다.

| 주소 | 내용 |
| --- | --- |
| <http://127.0.0.1:8000/health> | `{"status":"ok"}`가 보이면 성공입니다. |
| <http://127.0.0.1:8000/health/db> | 로컬 PostgreSQL(`docker compose up -d`)과 `pgvector` 연결 상태를 확인합니다. |
| <http://127.0.0.1:8000/docs> | API 문서입니다. 브라우저에서 API를 직접 호출해 볼 수 있습니다. |

코드를 저장하면 서버가 자동으로 다시 시작됩니다. 서버를 끄려면 터미널에서 `Ctrl + C`를 누릅니다.

## PostgreSQL · Docker 실행 (개발용 / 배포용)

- **개발용 (`compose.yaml`)**: 빠른 핫 리로드와 IDE 디버깅을 위해 앱은 로컬(`uv run fastapi dev`)에서 실행하고, **PostgreSQL 16 + pgvector만 Docker로 실행**합니다.
  ```bash
  docker compose up -d
  uv run alembic upgrade head
  uv run fastapi dev
  ```
  <http://127.0.0.1:8000/health/db>에서 `{"status":"ok","is_pgvector_enabled":true}`가 나오면 DB 연동 완료입니다. 다 썼으면 `docker compose down`으로 끕니다.

### Swagger에서 OCR과 측정값 저장 확인하기

1. 위 명령으로 DB와 서버를 켭니다. OCR을 실제로 부르려면 `.env`에 `CLOVA_OCR_API_URL`과 `CLOVA_OCR_SECRET_KEY`를 넣습니다. 없으면 OCR API만 503을 돌려줍니다.
2. 다른 터미널에서 `uv run python -m scripts.create_sample_report`를 실행해 연습용 보고서를 만들고, 출력된 `report_id`를 적어 둡니다.
3. <http://127.0.0.1:8000/docs>의 **보고서**에서 `POST /api/v1/reports/ocr` → `POST /api/v1/reports/{report_id}/readings` → `GET /api/v1/reports/{report_id}/readings` 순서로 호출합니다.

### DB 마이그레이션 (Alembic)

테이블 구조 변경은 `migrations/` 아래 파일로 버전 관리합니다. 표·컬럼 타입과 마이그레이션 상세 규칙은 [DATABASE.md](DATABASE.md)를 따릅니다.

1. **최신 변경 반영 (`git pull` 후)**: 로컬 PostgreSQL을 켠 상태에서 `uv run alembic upgrade head`를 실행합니다.
2. **새 테이블·컬럼 추가 시**: `app/db/tables/<기능>.py`에 모델을 정의한 뒤 `uv run alembic revision --autogenerate -m "설명"`으로 마이그레이션 파일을 만들고, 생성된 파일을 눈으로 확인한 뒤 `uv run alembic upgrade head`로 검증해 함께 커밋합니다.
3. **주의사항**: 이미 `develop`에 병합된 마이그레이션 파일은 수정하지 않고 새 파일을 추가합니다. 동시 작업으로 head가 2개 이상 생기면 단위 테스트(`test_alembic_has_single_head`)가 실패하므로 최신 `develop` 리비전 뒤에 `down_revision`을 이어 맞춥니다.

- **배포용 (`Dockerfile` + `compose.prod.yaml`)**: 서버 배포 시에는 앱까지 컨테이너 이미지로 빌드해 함께 실행합니다. 운영에서는 `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` 환경변수가 필수이며, DB 포트는 외부에 열리지 않습니다. (AWS RDS 등 외부 DB를 쓸 때는 `DATABASE_URL`을 지정합니다.)
  ```bash
  docker compose -f compose.yaml -f compose.prod.yaml up -d --build
  ```
  `migrate` 컨테이너가 DB 표를 먼저 최신으로 맞춘 뒤 앱이 켜집니다. Swagger는 <http://127.0.0.1:8000/docs>에서 엽니다.

### AWS 서버에서 실행하기

AWS에서는 앱 서버와 모니터링 서버가 나뉘어 있고, 서버마다 쓰는 Compose 파일이 다릅니다. 평소에는 배포 스크립트(`korus-infra`의 `scripts/ssm-deploy.sh`)가 실행하므로 직접 입력할 일은 없습니다.

| 서버 | 실행하는 것 | 명령 |
| --- | --- | --- |
| 앱 | FastAPI, Alloy | `docker compose -f compose.server.yaml up -d --remove-orphans` |
| 모니터링 | Prometheus, Grafana, Loki | `monitoring/`에서 `docker compose -f compose.yaml -f compose.server.yaml -f compose.logs.yaml -f compose.logs.server.yaml up -d --remove-orphans --force-recreate` |

앱 서버의 Alloy가 FastAPI 로그를 모니터링 서버의 Loki로 보냅니다. 앱 서버가 교체돼도 이미 보낸 로그는 7일 동안 남습니다. 모니터링 서버가 멈추면 다시 켜진 뒤 이어서 보냅니다. 다만 그동안 로그가 10MB 넘게 쌓이면 일부가 빠질 수 있습니다.

서버에 필요한 환경 변수입니다. 필수 값이 없으면 실행되지 않습니다.

| 서버 | 이름 | 값 |
| --- | --- | --- |
| 앱 | `BACKEND_IMAGE` (필수) | ECR 이미지 주소. `<ECR 주소>@sha256:...`처럼 다이제스트로 적습니다. |
| 앱 | `CORS_ALLOW_ORIGINS` (필수) | 화면 주소. 예: `https://app.example.com` |
| 앱 | `LOKI_URL` (필수) | 모니터링 서버의 사설 주소. 예: `http://10.42.10.10:3100` |
| 앱 | `EC2_INSTANCE_ID` (필수) | 어느 서버의 로그인지 구분하는 값 |
| 앱 | `DATABASE_URL` | 비워 두면 DB를 쓰지 않습니다. 이때 `/health/db`는 `{"status":"disabled"}`와 200을 돌려주고, DB 장애는 503을 돌려줍니다. |
| 앱 | `JWT_SECRET_KEY` | 로그인 JWT(HS256) 서명용 비밀키(32바이트 이상). 운영 서버에서는 `AUTH_COOKIE_SECURE=true`가 고정됩니다. |
| 앱 | `CLOVA_OCR_API_URL`, `CLOVA_OCR_SECRET_KEY` | OCR을 쓸 때 넣습니다. |
| 앱 | `STORAGE_BACKEND`, `STORAGE_S3_BUCKET`, `STORAGE_S3_REGION` | 공용 파일 저장소 설정입니다. 운영에서 S3를 쓸 때 `STORAGE_BACKEND=s3`와 버킷을 지정합니다. |
| 모니터링 | `GRAFANA_ADMIN_PASSWORD`, `DISCORD_WEBHOOK_URL` (필수) | Grafana 관리자 암호와 알림을 보낼 웹훅 주소 |
| 모니터링 | `GRAFANA_ROOT_URL` | 알림 메시지의 링크에 쓰는 주소. 예: `https://monitor.example.com/` |

앱에 새 환경 변수를 추가하면 `compose.server.yaml`의 `environment`에도 적습니다. 적지 않으면 서버의 앱에 전달되지 않습니다.

### 자동 배포

`develop`을 `main`에 병합하면 [배포 워크플로](.github/workflows/deploy.yml)가 이미지를 ECR에 올리고 앱 서버와 모니터링 서버를 차례로 배포합니다. 새 버전이 정상으로 뜨지 않으면 직전 버전으로 되돌립니다. 수동으로 다시 배포하려면 Actions 탭 → **배포** → **Run workflow**에서 `main`을 고릅니다.

아래 설정을 저장소의 Settings → Secrets and variables → Actions에 넣어야 배포가 시작됩니다. `DEPLOY_ENVIRONMENT`가 없으면 워크플로는 건너뜁니다. AWS 쪽 역할과 서버는 `korus-infra`에서 아직 만드는 중이므로, 만들어지기 전에는 넣지 않습니다.

| 종류 | 이름 | 값 |
| --- | --- | --- |
| Variable | `DEPLOY_ENVIRONMENT` | `dev` 또는 `demo` |
| Variable | `AWS_REGION` | 예: `ap-southeast-2` |
| Secret | `AWS_DEPLOY_ROLE_ARN` | 배포에 쓰는 IAM 역할의 ARN |
| Secret | `DEPLOY_BUCKET` | 배포 번들을 올릴 S3 버킷 이름 |
| Secret | `DEPLOY_DISCORD_WEBHOOK_URL` | 배포 결과를 알릴 디스코드 웹훅. 없으면 알리지 않습니다. 서버 장애 알림과 다른 채널을 씁니다. |

서버로 보내는 파일은 [`build_bundles.py`](.github/scripts/build_bundles.py)가 고릅니다. compose 파일에 새 설정 파일이나 필수 환경 변수를 추가해 배포할 수 없게 되면 `tests/integration/test_deploy_bundles.py`가 실패합니다. 새 필수 환경 변수는 `korus-infra`의 `scripts/server-deploy.sh`에서도 넘겨야 합니다.

## 프론트엔드(React) 연결

화면과 API는 주소가 달라서, 서버가 허용한 주소의 화면만 API 응답을 읽을 수 있습니다(CORS). 허용할 주소는 환경변수 `CORS_ALLOW_ORIGINS`로 정합니다.

- **로컬**: 따로 설정하지 않아도 <http://localhost:5173>에서 연 화면은 API를 부를 수 있습니다.
- **배포**: 서버 환경변수에 `CORS_ALLOW_ORIGINS=https://app.example.com`처럼 실제 화면 주소를 적습니다. 여러 개면 쉼표로 구분하고, 주소 끝에 `/`를 붙이지 않습니다.

## 자주 쓰는 명령어

| 하고 싶은 일 | 명령어 |
| --- | --- |
| 로컬 DB 켜기 / 끄기 | `docker compose up -d` / `docker compose down` |
| DB 마이그레이션 반영 | `uv run alembic upgrade head` |
| 초기 관리자·직원 계정 동기화 | `uv run python -m scripts.create_users` (`data/users.json` 사용) |
| 연습용 보고서 만들기 | `uv run python -m scripts.create_sample_report` |
| 새 마이그레이션 파일 생성 | `uv run alembic revision --autogenerate -m "설명"` |
| 개발 서버 실행 | `uv run fastapi dev` |
| 전체 테스트 | `uv run pytest` |
| 단위 테스트만 실행 | `uv run pytest tests/unit` |
| 실제 PostgreSQL 연동 테스트 | `RUN_DB_TESTS=1 uv run pytest -m db` |
| 린트 오류 확인하고 고치기 | `uv run ruff check --fix .` |
| 코드 형식 맞추기 | `uv run ruff format .` |
| 라이브러리 추가 | `uv add <이름>` |
| 개발용 라이브러리 추가 | `uv add --dev <이름>` |
| 최신 코드 받기 (`develop` 브랜치에서) | `git pull` 후 `uv sync` |

라이브러리를 추가하면 `pyproject.toml`과 `uv.lock`이 바뀝니다. 두 파일을 함께 커밋해야 다른 사람도 같은 버전을 씁니다.

## 모니터링 화면 보기 (선택)

요청 수, 오류, 응답 시간을 그래프로 볼 수 있습니다. API만 개발할 때는 켜지 않아도 됩니다.

1. [Docker Desktop](https://docs.docker.com/get-started/get-docker/)을 설치하고 실행합니다. Windows에서 WSL을 설치하라는 안내가 나오면 따라 한 뒤 컴퓨터를 다시 시작합니다.
2. 개발 서버를 켜 둔 채 터미널을 하나 더 열고, `korus-backend` 폴더에서 아래 명령을 실행합니다. 처음에는 이미지를 받느라 몇 분 걸릴 수 있습니다.

   ```bash
   docker compose -f monitoring/compose.yaml up -d
   ```

3. <http://127.0.0.1:3000>을 열고 아이디 `admin`, 비밀번호 `admin`으로 로그인합니다. 비밀번호를 바꾸라는 화면이 나오면 **Skip**을 누릅니다.
4. API를 몇 번 호출하면 잠시 뒤 **API별 누적 결과** 표에 횟수가 나타납니다.

다 봤으면 아래 명령으로 끕니다.

```bash
docker compose -f monitoring/compose.yaml down
```

- **수치가 나타나지 않으면** <http://127.0.0.1:9090/targets>에서 `korus-app`이 `UP`인지 봅니다. `DOWN`이면 개발 서버가 8000번 포트로 켜져 있는지 확인합니다.
- **CPU와 메모리 그래프**는 Windows나 macOS에서 비어 있는 것이 정상입니다. 서버에 배포하면 표시됩니다.

### PostgreSQL 대시보드와 알림 켜기

`postgres_exporter`가 DB 통계를 읽고, 기존 Prometheus와 Grafana가 수집·표시·알림을 맡습니다. 컨테이너 PostgreSQL과 RDS PostgreSQL에 같은 대시보드와 알림 규칙을 씁니다.

1. 대상 DB에 관리자 계정으로 접속해 모니터링 전용 계정을 만듭니다. 아래 `korus`는 실제 DB 이름으로 바꿉니다. `\password`는 `psql`에서 암호를 입력받습니다.

   ```sql
   CREATE ROLE korus_monitor LOGIN;
   GRANT pg_monitor TO korus_monitor;
   GRANT CONNECT ON DATABASE korus TO korus_monitor;
   \password korus_monitor
   ```

2. `monitoring/.env.example`을 참고해 `monitoring/.env`에 `POSTGRES_EXPORTER_URI`, `POSTGRES_EXPORTER_USER`, `POSTGRES_EXPORTER_PASSWORD`를 적습니다. URI에는 사용자명과 암호를 넣지 않습니다. `monitoring/prometheus/postgres-targets.example.yml`을 같은 폴더의 `postgres-targets.yml`로 복사합니다. 각 exporter를 DB 인스턴스 한 곳에 연결합니다.

3. DB 위치에 맞는 방식으로 실행합니다.

| DB 위치 | exporter 구성 | Prometheus 수집 대상 |
| --- | --- | --- |
| 모니터링과 같은 Docker 호스트 | DB를 먼저 실행하고 `compose.postgres.yaml`과 `compose.postgres.docker.yaml`을 모니터링 Compose에 추가합니다. 로컬 기본 URI는 `db:5432/korus?sslmode=disable&connect_timeout=5`입니다. | 예제의 `postgres-exporter:9187` |
| 별도 호스트의 PostgreSQL 컨테이너 | DB 호스트에서 DB Compose 파일과 `monitoring/compose.postgres.yaml`을 합쳐 `postgres-exporter`를 실행합니다. `POSTGRES_EXPORTER_BIND_ADDRESS`는 DB 호스트의 사설 IP로 설정하고 TCP 9187에 모니터링 서버만 접근하도록 제한합니다. | exporter의 사설 IP 또는 DNS 이름과 `:9187` |
| RDS PostgreSQL | 모니터링 서버에서 `compose.postgres.yaml`과 `compose.postgres.tls.yaml`을 함께 사용합니다. RDS 엔드포인트와 포트를 URI에 적고 `?sslmode=verify-full&sslrootcert=/etc/postgres-exporter/ca.pem&connect_timeout=5`을 붙입니다. `POSTGRES_EXPORTER_CA_FILE`에 [RDS CA 번들](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html)의 절대 경로를 넣고, RDS에서 exporter 호스트의 DB 포트 접근을 허용합니다. 기본 포트는 TCP 5432입니다. | 예제의 `postgres-exporter:9187` |

같은 Docker 호스트에 KORUS DB Compose를 실행 중이라면 아래 명령으로 대시보드를 띄울 수 있습니다. DB Compose의 프로젝트 이름이나 네트워크를 바꿨다면 `POSTGRES_EXPORTER_DB_NETWORK`에 실제 DB 네트워크 이름을 넣습니다.

```bash
docker compose --env-file monitoring/.env \
  -f monitoring/compose.yaml \
  -f monitoring/compose.postgres.yaml \
  -f monitoring/compose.postgres.docker.yaml up -d
```

로컬에서도 알림을 받으려면 위 명령에 `-f monitoring/compose.alerts.yaml`을 추가하고 `monitoring/.env`의 `DISCORD_WEBHOOK_URL`에 테스트 채널 웹훅을 설정합니다. 모니터링 서버에서는 `compose.server.yaml`이 동일한 알림 규칙과 기존 수신자를 사용합니다. 종료할 때는 실행한 것과 같은 Compose 파일 목록으로 `down`을 실행합니다.

- <http://127.0.0.1:9090/targets>에서 `korus-postgres`의 수집 상태를 확인합니다.
- Grafana의 **KORUS PostgreSQL**에서 접속 상태, 연결 사용률, 트랜잭션, 데드락, DB별 크기를 확인합니다.
- DB 크기는 PostgreSQL 데이터가 차지하는 공간입니다. RDS의 남은 저장 공간과 인스턴스 I/O는 필요한 경우 [CloudWatch RDS 지표](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-metrics.html)를 추가해 관측합니다.

### 로그 대시보드 켜기

로그를 검색하고 그래프로 보고 싶을 때만 켭니다. Alloy가 `logs/` 폴더의 로그를 읽어 Loki에 저장하고, Grafana에서 봅니다. 위의 기본 실행에는 Loki와 Alloy가 포함되지 않습니다. Windows는 Git Bash에서 실행합니다.

1. 개발 서버를 끄고, `korus-backend` 폴더에서 로그를 파일에도 남기며 다시 켭니다.

   ```bash
   mkdir -p logs
   PYTHONUTF8=1 LOG_FORMAT=json uv run fastapi dev --reload-dir app 2>&1 | tee -a logs/app.log
   ```

   `--reload-dir app`을 빼지 않습니다. 개발 서버가 `logs/`까지 감시하면 로그를 쓸 때마다 변경 감지 로그가 다시 남아 파일이 끝없이 커질 수 있습니다.

2. 다른 터미널에서 로그 구성을 더해 실행합니다.

   ```bash
   docker compose -f monitoring/compose.yaml -f monitoring/compose.logs.yaml up -d
   ```

3. <http://127.0.0.1:3000/d/korus-logs>를 엽니다. 경고·오류 건수, OCR 실패 원인, 느린 요청을 보고, 위쪽 검색어에 `request_id`를 넣어 한 요청의 로그만 모읍니다.

로그 화면을 끌 때는 아래처럼 기본 구성만 다시 실행합니다. 저장한 로그는 Docker 볼륨에 남고, Loki는 7일이 지난 로그를 지웁니다. `logs/app.log`는 자동으로 지워지지 않으니 필요 없으면 삭제합니다.

```bash
docker compose -f monitoring/compose.yaml up -d --remove-orphans
```

PostgreSQL이나 알림 구성 파일을 함께 쓰고 있었다면 위 명령들에도 같이 적습니다.

### 대시보드 고치기

화면에서 고친 내용은 파일로 저장해야 남습니다.

1. Grafana에서 대시보드를 고치고 **Save** → **Save JSON to file**을 누릅니다.
2. 받은 파일의 내용을 `monitoring/grafana/dashboards/fastapi.json`에 덮어씁니다.
3. 아래 명령을 실행해 화면에 반영됐는지 확인한 뒤 커밋합니다.

   ```bash
   docker compose -f monitoring/compose.yaml up -d --force-recreate
   ```

### 디스코드 알림 받기

모니터링 서버에서는 알림이 항상 켜지고, 로컬에서는 기본으로 꺼져 있습니다. 알림 설정을 고치거나 시험할 때만 켭니다.

| 알림 | 조건 |
| --- | --- |
| 앱 서버가 응답하지 않음 | 2분 넘게 수치를 가져오지 못함 |
| 수집 중인 앱 서버가 없음 | 앱 서버가 2분 넘게 0대이거나 Prometheus가 멈춤 |
| 서버 오류가 많음 | 최근 5분 요청의 5% 넘게 5xx 오류 |
| 응답이 느림 | API의 p95가 10초를 넘는 상태가 5분 지속 |
| PostgreSQL 지표 수집 실패 | Prometheus가 exporter에서 2분간 지표를 가져오지 못함 |
| PostgreSQL 접속 실패 | exporter는 정상적으로 수집되지만 DB에 2분간 접속하지 못함 |
| PostgreSQL 연결 사용률 증가 | 동시 연결 수가 최대 연결 수의 80%를 넘는 상태가 5분 지속 |
| PostgreSQL 연결 통계 수집 실패 | DB 접속은 되지만 연결 수 또는 최대 연결 수 지표가 2분간 없음 |

1. 디스코드에서 시험용 채널의 **채널 편집** → **연동** → **웹후크**로 들어가 웹훅을 만들고 주소를 복사합니다.
2. `monitoring/.env.example`을 같은 폴더에 `.env`라는 이름으로 복사하고 `DISCORD_WEBHOOK_URL=` 뒤에 주소를 붙여 넣습니다. 주소를 아는 사람은 누구나 채널에 글을 쓸 수 있으므로 커밋하거나 채팅에 올리지 않습니다.
3. 아래 명령으로 켭니다.

   ```bash
   docker compose --env-file monitoring/.env -f monitoring/compose.yaml -f monitoring/compose.alerts.yaml up -d --force-recreate
   ```

4. 개발 서버를 끄고 3~4분 기다리면 **앱 서버가 응답하지 않음** 메시지가 옵니다. 다시 켜면 몇 분 뒤 해결됐다는 메시지가 옵니다.

앱 알림은 `monitoring/grafana/provisioning/alerting/rules.yml`, DB 알림은 같은 폴더의 `postgresql.yml`에서 고치고, 3번 명령을 다시 실행해 반영합니다. 알림을 끄려면 `docker compose -f monitoring/compose.yaml down`을 실행합니다.

## 폴더 구조

기능마다 폴더가 하나씩 있습니다. 맡은 기능의 폴더에서 작업하면 됩니다. 괄호 안은 개발 지도의 기능 번호입니다.

```text
app/
  main.py              FastAPI 앱
  api/v1/router.py     기능별 라우터를 모아 /api/v1 주소를 붙입니다
  features/            기능 (폴더마다 router.py, schemas.py, service.py)
    admin/             관리자 콘솔: 계정, 문서 열람 범위, 로그
    approvals/         승인과 반려 (13)
    auth/              로그인, 직위별 권한 (2)
    chat/              질문과 답변, 도구 고르기, DB 조회 검사 (4, 6, 9)
    documents/         문서 자동 작성
    files/             파일 올리기 (18)
    records/           접수·장비·시험·온습도 기록 (3, 19)
    regulations/       규정 넣기, 원문 보기 (1)
    reports/           숫자 비교, 사람 확인, 불확도 계산, 보고서 초안 (10, 11, 12)
    revisions/         고칠 곳 찾기, 개정안 초안, 변경 이력 (14, 15)
    scores/            채점 결과 보기 (17)
    tasks/             기한, 내 업무 (16)
  ai/                  여러 기능이 함께 쓰는 AI 부품
    llm/               LLM 호출, 의뢰자 정보 가리기, 공격 문장 검사 (8)
    ocr/               네이버 클라우드 CLOVA OCR로 사진·손글씨 읽기 (10)
    rag/               규정 절 분할, pgvector 저장, 검색 (1, 7)
    writer/            양식에 맞춰 문서 쓰기, 한글 파일 저장 (12, 14)
  db/                  DB 연결, 표 정의
  core/                설정(config.py, settings/), 기준 날짜, 파일 저장소
monitoring/            Prometheus·Grafana·Loki 설정과 대시보드
tests/                 테스트 (unit/: app/ 구조 미러링 단위 테스트, integration/: 통합·DB 연동 테스트)
pyproject.toml         프로젝트 설정과 라이브러리 목록
uv.lock                설치할 라이브러리의 정확한 버전 (직접 수정하지 않습니다)
```

### 새 API 만들기

기능 폴더의 파일 세 개를 이 순서로 채웁니다.

1. `schemas.py`에 요청과 응답의 데이터 모양을 적습니다.
2. `service.py`에 실제 일을 하는 함수를 만듭니다. DB 조회도 여기서 합니다.
3. `router.py`에서 주소를 정하고 `service.py`의 함수를 부릅니다. 권한도 여기서 확인합니다.

서버를 켜고 <http://127.0.0.1:8000/docs>에서 호출해 봅니다. `service.py`가 300줄을 넘으면 `uncertainty.py`처럼 다루는 대상에 맞는 이름으로 파일을 나눕니다.

### 지킬 규칙

- `ai/`, `db/`, `core/`에서는 `features/`를 import하지 않습니다. 서로 불러오다가 앱이 켜지지 않을 수 있습니다. 어기면 `ruff check`에서 `TID251` 오류가 납니다.
- 표 정의는 `db/tables/`에만 둡니다. 여러 기능이 같은 표를 쓰기 때문입니다.
- 외부 AI에 보내는 요청은 `ai/llm/`과 `ai/ocr/`에서만 보냅니다. 의뢰자 정보를 가리지 않고 보내는 일을 막기 위해서입니다.
- 규정 원고와 시연 자료는 루트의 `data/` 폴더에 둡니다. 저장소가 공개되어 있어 Git에 올라가지 않도록 해 두었습니다.

이름 짓기, AI와 권한, 보안까지 담은 전체 규칙은 [AGENTS.md](AGENTS.md)에 있습니다. `korus-backend` 폴더에서 Codex, Claude Code, Antigravity를 실행하면 에이전트가 이 파일을 자동으로 읽습니다. 로그 이름과 필드 규칙은 [LOGGING.md](LOGGING.md)에 있고, 에이전트가 로그를 남길 때 따릅니다.

폴더 구조와 이름은 `uv run ruff check .`과 `uv run pytest`가 검사하고, PR을 올리면 CI가 다시 확인합니다. 오류에 나온 이름이나 위치로 코드를 고치면 됩니다.

## 문제가 생겼을 때

**`git` 또는 `uv` 명령을 찾을 수 없다고 나옵니다.**
터미널을 모두 닫고 새로 엽니다. VS Code의 터미널이라면 VS Code를 완전히 껐다 켭니다. 그래도 안 되면 설치 단계를 다시 실행합니다.

**8000번 포트를 이미 사용 중이라고 나옵니다.**
다른 터미널에 켜 둔 서버가 있으면 `Ctrl + C`로 끕니다. 다른 포트로 실행해도 됩니다. 이때는 주소의 `8000`도 `8001`로 바꿉니다.

```bash
uv run fastapi dev --port 8001
```

**브라우저 콘솔에 `blocked by CORS policy`가 나옵니다.**
브라우저 주소창에 보이는 화면 주소가 `CORS_ALLOW_ORIGINS`에 없다는 뜻입니다. `localhost`와 `127.0.0.1`은 서로 다른 주소이고, 포트 번호도 같아야 합니다. 화면이 `5174`처럼 다른 포트로 열렸다면 `.env`에 아래처럼 적고 API 서버를 다시 켭니다.

```bash
CORS_ALLOW_ORIGINS=http://localhost:5173,http://localhost:5174
```

**`ModuleNotFoundError`가 나옵니다.**
`korus-backend` 폴더 안인지 확인하고 `uv sync`를 다시 실행합니다. 명령어 앞에 `uv run`을 붙였는지도 확인합니다.

**`Cannot connect to the Docker daemon`이 나옵니다.**
[Docker Desktop](https://docs.docker.com/get-started/get-docker/) 앱이 꺼져 있습니다. Docker Desktop을 실행해 상태 표시가 초록색(Running)이 된 뒤 `docker compose up -d`를 다시 실행합니다.

**`5432` 포트를 이미 사용 중(`port is already allocated`)이라고 나옵니다.**
컴퓨터에 기존 PostgreSQL이 켜져 있는 경우입니다. 기존 PostgreSQL을 끄거나, `.env`에 `POSTGRES_PORT=5433`과 `DATABASE_URL=postgresql+psycopg://korus:korus@127.0.0.1:5433/korus`를 넣어 다른 포트로 실행합니다.

**로컬 DB 데이터가 꼬여서 처음부터 깨끗하게 초기화하고 싶습니다.**
아래 명령으로 볼륨을 지우고 새로 띄우면 `pgvector`가 켜진 빈 DB로 다시 시작됩니다.

```bash
docker compose down -v && docker compose up -d
```

## 개발에 참여하기

코드를 고치기 전에 [CONTRIBUTING.md](CONTRIBUTING.md)에서 이슈, 브랜치, 커밋, PR 규칙을 확인해 주세요.

Git을 처음 쓴다면 커밋하기 전에 이름과 이메일을 한 번 등록해야 합니다. 등록하지 않으면 `Author identity unknown` 오류가 납니다.

```bash
git config --global user.name "GitHub 사용자 이름"
git config --global user.email "GitHub에 등록한 이메일"
```

저장소가 공개되어 있어 커밋에 적힌 이메일도 공개됩니다. 이메일을 숨기려면 GitHub의 [이메일 설정](https://github.com/settings/emails)에서 **Keep my email addresses private**를 켜고, 그곳에 표시되는 `noreply` 주소를 등록합니다.
