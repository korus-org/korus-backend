# korus-backend 기여 가이드

## 이슈

GitHub에서 **Issues → New issue**로 들어가 [이슈 양식](.github/ISSUE_TEMPLATE)을 고릅니다. 제목은 커밋·PR과 같은 `type: 요약` 형식입니다. 양식이 채워 둔 `type:` 뒤에 한 가지 작업을 짧게 적고, 담당자가 정해졌다면 Assignees에 지정합니다.

| 유형 | 제목 예시 | 적을 내용 |
| --- | --- | --- |
| 버그 | `fix: 채팅 요청이 500으로 실패함` | 재현 방법, 실제 결과, 기대 동작, 발생 환경 |
| 기능 | `feat: 답변 출처 링크 추가` | 목적, 기능, 완료 조건 |
| 리팩토링 | `refactor: 검색 로직 분리` | 대상, 개선 이유, 영향 범위 |
| 일반 작업 | `chore: PR 템플릿 정리` | 작업 목적과 할 일 |

일반 작업은 성격에 따라 `docs:`, `ci:`, `test:`를 써도 됩니다. 각 `type`의 뜻은 아래 커밋 규칙과 같습니다. 이슈와 PR 라벨은 제목의 `type`(여러 개면 `feat, test: 요약`처럼 `,`, `/`, `+`로 구분)과 본문의 `변경 유형` · `추가 관련 유형` 체크박스, `hotfix/` 브랜치에 맞춰 자동으로 모두 붙습니다.

## 브랜치와 커밋

- 작업마다 별도 브랜치를 사용합니다. 브랜치 이름은 `<type>/<이슈번호>-<짧은-kebab-case-설명>`으로 짓습니다. 예를 들어 이슈 #12는 `feat/12-chat-api`로 작업합니다. 이슈가 없는 작업은 `docs/update-conventions`처럼 번호를 생략합니다.
- 핫픽스 브랜치만 `hotfix/31-chat-500`처럼 `hotfix/`로 시작합니다. 커밋과 PR 제목의 `type`은 `fix`를 씁니다.
- 커밋과 PR 제목은 `type: 요약` 또는 `type(scope): 요약` 형식으로 작성합니다. 예를 들어 `fix(api): CORS 허용 도메인 추가`처럼 변경 내용을 구체적으로 적습니다.
- `type`은 `feat`, `fix`, `refactor`, `docs`, `chore`, `ci`, `test` 중에서 고릅니다. 커밋은 한 가지 목적에 집중합니다.

## Pull request와 배포

저장소에 `develop`이 생기기 전에는 `main`을 기준으로 작업 브랜치를 만들고 작업 PR도 `main`으로 엽니다. `develop`이 준비되면 최신 `develop`에서 새 작업 브랜치를 만듭니다.

`develop` 전환 후에는 아래 흐름을 따릅니다.

| 작업 | PR 방향 | 병합 |
| --- | --- | --- |
| 기능·수정 작업 | 작업 브랜치 → `develop` | 리뷰 1명과 CI 통과 후 **Squash and merge** |
| 운영 배포 | `develop` → `main` | 릴리스 PR의 리뷰와 CI 통과 후 **Create a merge commit** |
| 핫픽스 | `hotfix/*` → `main` | 승인 없이 CI 통과 후 **Create a merge commit** |
| 핫픽스 반영 | `main` → `develop` | CI 통과 후 **Create a merge commit** |

`main`은 **Create a merge commit**만 허용합니다. 릴리스를 Squash로 합치면 `main`과 `develop`의 커밋 기록이 갈라져 다음 릴리스에서 충돌할 수 있습니다.

- [PR 템플릿](.github/pull_request_template.md)에 변경 목적, 작업 내용, 검증 방법과 결과, 관련 이슈를 적습니다. 검증을 생략했다면 이유를 적습니다.
- 변경 범위를 확인하고, 대상 브랜치에서 요구하는 리뷰와 CI를 통과한 뒤 병합합니다.
- 기능 PR이 `develop`을 대상으로 하면 `관련 이슈 #12`처럼 참조를 적습니다. 이슈는 `main`에 병합될 때 닫히므로, 릴리스 PR에는 포함된 작업의 이슈를 모두 `Closes #12`로 적습니다. 릴리스 PR을 열면 작업이 끝난 이슈의 `Closes #12`가 본문에 자동으로 적힙니다. 이슈 작업 목록에 체크하지 않은 항목이 있으면 적지 않으므로, 끝난 항목은 병합 전에 체크합니다. 전환 전 `main`을 대상으로 하는 작업 PR에서도 같은 닫기 키워드를 사용할 수 있습니다.
- 운영 배포 워크플로는 `main`에 반영된 변경을 대상으로 실행하도록 구성합니다.

다른 저장소의 이슈를 닫을 때는 `Closes owner/repo#12` 형식으로 적습니다.

### 자동 검사 (CI)

PR을 올리면 `lint-test-build`가 아래 항목을 검사합니다. Python 코드가 없으면 건너뜁니다.

| 검사 | 통과 기준 |
| --- | --- |
| 린트와 형식 | `ruff check`, `ruff format --check` 통과 |
| 테스트 | `pytest` 통과. 테스트가 하나도 없으면 실패합니다. |
| Docker 빌드 | 루트에 `Dockerfile`이 있으면 이미지 빌드 성공 |

의존성은 저장소 루트의 `uv.lock` 또는 `requirements.txt`에 적습니다. PR을 올리기 전에 `uvx ruff check --fix .`와 `uvx ruff format .`을 실행하면 대부분의 형식 오류가 고쳐집니다. uv가 없으면 `pip install ruff` 후 `ruff`로 실행합니다.

### 핫픽스

배포된 서비스의 장애나 보안 문제처럼 급한 수정에만 사용합니다. 급하지 않은 버그와 아직 배포되지 않은 기능의 버그는 `develop`에서 고칩니다.

1. 버그 양식으로 이슈를 만들고 `hotfix` 라벨을 붙입니다.
2. 최신 `main`에서 `hotfix/<이슈번호>-<설명>` 브랜치를 만듭니다. `develop`에서 만들면 완성되지 않은 기능까지 함께 배포됩니다.
3. 해당 문제만 고칩니다. 리팩토링이나 다른 수정은 섞지 않습니다.
4. `main`으로 PR을 열고 `Closes #31`을 적습니다. 승인을 기다리지 않고 CI를 통과하면 **Create a merge commit**으로 병합합니다.
5. 배포된 서비스에서 고쳐졌는지 확인합니다. 문제가 커졌다면 PR을 Revert합니다.
6. `main`에서 `develop`으로 PR을 열어 **Create a merge commit**으로 병합합니다. 빠뜨리면 `develop`에 버그가 남고 다음 릴리스에서 충돌할 수 있습니다.

## 보안

저장소가 공개되어 있으므로 비밀값과 토큰은 커밋 대상에서 제외합니다.
