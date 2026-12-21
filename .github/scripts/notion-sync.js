// GitHub 이슈/PR 상태를 Notion 데이터베이스("GitHub 이슈 · PR")에 동기화합니다.
// .github/workflows/notion-sync.yml 에서 actions/github-script로 실행됩니다.
//
// 매번 GitHub의 "현재 상태"를 다시 읽어서 계산하므로, 같은 항목이 여러 번 동기화돼도 결과는 같습니다.
//
// 이슈와 PR 연결 ("작업 PR")
//   - PR의 작업 브랜치 이름이 type/이슈번호-설명 이면 그 이슈의 작업 PR입니다. (예: feat/12-chat-api → #12)
//   - 기본 브랜치(main)로 가는 PR 본문의 Closes #번호 도 연결로 봅니다.
//   - 릴리스 PR(develop → main)은 작업 PR이 아니며, PR 행으로 따로 표시됩니다.
//
// 상태 규칙
//   이슈
//     닫힘(완료)                               → 완료
//     닫힘(Not planned, 중복)                  → 취소
//     작업 PR이 기본 브랜치(main)에 머지됨     → 완료     (머지 직후 이슈가 닫히기 전 잠깐의 틈 대비)
//     작업 PR이 리뷰 가능 상태                 → 리뷰 중
//     작업 PR이 Draft                          → 진행 중
//     작업 PR이 develop 등 다른 브랜치에 머지됨 → 배포 대기 (릴리스 PR이 main에 머지돼 이슈가 닫히면 완료)
//     작업 브랜치가 있음                       → 진행 중
//     그 외                                    → 할 일
//   이슈와 연결되지 않은 PR, 릴리스 PR (PR 행이 따로 생김)
//     머지 → 완료 / 닫힘 → 취소 / Draft → 진행 중 / 그 외 → 리뷰 중

'use strict';

const NOTION_API = 'https://api.notion.com/v1';
const NOTION_VERSION = '2025-09-03';

// 릴리스 PR의 출발 브랜치 (develop → main)
const RELEASE_BRANCH = 'develop';

// Notion 데이터베이스의 속성 이름
const P = {
  title: '제목',
  status: '상태',
  repo: '레포',
  kind: '종류',
  labels: '라벨',
  assignees: '담당자',
  number: '번호',
  url: 'GitHub',
  linkedPr: '연결된 PR',
  createdAt: '생성일',
  closedAt: '완료일',
};

// feat/12-chat-api → 12
const BRANCH_ISSUE_RE = /^[a-z]+\/(\d+)-/i;

const PR_FIELDS = 'url state isDraft headRefName baseRefName updatedAt';

const ISSUE_QUERY = `
  query ($owner: String!, $repo: String!, $number: Int!) {
    repository(owner: $owner, name: $repo) {
      defaultBranchRef { name }
      issue(number: $number) {
        number title url state stateReason createdAt closedAt
        assignees(first: 20) { nodes { login } }
        labels(first: 20) { nodes { name } }
        closedByPullRequestsReferences(first: 20, includeClosedPrs: true) {
          nodes { ${PR_FIELDS} }
        }
      }
      refs(refPrefix: "refs/heads/", first: 100) { nodes { name } }
    }
  }`;

const PR_LIST_QUERY = `
  query ($owner: String!, $repo: String!, $after: String) {
    repository(owner: $owner, name: $repo) {
      pullRequests(first: 100, after: $after, orderBy: { field: CREATED_AT, direction: DESC }) {
        pageInfo { hasNextPage endCursor }
        nodes { ${PR_FIELDS} }
      }
    }
  }`;

const PR_QUERY = `
  query ($owner: String!, $repo: String!, $number: Int!) {
    repository(owner: $owner, name: $repo) {
      pullRequest(number: $number) {
        number title url state isDraft headRefName baseRefName createdAt closedAt
        author { login }
        assignees(first: 20) { nodes { login } }
        labels(first: 20) { nodes { name } }
        closingIssuesReferences(first: 20) {
          nodes { number repository { name owner { login } } }
        }
      }
    }
  }`;

