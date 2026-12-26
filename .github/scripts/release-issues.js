// 릴리스 PR(develop → main) 본문에 작업이 끝난 이슈를 "Closes #번호"로 적습니다.
//
// - 대상: 릴리스에 포함된 작업 PR의 "관련 이슈 #번호" 또는 브랜치 이름(type/번호-설명)의 이슈
// - 이슈의 작업 목록에 체크하지 않은 항목이 있으면 끝나지 않은 것으로 보고 닫지 않습니다.
// - 아래 표시 사이만 다시 씁니다. 사람이 쓴 내용은 그대로 둡니다.
const START = '<!-- release-issues:start -->';
const END = '<!-- release-issues:end -->';

function issueNumbers(pr) {
  const numbers = new Set();
  const branch = /^[a-z]+\/(\d+)-/i.exec(pr.head.ref);
  if (branch) numbers.add(Number(branch[1]));
  const body = (pr.body || '').replace(/<!--[\s\S]*?-->/g, '');
  // "관련 이슈 #12, #13"처럼 한 줄에 여러 개를 적을 수 있습니다. 다른 저장소의 이슈는 제외됩니다.
  for (const [, list] of body.matchAll(/관련 이슈[ \t]*:?[ \t]*(#\d+(?:[ \t]*,[ \t]*#\d+)*)/g)) {
    for (const [, number] of list.matchAll(/#(\d+)/g)) numbers.add(Number(number));
  }
  return numbers;
}

module.exports = async function releaseIssues({ github, context, core }) {
  const pull_number = context.payload.pull_request.number;
  const commits = await github.paginate(github.rest.pulls.listCommits, {
    ...context.repo, pull_number, per_page: 100,
  });

  const numbers = new Set();
  for (const { sha } of commits) {
    const { data } = await github.rest.repos.listPullRequestsAssociatedWithCommit({
      ...context.repo, commit_sha: sha,
    });
    for (const pr of data.filter((item) => item.merged_at && item.base.ref === 'develop')) {
      for (const number of issueNumbers(pr)) numbers.add(number);
    }
  }

  const done = [];
  const remaining = [];
  for (const issue_number of [...numbers].sort((a, b) => a - b)) {
    let issue;
    try {
      ({ data: issue } = await github.rest.issues.get({ ...context.repo, issue_number }));
    } catch (err) {
      if (err.status === 404 || err.status === 410) continue; // 없거나 삭제된 번호
      throw err;
    }
    if (issue.pull_request || issue.state !== 'open') continue;
    const unchecked = /^\s*[-*] \[ \]/m.test(issue.body || '');
    (unchecked ? remaining : done).push(issue_number);
  }

  const lines = done.map((number) => `- Closes #${number}`);
  if (remaining.length) {
    lines.push(`- 작업 목록이 남아 닫지 않는 이슈: ${remaining.map((n) => `#${n}`).join(', ')}`);
  }
  const block = lines.length ? [START, '### 이번 릴리스의 이슈', ...lines, END].join('\n') : '';

  // 그사이 사람이 고친 본문을 덮어쓰지 않도록 최신 본문을 다시 읽습니다.
  const { data: release } = await github.rest.pulls.get({ ...context.repo, pull_number });
  const current = (release.body || '').replace(/\r\n/g, '\n');
  const pattern = new RegExp(`${START}[\\s\\S]*?${END}`);
  let next = current;
  if (pattern.test(current)) next = current.replace(pattern, block);
  else if (block) next = `${current.trimEnd()}\n\n${block}`.trimStart();

  if (next === current) {
    core.info('본문을 바꿀 것이 없습니다.');
    return;
  }
  await github.rest.pulls.update({ ...context.repo, pull_number, body: next });
  core.info(`닫을 이슈: ${done.join(', ') || '없음'} / 남은 이슈: ${remaining.join(', ') || '없음'}`);
};
