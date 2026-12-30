'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const { buildSpecs } = require('./openapi-notion.js');
const { createNotionClient, syncSpecs } = require('./notion-api-sync.js');

const filepath = process.env.KORUS_OPENAPI_PATH;
const KEY = 'POST /api/v1/reports/ocr';
const ocrSpec = {
  properties: {
    'API 명': 'SEM 시료 사진 OCR 추출', 요약: '사진을 OCR로 읽습니다.',
    Method: 'POST', Endpoint: '/api/v1/reports/ocr', 'DB 쓰기': '없음 (무상태)',
  },
  sections: [{ heading: '개요', text: 'OCR' }, { heading: '요청', headers: ['필드명'], rows: [['files']] }],
};

test('실제 OpenAPI에서 OCR 중첩 필드와 오류 응답을 출력한다', { skip: !filepath }, () => {
  const document = JSON.parse(readFileSync(filepath, 'utf8'));
  const specs = buildSpecs(document);
  const { properties, sections } = specs.get(KEY);
  assert.equal(properties['Content-Type'], 'multipart/form-data');
  assert.equal(properties['성공 코드'], '200 OK');
  assert.equal(properties['도메인'], 'reports (기능 10 · OCR/측정값)');
  assert.equal(sections.flatMap((section) => section.rows ?? []).find((row) => row[0] === 'files')[1], 'File[]');
  assert.ok(sections.some((section) => section.rows?.some(([name]) => name === 'results[].fields[].bounding_poly[].x')));
  for (const code of ['400', '422', '503']) assert.ok(sections.some((section) => section.text?.startsWith(code)));
  assert.equal(specs.get('GET /health').properties['Content-Type'], '없음');
});

test('draft와 metrics는 발행하지 않고 바이너리, 리다이렉트, 분리된 경로 매개변수를 기록한다', () => {
  const document = {
    paths: {
      '/metrics': { get: {} },
      '/draft': { post: { 'x-spec-status': 'draft' } },
      '/api/v1/files/{id}/content': {
        parameters: [{ name: 'id', in: 'path', required: true, schema: { type: 'integer' } }],
        get: {
          tags: ['파일'], summary: '파일 다운로드', description: '원본 파일을 내려받습니다.',
          responses: {
            200: { content: { 'application/octet-stream': { schema: { type: 'string', format: 'binary' } } } },
            307: { headers: { Location: { schema: { type: 'string' } } } },
          },
        },
      },
    },
  };
  const specs = buildSpecs(document);
  assert.equal(specs.has('GET /metrics'), false);
  assert.equal(specs.get('POST /draft'), null);
  const { properties, sections } = specs.get('GET /api/v1/files/{id}/content');
  assert.equal(properties['Content-Type'], 'binary / redirect');
  assert.equal(properties['성공 코드'], '200 / 307');
  assert.ok(sections.some((section) => section.rows?.some(([name]) => name === 'path.id')));
});

function text(value) {
  return [{ plain_text: value }];
}

function fakeNotion() {
  const changes = [];
  const definition = {
    properties: {
      'API 명': { type: 'title' },
      요약: { type: 'rich_text' },
      Method: { type: 'select', select: { options: [{ id: 'post', name: 'POST' }] } },
      Endpoint: { type: 'rich_text' },
      'DB 쓰기': { type: 'select', select: { options: [{ id: 'none', name: '없음 (무상태)' }] } },
    },
  };
  const page = {
    id: 'page',
    properties: {
      'API 명': { title: text('수동 제목') },
      요약: { rich_text: [] },
      Method: { select: { id: 'post', name: 'POST' } },
      Endpoint: { rich_text: text('/api/v1/reports/ocr') },
      'DB 쓰기': { select: { id: 'previous', name: '수동 선택지' } },
    },
  };
  const legacy = { id: 'legacy', properties: { Method: page.properties.Method, Endpoint: { rich_text: text('/legacy') } } };
  const pages = [page, legacy];
  const managed = { id: 'managed', type: 'toggle', has_children: true, toggle: { rich_text: text('자동 생성 명세 [1234567890123456]') } };
  const root = [{ id: 'manual-heading', type: 'heading_2' }, { id: 'manual-toggle', type: 'toggle', toggle: { rich_text: text('참고') } }, managed];
  let children = [{ id: 'previous' }];
  const notion = {
    getDataSource: async () => definition,
    listPages: async () => pages,
    listBlocks: async (id) => id === 'managed' ? children : root,
    createPage: async (properties) => {
      changes.push(['createPage', properties]);
      return { id: 'created' };
    },
    updatePage: async (id, properties) => {
      changes.push(['updatePage', id, properties]);
      Object.assign(page.properties, properties);
    },
    appendBlocks: async (id, blocks) => {
      changes.push(['appendBlocks', id, blocks]);
      if (id === 'managed') {
        children = blocks.map((block, index) => ({ ...block, id: `child-${index}` }));
        managed.has_children = true;
      }
      return [managed];
    },
    updateToggle: async (id, title) => {
      changes.push(['updateToggle', id, title]);
      managed.toggle.rich_text = text(title);
    },
    deleteBlock: async (id) => {
      changes.push(['deleteBlock', id]);
      children = children.filter((child) => child.id !== id);
    },
  };
  return { notion, changes, page, pages, root, managed };
}

