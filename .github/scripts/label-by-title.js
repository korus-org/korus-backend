// 이슈·PR의 제목과 본문 체크박스에 맞는 라벨을 자동으로 붙입니다.
// (예: "feat, test: 챗봇 API 구현" + 본문 체크박스 → feature, test)
//
// - 이슈·PR을 만들 때(opened)와 제목·본문의 유형이 바뀔 때(edited)만 동작합니다.
//   사람이 나중에 수동으로 바꾼 라벨은 유형 변경이 없는 한 그대로 둡니다.
// - 아래 표(MANAGED)에 있는 라벨만 동기화합니다. hotfix, priority 같은 다른 라벨은 제거하지 않습니다.
// - PR 브랜치가 hotfix/로 시작하면 hotfix 라벨을 함께 추가합니다.
// - 제목과 본문 어느 쪽에서도 유형을 찾지 못하면 아무것도 하지 않습니다.
'use strict';

const LABEL_BY_TYPE = {
  feat: 'feature',
  feature: 'feature',
  fix: 'bug',
  bug: 'bug',
  refactor: 'refactor',
  docs: 'docs',
  ci: 'ci',
  test: 'test',
  chore: 'chore',
};
const MANAGED = new Set(Object.values(LABEL_BY_TYPE));

const TYPE_SECTION_HEADING_RE = /^#{2,3}\s+.*(?:변경 유형|추가 관련 유형)/;
const NEXT_HEADING_RE = /^#{1,3}\s+/;
const CHECKED_TYPE_RE = /^\s*-\s*\[[xX]\]\s*.*\(([a-z]+)\)\s*$/i;

function labelsFromTitle(title) {
  const match = /^\s*([^:]+):/.exec(title || '');
  if (!match) return [];

  const tokens = match[1]
    .split(/[,/+&]/)
    .map((token) => token.trim())
    .filter(Boolean);
  if (tokens.length === 0) return [];

  const labels = [];
  for (const token of tokens) {
    const typeMatch = /^([a-z]+)\s*(?:\([^)]*\))?\s*!?$/i.exec(token);
    const type = typeMatch && typeMatch[1].toLowerCase();
    if (!type || !Object.hasOwn(LABEL_BY_TYPE, type)) {
      return []; // 일반 문장에 콜론이 들어간 경우 오탐 방지
    }
    labels.push(LABEL_BY_TYPE[type]);
  }
  return labels;
}

function labelsFromBody(body) {
  if (!body) return [];

  const lines = String(body).split(/\r?\n/);
  const labels = [];
  let inTypeSection = false;

  for (const line of lines) {
    if (TYPE_SECTION_HEADING_RE.test(line)) {
      inTypeSection = true;
      continue;
    }
    if (inTypeSection && NEXT_HEADING_RE.test(line)) {
      inTypeSection = false;
      continue;
    }
    if (!inTypeSection) continue;

    const match = CHECKED_TYPE_RE.exec(line);
    if (!match) continue;
    const type = match[1].toLowerCase();
    if (Object.hasOwn(LABEL_BY_TYPE, type)) {
      labels.push(LABEL_BY_TYPE[type]);
    }
  }
  return labels;
}

function collectManagedLabels(title, body) {
  return new Set([...labelsFromTitle(title), ...labelsFromBody(body)]);
}

function setsEqual(a, b) {
  if (a.size !== b.size) return false;
  for (const item of a) {
    if (!b.has(item)) return false;
  }
  return true;
}

async function labelByTitle({ github, context, core }) {
  const { action, issue, pull_request: pr, changes } = context.payload;
  const item = pr || issue;
  if (!item) {
    core.info('이슈 또는 PR 이벤트가 아니어서 건너뜁니다.');
    return;
  }

  const isPr = Boolean(pr);
  const desiredManaged = collectManagedLabels(item.title, item.body);
  const extraLabels = isPr && pr.head && /^hotfix\//i.test(pr.head.ref) ? ['hotfix'] : [];

  if (action === 'edited') {
    const beforeTitle = changes && changes.title ? changes.title.from : item.title;
    const beforeBody = changes && changes.body ? changes.body.from : item.body;
    const beforeManaged = collectManagedLabels(beforeTitle, beforeBody);
    if (setsEqual(beforeManaged, desiredManaged)) {
      core.info(`#${item.number}: 제목·본문의 유형이 그대로라 라벨을 바꾸지 않습니다.`);
      return;
    }
  }

  if (desiredManaged.size === 0 && extraLabels.length === 0) {
    core.info(`#${item.number}: 제목·본문에서 유형을 찾지 못해 라벨을 바꾸지 않습니다.`);
    return;
  }

  const target = { ...context.repo, issue_number: item.number };
  const { data } = await github.rest.issues.listLabelsOnIssue({ ...target, per_page: 100 });
  const current = data.map((entry) => entry.name);

  const toAdd = [...new Set([...desiredManaged, ...extraLabels])].filter((name) => !current.includes(name));
  if (toAdd.length > 0) {
    await github.rest.issues.addLabels({ ...target, labels: toAdd });
  }

  const toRemove =
    desiredManaged.size > 0
      ? current.filter((name) => MANAGED.has(name) && !desiredManaged.has(name))
      : [];
  for (const name of toRemove) {
    try {
      await github.rest.issues.removeLabel({ ...target, name });
    } catch (err) {
      if (err.status !== 404) throw err; // 그사이 사람이 먼저 뗀 라벨
    }
  }

  const applied = [...new Set([...desiredManaged, ...extraLabels])];
  core.info(`#${item.number}: [${applied.join(', ')}] 라벨로 맞췄습니다.`);
}

labelByTitle.labelsFromTitle = labelsFromTitle;
labelByTitle.labelsFromBody = labelsFromBody;
labelByTitle.collectManagedLabels = collectManagedLabels;
module.exports = labelByTitle;