function branchIssueNumber(branchName) {
  const match = BRANCH_ISSUE_RE.exec(branchName || '');
  return match ? Number(match[1]) : null;
}

function isReleasePr(pr) {
  return pr.headRefName === RELEASE_BRANCH;
}

// 이슈의 작업 PR = 닫기 키워드로 연결된 PR + 브랜치 이름에 이슈 번호가 있는 같은 레포 PR (릴리스 PR 제외)
function collectWorkPrs(issueNumber, keywordLinkedPrs, repoPrs) {
  const byUrl = new Map();
  for (const pr of keywordLinkedPrs) byUrl.set(pr.url, pr);
  for (const pr of repoPrs) {
    if (branchIssueNumber(pr.headRefName) === issueNumber) byUrl.set(pr.url, pr);
  }
  return [...byUrl.values()].filter((pr) => !isReleasePr(pr));
}

function issueStatus({ issue, workPrs, branchNames, defaultBranch }) {
  if (issue.state === 'CLOSED') {
    return ['NOT_PLANNED', 'DUPLICATE'].includes(issue.stateReason) ? '취소' : '완료';
  }
  // 다시 열린 이슈는 예전에 머지된 PR을 무시합니다.
  const merged = issue.stateReason === 'REOPENED' ? [] : workPrs.filter((pr) => pr.state === 'MERGED');
  if (merged.some((pr) => pr.baseRefName === defaultBranch)) return '완료';
  const openPrs = workPrs.filter((pr) => pr.state === 'OPEN');
  if (openPrs.some((pr) => !pr.isDraft)) return '리뷰 중';
  if (openPrs.length > 0) return '진행 중';
  if (merged.length > 0) return '배포 대기';
  if (branchNames.some((name) => branchIssueNumber(name) === issue.number)) return '진행 중';
  return '할 일';
}

function pullStatus(pr) {
  if (pr.state === 'MERGED') return '완료';
  if (pr.state === 'CLOSED') return '취소';
  return pr.isDraft ? '진행 중' : '리뷰 중';
}

// 열린 PR → 머지된 PR → 닫힌 PR 순서, 같은 상태면 최근 것
function pickLinkedPrUrl(prs) {
  const rank = { OPEN: 0, MERGED: 1, CLOSED: 2 };
  const [best] = [...prs].sort(
    (a, b) => rank[a.state] - rank[b.state] || b.updatedAt.localeCompare(a.updatedAt),
  );
  return best ? best.url : null;
}

