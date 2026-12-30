# 로그 남기기 규칙

새 기능, 외부 호출, 실패 경로를 만들 때 이 규칙대로 로그를 남긴다. 나중에 ELK 같은 도구로 모든 기능의 로그를 모아 검색하고 집계하기 위해 이름과 필드를 맞춘다. 본보기는 `app/ai/ocr/client.py`, `app/features/reports/service.py`, `app/main.py`다.

## 기본 모양

```python
import time

import structlog

logger = structlog.get_logger(__name__)

started_at = time.perf_counter()
...
duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
logger.info("clova_ocr_succeeded", duration_ms=duration_ms, field_count=len(fields))
```

- 첫 인자는 영어 이벤트 이름이고, 값은 모두 키=값으로 따로 넘긴다. `f"OCR {count}건 완료"`처럼 문장에 값을 끼우지 않는다. 문장에 들어간 값은 검색하거나 집계할 수 없다.
- 같은 값을 여러 로그에 붙일 때는 `request_logger = logger.bind(image_format=image_format)`처럼 묶어 쓴다.
- `request_id`는 `app/main.py` 미들웨어가 모든 로그에 자동으로 붙인다. 직접 넣지 않는다.

## 이벤트 이름

`<대상>_<결과>` 또는 `<대상>_<동작>_<결과>`로 짓는다. 소문자와 `_`를 쓰고 결과는 과거형으로 쓴다.

| 결과 | 뜻 | 예 |
| --- | --- | --- |
| `succeeded` | 한 건이 성공함 | `clova_ocr_succeeded` |
| `failed` | 한 건이 실패함. 원인은 `error_code`와 `reason`으로 나눈다 | `clova_ocr_failed` |
| `completed` | 여러 건을 묶은 작업이 끝남 (성공·실패 건수를 함께 적음) | `report_ocr_batch_completed` |
| `blocked` | 권한이나 규칙 때문에 막음 | `sql_write_blocked`, `approval_blocked` |

같은 대상의 실패는 원인이 달라도 이벤트 이름을 하나로 쓴다. `clova_ocr_failed`만 검색하면 모든 OCR 실패가 나오도록 하기 위해서다.

## 공통 필드

새 필드를 만들기 전에 아래 이름이 있으면 그대로 쓴다. 단위가 있으면 이름 끝에 단위를 붙인다.

| 필드 | 담는 값 |
| --- | --- |
| `duration_ms` | 걸린 시간(밀리초). `time.perf_counter()`로 잰다 |
| `error_code` | 실패 원인 코드. 예외 클래스의 `code`를 쓴다 (`ocr_timeout`, `invalid_file`) |
| `reason` | 같은 `error_code` 안에서 더 나눈 원인 (`network_error`, `invalid_json`) |
| `status_code` | 외부 API나 우리 API의 HTTP 상태 코드 |
| `<대상>_count` | 건수 (`total_count`, `failed_count`, `field_count`) |
| `<대상>_bytes` | 크기 (`file_size_bytes`) |
| `<이름>_id` | 다른 표나 외부 요청의 번호 (`report_id`, `clova_request_id`) |

## 레벨

| 레벨 | 언제 |
| --- | --- |
| `debug` | 개발할 때만 보는 자세한 값. 운영에서는 꺼진다 |
| `info` | 정상 처리 (`succeeded`, `completed`) |
| `warning` | 예상한 실패: 잘못된 입력, 외부 API 타임아웃·오류, 막힌 시도 |
| `error` | 사람이 고쳐야 하는 문제: 설정 누락, 있어서는 안 되는 데이터 |
| `exception` | 예상 못 한 예외를 잡고 계속 진행할 때. 스택과 예외 종류가 남고 메시지는 남지 않는다 |

잡지 않은 예외는 `app/main.py` 미들웨어가 `http_request_failed`로 스택과 함께 남긴다. 미들웨어까지 올라갈 예외는 중간에서 따로 기록하지 않는다. 로그가 두 번 남는다. `client.py`처럼 위에서 잡아 처리하는 예외는 실패한 자리에서 로그를 남기고 `raise`해도 된다.

## 꼭 남길 곳