test('dry-run은 읽기만 하고, 적용 때 수동 속성·블록을 보존하며, 같은 명세를 재실행하면 쓰지 않는다', async () => {
  const { notion, changes, root } = fakeNotion();
  const { 'DB 쓰기': _, ...properties } = ocrSpec.properties;
  const specs = new Map([[KEY, { ...ocrSpec, properties }]]);
  const messages = [];
  const info = (message) => messages.push(message);
  const warn = info;

  await syncSpecs(notion, specs, { info, warn });
  assert.deepEqual(changes, []);
  assert.ok(messages.some((message) => message.includes('노션에만 있는 API POST /legacy')));
  assert.ok(messages.some((message) => message.includes('[dry-run] 갱신')));

  await syncSpecs(notion, specs, { apply: true, info, warn });
  assert.deepEqual(changes.map(([action, id]) => [action, id]), [
    ['updatePage', 'page'], ['updateToggle', 'managed'], ['deleteBlock', 'previous'],
    ['appendBlocks', 'managed'], ['updateToggle', 'managed'],
  ]);
  assert.deepEqual(Object.keys(changes[0][2]), ['요약']);
  assert.equal(changes[3][2].at(-1).type, 'table');
  assert.deepEqual(root.map((block) => block.id), ['manual-heading', 'manual-toggle', 'managed']);

  changes.length = 0;
  await syncSpecs(notion, specs, { apply: true, info, warn });
  assert.deepEqual(changes, []);
});

test('동일한 행은 생성하지 않고, x-db-write가 있는 새 경로에만 해당 선택지를 쓴다', async () => {
  const { notion, changes } = fakeNotion();
  const spec = { ...ocrSpec, properties: { ...ocrSpec.properties, Endpoint: '/other' } };
  await syncSpecs(notion, new Map([['POST /other', spec], [KEY, null]]), {
    apply: true, info: () => {}, warn: () => {},
  });
  assert.equal(changes[0][0], 'createPage');
  assert.deepEqual(changes[0][1]['DB 쓰기'], { select: { id: 'none' } });
  assert.equal(changes[1][0], 'appendBlocks');
  assert.equal(changes[1][1], 'created');
});

test('본문 쓰기에 실패하면 기존 토글에 남은 해시를 제거해 재시도할 수 있다', async () => {
  const { notion, changes, managed } = fakeNotion();
  const appendBlocks = notion.appendBlocks;
  const specs = new Map([[KEY, ocrSpec]]);
  const options = { apply: true, info: () => {}, warn: () => {} };
  notion.appendBlocks = async () => { throw new Error('본문 쓰기 실패'); };
  await assert.rejects(syncSpecs(notion, specs, options), /본문 쓰기 실패/);
  assert.equal(managed.toggle.rich_text[0].plain_text, '자동 생성 명세');
  notion.appendBlocks = appendBlocks;
  changes.length = 0;
  await syncSpecs(notion, specs, options);
  assert.match(managed.toggle.rich_text[0].plain_text, /^자동 생성 명세 \[[a-f0-9]{16}\]$/);
});

test('Notion에 보내는 토글과 본문 블록, 표의 자식 행에 object를 포함한다', async (context) => {
  const requests = [];
  context.mock.method(globalThis, 'fetch', async (url, { method, body }) => {
    requests.push({ url, method, children: JSON.parse(body).children });
    return Response.json({ results: [{ id: 'created-block' }] });
  });

  const notion = createNotionClient('test-token', 'source');
  const children = [
    { type: 'toggle', toggle: { rich_text: [] } },
    { type: 'heading_2', heading_2: { rich_text: [] } },
    { type: 'paragraph', paragraph: { rich_text: [] } },
    { type: 'table', table: { table_width: 1, children: [{ type: 'table_row', table_row: { cells: [[]] } }] } },
  ];
  assert.deepEqual(await notion.appendBlocks('page', children), [{ id: 'created-block' }]);

  const [request] = requests;
  assert.equal(request.method, 'PATCH');
  assert.equal(request.url, 'https://api.notion.com/v1/blocks/page/children');
  assert.deepEqual(request.children.map(({ type, object }) => [type, object]), [
    ['toggle', 'block'], ['heading_2', 'block'], ['paragraph', 'block'], ['table', 'block'],
  ]);
  assert.deepEqual(request.children[3].table.children, [
    { object: 'block', type: 'table_row', table_row: { cells: [[]] } },
  ]);
  assert.equal(Object.hasOwn(children[3].table.children[0], 'object'), false);
});