// GitHub의 UTC 시각을 한국 날짜(YYYY-MM-DD)로
function kstDate(iso) {
  return new Date(new Date(iso).getTime() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

function buildProperties(item) {
  // Notion 선택 옵션 이름에는 쉼표를 쓸 수 없습니다.
  const options = (names) =>
    [...new Set(names)].map((name) => ({ name: name.replace(/,/g, ' ').slice(0, 100) }));
  return {
    [P.title]: { title: [{ type: 'text', text: { content: item.title.slice(0, 2000) } }] },
    [P.status]: { status: { name: item.status } },
    [P.repo]: { select: { name: item.repo } },
    [P.kind]: { select: { name: item.kind } },
    [P.labels]: { multi_select: options(item.labels) },
    [P.assignees]: { multi_select: options(item.assignees) },
    [P.number]: { number: item.number },
    [P.url]: { url: item.url },
    [P.linkedPr]: { url: item.linkedPr || null },
    [P.createdAt]: { date: { start: kstDate(item.createdAt) } },
    [P.closedAt]: item.closedAt ? { date: { start: kstDate(item.closedAt) } } : { date: null },
  };
}

function createNotionClient(token, dataSourceId) {
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  async function request(method, path, body) {
    for (let attempt = 1; ; attempt += 1) {
      const res = await fetch(`${NOTION_API}${path}`, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          'Notion-Version': NOTION_VERSION,
          'Content-Type': 'application/json',
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (res.ok) return res.json();

      const retryable = res.status === 429 || res.status === 409 || res.status >= 500;
      if (!retryable || attempt >= 5) {
        throw new Error(`Notion API ${method} ${path} 실패 (${res.status}): ${await res.text()}`);
      }
      const retryAfter = Number(res.headers.get('retry-after'));
      await sleep((retryAfter > 0 ? retryAfter : 2 ** attempt) * 1000);
    }
  }

  // 레포 + 번호로 행 찾기 (같은 레포 안에서 이슈와 PR 번호는 겹치지 않음)
  async function find(repo, number) {
    const res = await request('POST', `/data_sources/${dataSourceId}/query`, {
      filter: {
        and: [
          { property: P.repo, select: { equals: repo } },
          { property: P.number, number: { equals: number } },
        ],
      },
      sorts: [{ timestamp: 'created_time', direction: 'ascending' }],
    });
    return res.results;
  }

  async function trash(pageId) {
    await request('PATCH', `/pages/${pageId}`, { in_trash: true });
  }

  return {
    async upsert(repo, number, properties) {
      const [page, ...duplicates] = await find(repo, number);
      // 이벤트가 동시에 들어와 같은 행이 두 번 만들어졌다면 정리
      for (const duplicate of duplicates) await trash(duplicate.id);
      if (page) {
        await request('PATCH', `/pages/${page.id}`, { properties });
      } else {
        await request('POST', '/pages', {
          parent: { type: 'data_source_id', data_source_id: dataSourceId },
          properties,
        });
      }
    },
    async remove(repo, number) {
      for (const page of await find(repo, number)) await trash(page.id);
    },
  };
}

module.exports = async ({ github, context, core }) => {
  const token = process.env.NOTION_TOKEN;
  const dataSourceId = process.env.NOTION_DATA_SOURCE_ID;
  if (!token || !dataSourceId) {
    core.notice('NOTION_TOKEN(secret) 또는 NOTION_DATA_SOURCE_ID(variable)가 없어 Notion 동기화를 건너뜁니다.');
    return;
  }

  const notion = createNotionClient(token, dataSourceId);
  const { owner, repo } = context.repo;
  const { eventName, payload } = context;

  async function graphql(query, variables, label) {
    try {
      return await github.graphql(query, variables);
    } catch (err) {
      core.warning(`${label}을(를) GitHub에서 읽지 못해 건너뜁니다: ${err.message}`);
      return null;
    }
  }

  // 레포의 PR 목록 (한 번 실행 동안 캐시)
  const repoPrsCache = new Map();
  async function listRepoPrs(targetRepo) {
    if (!repoPrsCache.has(targetRepo)) {
      const prs = [];
      let after = null;
      do {
        const data = await graphql(PR_LIST_QUERY, { owner, repo: targetRepo, after }, `${targetRepo} PR 목록`);
        if (!data) break;
        const page = data.repository.pullRequests;
        prs.push(...page.nodes);
        after = page.pageInfo.hasNextPage ? page.pageInfo.endCursor : null;
      } while (after);
      repoPrsCache.set(targetRepo, prs);
    }
    return repoPrsCache.get(targetRepo);
  }

  // 성공하면 true
  async function syncIssue(issueRepo, number) {
    const data = await graphql(ISSUE_QUERY, { owner, repo: issueRepo, number }, `${issueRepo}#${number}`);
    const issue = data && data.repository && data.repository.issue;
    if (!issue) return false;

    const workPrs = collectWorkPrs(
      number,
      issue.closedByPullRequestsReferences.nodes,
      await listRepoPrs(issueRepo),
    );
    const status = issueStatus({
      issue,
      workPrs,
      branchNames: data.repository.refs.nodes.map((ref) => ref.name),
      defaultBranch: data.repository.defaultBranchRef && data.repository.defaultBranchRef.name,
    });
    await notion.upsert(
      issueRepo,
      number,
      buildProperties({
        title: issue.title,
        status,
        repo: issueRepo,
        kind: '이슈',
        labels: issue.labels.nodes.map((l) => l.name),
        assignees: issue.assignees.nodes.map((a) => a.login),
        number,
        url: issue.url,
        linkedPr: pickLinkedPrUrl(workPrs),
        createdAt: issue.createdAt,
        closedAt: issue.closedAt,
      }),
    );
    core.info(`이슈 ${issueRepo}#${number} → ${status}`);
    return true;
  }

  async function syncPull(number) {
    const data = await graphql(PR_QUERY, { owner, repo, number }, `${repo}#${number}`);
    const pr = data && data.repository && data.repository.pullRequest;
    if (!pr) return;

    // 닫기 키워드로 연결된 이슈 (같은 Org 안만)
    const keywordIssues = pr.closingIssuesReferences.nodes
      .filter((issue) => issue.repository.owner.login === owner)
      .map((issue) => ({ repo: issue.repository.name, number: issue.number }));

    if (!isReleasePr(pr)) {
      const branchIssue = branchIssueNumber(pr.headRefName);
      const linked = [...keywordIssues];
      if (branchIssue && !linked.some((i) => i.repo === repo && i.number === branchIssue)) {
        linked.push({ repo, number: branchIssue });
      }
      let synced = false;
      for (const issue of linked) synced = (await syncIssue(issue.repo, issue.number)) || synced;
      if (synced) {
        // 이슈와 연결된 작업 PR은 따로 행을 두지 않고, 이슈 행의 상태로 보여줍니다.
        await notion.remove(repo, number);
        return;
      }
    }

    // 이슈와 연결되지 않은 PR, 릴리스 PR → PR 행
    const status = pullStatus(pr);
    const assignees = pr.assignees.nodes.map((a) => a.login);
    await notion.upsert(
      repo,
      number,
      buildProperties({
        title: pr.title,
        status,
        repo,
        kind: 'PR',
        labels: pr.labels.nodes.map((l) => l.name),
        assignees: assignees.length > 0 || !pr.author ? assignees : [pr.author.login],
        number,
        url: pr.url,
        linkedPr: null,
        createdAt: pr.createdAt,
        closedAt: pr.closedAt,
      }),
    );
    core.info(`PR ${repo}#${number} → ${status}`);

    // 릴리스 PR에 포함된 이슈도 최신 상태로 맞춥니다. (머지되면 이슈가 닫혀 완료)
    if (isReleasePr(pr)) {
      for (const issue of keywordIssues) await syncIssue(issue.repo, issue.number);
    }
  }

  async function syncAll() {
    const items = await github.paginate(github.rest.issues.listForRepo, {
      owner,
      repo,
      state: 'all',
      per_page: 100,
    });
    core.info(`전체 동기화: 이슈/PR ${items.length}개`);
    for (const item of items) {
      if (item.pull_request) await syncPull(item.number);
      else await syncIssue(repo, item.number);
    }
  }

  switch (eventName) {
    case 'issues':
      if (['deleted', 'transferred'].includes(payload.action)) {
        await notion.remove(repo, payload.issue.number);
        core.info(`이슈 ${repo}#${payload.issue.number} → Notion에서 삭제`);
      } else {
        await syncIssue(repo, payload.issue.number);
      }
      break;

    case 'pull_request':
      await syncPull(payload.pull_request.number);
      break;

    case 'create':
    case 'delete': {
      // 작업 브랜치가 생기면 "진행 중", 지워지면 다시 계산
      const number = payload.ref_type === 'branch' ? branchIssueNumber(payload.ref) : null;
      if (number) await syncIssue(repo, number);
      else core.info(`이슈 번호가 없는 ref라 건너뜁니다: ${payload.ref}`);
      break;
    }

    case 'workflow_dispatch':
    case 'schedule':
      await syncAll();
      break;

    default:
      core.info(`처리하지 않는 이벤트입니다: ${eventName}`);
  }
};

// 테스트용
module.exports._internal = {
  branchIssueNumber,
  isReleasePr,
  collectWorkPrs,
  issueStatus,
  pullStatus,
  pickLinkedPrUrl,
  kstDate,
  buildProperties,
};
