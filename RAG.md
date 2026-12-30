# 규정 검색(RAG) 벡터 DB 비교 계획

> **상태: 진행 (2026-12-28 팀 동의)**
> Qdrant는 규정 검색을 비교할 때만, 로컬에서만 쓴다. 접수·보고서·파일 같은 나머지 데이터는 PostgreSQL에 저장한다. 임베딩 모델, 새 항목 이름, 판단 기준은 아직 정하지 않았다([시작 전에 정할 것](#시작-전에-정할-것)).

규정 검색을 Qdrant로 먼저 만들어 기준 점수를 남긴다. 그다음 PostgreSQL + pgvector로 옮기고, 같은 평가 질문으로 비교해 최종 DB를 정한다.

## 1. 지금 상태

| 항목 | 상태 |
| --- | --- |
| PostgreSQL + pgvector | 로컬 컨테이너, 라이브러리, 연결 확인 API까지 준비됨 |
| Qdrant | 없음. 컨테이너와 라이브러리를 새로 추가해야 함 |
| 검색 코드(`app/ai/rag/`) | 비어 있음 |
| 규정 원고 | 25개 문서, 약 450개 조각(하위 절 309개 + 하위 절이 없는 장 137개). 이 중 약 190개가 다른 문서의 절을 참조함 |
| 평가 질문 | v0.1 45문항. 답의 근거가 되는 절이 있는 문항은 36개, 나머지 9개는 "근거 없음"이나 거절이 정답 |
| 임베딩 모델 | **미정. 정해야 1단계를 시작할 수 있음** |

## 2. 지킬 원칙 세 가지

### 2.1 다른 기능은 `search_chunks()`만 부른다

`chat` 같은 기능 코드는 Qdrant나 pgvector를 직접 부르지 않는다. DB를 고르는 곳은 `app/ai/rag/search.py` 한 곳이다. 저장소 규칙에 맞춰 클래스(`BaseRetriever`) 대신 함수로 만든다.

```python
# app/ai/rag/search.py
def search_chunks(
    db: Session, question: str, *, limit: int = 4
) -> list[RegulationChunk]:
    query_vector = create_embedding(question)  # app/ai/llm/client.py
    if get_settings().vector_backend == VectorBackend.QDRANT:
        return qdrant_store.search_chunks(query_vector, limit=limit)
    return store.search_chunks(db, query_vector, limit=limit)
```

- `.env`의 `VECTOR_BACKEND=qdrant` 또는 `pgvector`로 바꾼다.
- 임베딩은 DB를 고르기 전에 한 번만 만든다. 그래야 두 DB가 같은 벡터로 비교된다.
- 두 DB 모두 **현행판만** 돌려준다. 문서 열람 범위(관리자 콘솔)가 정해지면 그 조건도 두 DB에 똑같이 넣는다. 이때 `search_chunks()`의 열람 범위 인자에는 기본값을 두지 않는다. 빠뜨리면 바로 오류가 나야 볼 수 없는 규정이 검색되지 않는다.

### 2.2 조각의 항목 이름을 처음부터 똑같이 쓴다

Qdrant의 payload 키와 PostgreSQL의 컬럼 이름을 같게 한다. 처음 제안한 이름은 저장소 용어에 맞춰 바꾼다.

| 처음 제안 | 쓸 이름 | 이유 |
| --- | --- | --- |
| (없음) | `regulation_no` | 답변에 문서번호를 보여 줘야 하고, 평가 질문의 근거도 문서번호와 절 번호로 적혀 있음 |
| `doc_name` | `regulation_name` ※ | `doc`처럼 줄인 이름을 쓰지 않음 |
| `version` | `revision_no` | 개정번호의 정해진 이름 |
| `is_latest` | `is_current` ※ | 최신판이라도 시행일 전이면 현행판이 아님 |
| `chapter` | `chapter_title` ※ | 장 제목 |
| `article_no` | `section_no` | 규정집이 "조"가 아니라 "절"(예: 6.2)로 나뉨 |
| `title` | `section_title` ※ | 절 제목 |
| `content` | `content` | 그대로 |
| `referenced_articles` | `referenced_sections` ※ | 다른 문서도 참조하므로 `{regulation_no, section_no}` 목록으로 저장 |
| (없음) | `access_level` ※ | 열람 범위로 거르고 [권한 검사](#권한-검사)를 하는 데 필요함. 값도 함께 정함 |

※ 표시는 AGENTS.md 용어 목록에 없는 이름이다. 팀 확인 후 목록에 추가한다.

### 2.3 점수로 정한다

"pgvector로 바꾼다"를 미리 정해 두지 않고 [4장](#4-비교-방법)의 기준으로 정한다.

## 3. 단계별 할 일

### 시작 전에 정할 것

- [x] 팀: Qdrant를 비교용으로 쓰는 데 동의하고 [AGENTS.md](AGENTS.md)의 "기술 선택" 고치기
- [ ] 팀: 임베딩 모델 (두 단계에서 같은 모델을 써야 함)
- [ ] 팀: 2.2의 ※ 이름
- [ ] 팀: 4장의 판단 기준과 결정 마감

### 1단계: Qdrant 기준선 (로컬에서만)

- [ ] `splitter.py`: 규정을 절로 나누고 2.2의 항목 채우기
- [ ] `qdrant_store.py`: 저장과 벡터 검색
- [ ] `search.py`: `search_chunks()`
- [ ] `app/core/settings/`와 `.env.example`: `VECTOR_BACKEND`, Qdrant 주소
- [ ] `compose.yaml`: Qdrant 컨테이너. `profiles`를 붙여 필요한 사람만 켜게 하기
- [ ] `evals/`: 검색 점수를 재는 스크립트
- [ ] 5장에 실행 A 기록

규정이 바뀌면 Qdrant의 조각을 모두 지우고 다시 넣는다. 450개 정도라 부분 수정을 만들 필요가 없다.

### 2단계: pgvector로 옮기고 비교

- [ ] 조각 표와 마이그레이션 추가
- [ ] `store.py`: 저장과 벡터 검색 → 실행 B 기록
- [ ] 키워드 검색 추가 (Kiwi로 자른 낱말을 `tsvector`에 저장) → 실행 C 기록
- [ ] 절 번호 정확 조회와 참조 절 함께 가져오기 추가 → 실행 D, E 기록
- [ ] 최종 DB 결정, 쓰지 않는 쪽의 코드·라이브러리·컨테이너 삭제
- [ ] AGENTS.md와 이 문서에 결정 기록

450개는 적은 양이므로 처음에는 HNSW 인덱스 없이 전체를 비교하는 정확 검색을 쓴다.

### 주의할 점

- **배포:** `main`에 병합하면 자동 배포되는데 AWS에는 Qdrant가 없다. 2단계가 끝나기 전에는 검색 기능을 릴리스하지 않는다. pgvector로 배포하려면 `korus-infra`에서 `enable_rds = true`로 RDS도 켜야 한다.
- **메모리:** 앱 서버는 1GiB다. Kiwi를 기본 설정으로 넣으면 앱이 강제 종료된다([Kiwi 메모리](#kiwi-메모리)).
- **공개 저장소:** 규정 원고와 평가 질문의 기대 답에는 규정 내용이 들어 있다. `data/`에 두고 커밋하지 않는다. 저장소에는 스크립트와 점수만 올린다.

### Kiwi 메모리

Kiwi는 질문을 받을 때도 필요해서 앱 서버에서 돌아야 한다. 서버의 FastAPI 컨테이너 상한은 512MiB이고 FastAPI가 약 119MiB를 쓴다. 아래는 Kiwi만 실행한 값이다(`kiwipiepy 0.26.0`, Python 3.13, linux/amd64 컨테이너, 2026-12-28).

| 설정 | 메모리 | 상한 512MiB에서 |
| --- | ---: | --- |
| `Kiwi()` 기본값 | 568MiB | 강제 종료 |
| `Kiwi(load_default_dict=False, load_multi_dict=False)` | 289MiB | 실행됨 |

실행 C를 만들 때 아래 순서로 시험하고, 점수가 비슷하면 앞의 것을 고른다.

1. **사전을 줄인 Kiwi:** FastAPI와 합쳐 약 410MiB라 여유가 적다. 규정 용어를 사용자 사전에 넣고, 동시 질문을 보내며 메모리를 다시 잰다.
2. **PostgreSQL의 글자 단위 검색:** 앱 메모리를 쓰지 않는다. RDS PostgreSQL 16은 [`pg_bigm`과 `pg_trgm`을 지원한다](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html). 로컬 이미지 `pgvector/pgvector:pg16`에는 `pg_trgm`만 있다.
3. **앱 서버를 `t3.small`(2GiB)로 변경:** 35일 총액이 약 4,500~5,100원 늘어난다(서울 기준, [비용 표](https://github.com/korus-org/korus-infra/blob/main/docs/rag-infrastructure.md)). 컨테이너 상한도 함께 올린다.

## 4. 비교 방법

DB와 검색 방법을 한꺼번에 바꾸면 점수가 왜 달라졌는지 알 수 없다. **한 번에 하나만** 바꾼다.

| 실행 | 벡터 DB | 검색 방법 | 알 수 있는 것 |
| --- | --- | --- | --- |
| A | Qdrant | 벡터만 | 기준선 |
| B | pgvector | 벡터만 | A와 비교: **DB만 바꾼 차이** |
| C | pgvector | 벡터 + 키워드 | B와 비교: 키워드 검색의 효과 |
| D | pgvector | C + 절 번호 조회 + 참조 절 | C와 비교: 규정 구조를 쓴 효과 |
| E | Qdrant | D와 같음 | D와 비교: **최종 구성에서 DB의 차이** |

- A와 B는 점수가 거의 같아야 정상이다. 같은 벡터를 정확 검색으로 비교하기 때문이다. 크게 다르면 DB의 우열이 아니라 저장이나 거리 계산 설정의 실수를 먼저 의심한다.
- 키워드 검색, 절 번호 조회, 참조 절은 D와 E 모두 PostgreSQL에서 처리한다. E에서는 벡터 검색만 Qdrant로 바꾸면 된다.
- 조각, 임베딩 모델, 평가 질문, 가져올 개수(4개)는 모든 실행에서 같게 둔다.

### 재는 값

| 값 | 뜻 |
| --- | --- |
| Hit@4 | 찾은 4개 안에 정답 절이 하나라도 있는 문항의 비율 |
| Recall@4 | 정답 절 가운데 4개 안에 들어온 비율. 여러 문서를 합쳐야 하는 문항에서 중요함 |
| MRR | 첫 정답 절이 몇 번째에 나왔는지. 1에 가까울수록 앞에 나옴 |
| p95 시간 | 검색 100번 중 95번이 이 시간 안에 끝남. 임베딩 API 시간은 뺌 |

근거 절이 있는 36문항으로 잰다. 나머지 9문항은 검색 점수에서 빼고, 답변을 채점할 때 쓴다.

### 권한 검사

열람 범위가 정해지면 모든 실행에서 함께 확인한다. 일부 규정만 볼 수 있는 직위로 검색했을 때, 볼 수 없는 규정의 조각이 한 건도 나오지 않아야 한다. 나온 건수를 5장의 "권한 위반"에 적는다.

### 판단 기준 (제안값, 팀 확인 필요)

D와 E를 비교한다. 36문항에서 한 문항은 약 2.8%p이므로 한두 문항 차이는 우연일 수 있다.

| 결과 | 결정 |
| --- | --- |
| 권한 검사를 통과하지 못한 DB가 있음 | 고친 뒤 다시 잼 |
| Hit@4 차이가 2문항 이내이고 pgvector의 p95가 300ms 이하 | **pgvector**. DB를 하나만 운영하면 됨 |
| pgvector가 3문항 이상 앞섬 | **pgvector** |
| Qdrant가 3문항 이상 앞섬 | 틀린 문항과 설정을 확인하고, 그래도 같으면 **Qdrant 유지**. 키워드·절 번호·참조 절은 PostgreSQL에서 처리. AWS에 Qdrant를 둘 곳과 비용도 정해야 함 |
| pgvector의 p95가 300ms를 넘음 | HNSW 인덱스를 넣고 다시 잼 |

**결정 마감 제안은 2027-01-22(금)이다.** 팀 목표인 01-25 프로젝트 90% 전에 배포 환경에서 확인할 시간이 필요하다. 마감까지 비교를 끝내지 못하면 AWS에 둘 곳이 이미 있는 pgvector로 배포한다. 그래서 2단계에서는 실행 B를 가장 먼저 만든다.

## 5. 결과 기록

점수를 잰 뒤에만 적는다. 추정값은 적지 않는다.

| 실행 | 날짜 | 커밋 | 임베딩 모델 | Hit@4 | Recall@4 | MRR | p95(ms) | 권한 위반 | 메모 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | | | | | | | | | |
| B | | | | | | | | | |
| C | | | | | | | | | |
| D | | | | | | | | | |
| E | | | | | | | | | |

**최종 결정:** (비교 후 기록)

## 6. 포트폴리오에 쓸 때

이 저장소의 공개 기록에는 pgvector가 먼저 들어와 있다. "Qdrant로 만들었다가 pgvector로 옮겼다"보다 아래 흐름이 기록과 맞는다.

> 운영을 단순하게 하려고 PostgreSQL + pgvector를 기본으로 정했다. 이 선택이 검색 품질을 떨어뜨리지 않는지 확인하려고 Qdrant를 기준선으로 두고, 같은 평가 질문으로 DB의 차이와 검색 방법의 효과를 나눠 비교했다.

결과 문장은 5장의 점수가 나온 뒤에 쓴다.