- **외부 호출 한 건마다** (CLOVA OCR, LLM, 임베딩 등): 성공은 `info`로 `duration_ms`와 결과 건수를, 실패는 `warning`으로 `duration_ms`와 `error_code`를 남긴다.
- **여러 건을 한 번에 처리할 때**: 끝나면 `completed`로 전체·성공·실패 건수와 `duration_ms`를 남긴다.
- **실패해서 오류 응답(400·409·503 등)으로 바꾸는 갈래**: 왜 실패했는지 `error_code`를 남긴다.
- **막은 시도**: AI가 만든 DB 수정 명령, 권한 없는 승인처럼 막은 일은 `warning`으로 남긴다. 감사 기록이 필요하면 DB의 `audit_log`에도 저장한다.

API 요청마다 경로, 상태 코드, 처리 시간은 미들웨어가 `http_request_completed`로 남기므로 라우터에서 다시 남기지 않는다.

## 남기면 안 되는 것

로그는 여러 사람이 보고 오래 남는다. 아래 값은 남기지 않고, 필요하면 건수나 크기로 대신한다.

- 의뢰자 정보: 업체명, 담당자 이름, 연락처
- 비밀값: API 키, 비밀번호, 토큰, DB 주소
- 내용: 질문, 답변, 규정·문서 본문, OCR로 읽은 글
- 올린 파일 이름 (업체명이 들어 있을 수 있다)

### 자동으로 가리는 것

`app/core/logging.py`가 모든 로그를 내보내기 전에 아래를 처리한다. 실수를 줄이는 안전장치이며 위의 "남기지 않는다" 규칙을 대신하지 않는다. 업체명, 담당자 이름, 문서 내용은 모양이 정해져 있지 않아 자동으로 찾지 못한다.

| 대상 | 로그에 나오는 모습 |
| --- | --- |
| `password`, `secret_key`, `token`, `api_key`, `filename` 같은 필드 (전체 목록은 `SENSITIVE_KEYS`) | `***` |
| 값 속의 이메일, 전화번호 | `***` |
| 값 속의 주소(URL) | 계정과 경로를 뺀 `https://서버주소/***` |
| 예외 | 스택과 예외 종류만 남기고 메시지는 버림 |
| `httpx`의 호출 주소 로그 | 남기지 않음 (`WARNING` 이상만) |
| DB 오류와 SQL 로그의 입력값 | 남기지 않음 (`hide_parameters`) |

예외 메시지가 필요하면 로그에 풀지 말고 로컬에서 디버거나 테스트로 재현한다.

## 로컬에서 로그 보기

`.env`에서 `LOG_FORMAT=json`으로 바꾸고 서버를 켜면 로그가 한 줄에 하나씩 JSON으로 나온다. `jq`(`brew install jq`)로 걸러 본다.

```bash
# 로그를 파일에도 저장하면서 서버 실행
uv run fastapi dev 2>&1 | tee /tmp/korus.log

# 다른 터미널에서: OCR 실패만 보기
jq -R 'fromjson? | select(.event == "clova_ocr_failed")' /tmp/korus.log

# 1초 넘게 걸린 요청만 보기
jq -R 'fromjson? | select(.event == "http_request_completed" and .duration_ms > 1000)' /tmp/korus.log

# 이벤트별 건수
jq -rR 'fromjson? | .event' /tmp/korus.log | sort | uniq -c

# 응답 헤더의 X-Request-ID로 한 요청의 로그만 보기
jq -R 'fromjson? | select(.request_id == "<X-Request-ID 값>")' /tmp/korus.log
```

## 배포 서버에서 로그 보기

앱 컨테이너는 `LOG_FORMAT=json`으로 stdout에 남기고, 같은 서버의 Alloy가 모니터링 서버의 Loki로 보낸다. Grafana의 **KORUS 로그** 대시보드에서 `request_id`로 검색한다. 서버가 여러 대면 **Explore**에서 `{job="korus-app", instance="<EC2 인스턴스 ID>"}`로 한 서버의 로그만 본다.

아래 로그는 Loki에 없다. 앱 서버에서 `docker logs korus-app-app-1`로 본다.

- `/health` 요청 로그. ALB와 Docker가 계속 불러서 Alloy가 뺀다.
- JSON이 아닌 출력. 설정이 잘못돼 앱이 켜지다 멈췄을 때의 오류가 여기에 해당한다. 민감정보를 가리기 전의 글이라 보내지 않는다.
