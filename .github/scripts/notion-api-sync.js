'use strict';

const { readFileSync } = require('node:fs');
const { parseArgs } = require('node:util');
const { setTimeout: sleep } = require('node:timers/promises');
const { buildSpecs, formatPreview, getContentHash } = require('./openapi-notion.js');

const NOTION_API = 'https://api.notion.com/v1';
const NOTION_VERSION = '2025-09-03';
const TOGGLE_TITLE = '자동 생성 명세';
const MANAGED_TOGGLE = /^자동 생성 명세(?: \[[a-f0-9]{16}\])?$/;
const PRESERVED_PROPERTIES = new Set(['API 명', '요약']);
const PROPERTY_TYPES = {
  'API 명': 'title', '요약': 'rich_text', Endpoint: 'rich_text', Method: 'select',
  'Content-Type': 'select', '성공 코드': 'select', '구현 상태': 'select', '도메인': 'select', 'DB 쓰기': 'select',
};

function richText(value) {
  const characters = Array.from(value);
  const parts = [];
  for (let offset = 0; offset < characters.length; offset += 1000) {
    parts.push({ type: 'text', text: { content: characters.slice(offset, offset + 1000).join('') } });
  }
  return parts;
}

function plainText(items = []) {
  return items.map((item) => item.plain_text ?? item.text?.content ?? '').join('');
}

function textBlock(type, value) {
  return { type, [type]: { rich_text: richText(value) } };
}

function buildBlocks(sections) {
  const blocks = [];
  for (const { heading, text, headers, rows } of sections) {
    if (heading) blocks.push(textBlock('heading_2', heading));
    if (text) blocks.push(textBlock('paragraph', text));
    if (!headers) continue;
    for (let offset = 0; offset < rows.length; offset += 99) {
      blocks.push({
        type: 'table', table: {
          table_width: headers.length, has_column_header: true, has_row_header: false,
          children: [headers, ...rows.slice(offset, offset + 99)].map((row) => ({
            type: 'table_row', table_row: { cells: row.map(richText) },
          })),
        },
      });
    }
  }
  return blocks;
}

function serializeBlock(block) {
  const body = block[block.type];
  return {
    object: 'block',
    ...block,
    [block.type]: body.children ? { ...body, children: body.children.map(serializeBlock) } : body,
  };
}

function createNotionClient(token, dataSourceId) {
  const sourcePath = `/data_sources/${encodeURIComponent(dataSourceId)}`;

  async function request(method, path, body, isRead = method === 'GET') {
    for (let attempt = 1; ; attempt += 1) {
      const response = await fetch(`${NOTION_API}${path}`, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          'Notion-Version': NOTION_VERSION,
          'Content-Type': 'application/json',
        },
        body: body ? JSON.stringify(body) : undefined,
        signal: AbortSignal.timeout(30000),
      });
      if (response.ok) return response.json();
      const retryable = response.status === 429 || (isRead && response.status >= 500);
      if (!retryable || attempt >= 5) {
        const hint = response.status === 404 && path.startsWith(sourcePath)
          ? ' 대상 DB에 NOTION_TOKEN의 integration을 연결했는지 확인하세요.' : '';
        throw new Error(`Notion API ${method} ${path}: HTTP ${response.status}.${hint}`);
      }
      await response.body?.cancel();
      await sleep((Number(response.headers.get('retry-after')) || 2 ** attempt) * 1000);
    }
  }

  async function listAll(readPage) {
    const records = [];
    let cursor;
    do {
      const page = await readPage(cursor);
      records.push(...page.results);
      cursor = page.has_more ? page.next_cursor : undefined;
    } while (cursor);
    return records;
  }

  return {
    getDataSource: () => request('GET', sourcePath),
    listPages: () => listAll((start_cursor) => request('POST', `${sourcePath}/query`, { page_size: 100, start_cursor }, true)),
    listBlocks: (id) => listAll((cursor) => {
      const query = new URLSearchParams({ page_size: '100' });
      if (cursor) query.set('start_cursor', cursor);
      return request('GET', `/blocks/${id}/children?${query}`);
    }),
    createPage: (properties) => request('POST', '/pages', {
      parent: { type: 'data_source_id', data_source_id: dataSourceId }, properties,
    }),
    updatePage: (id, properties) => request('PATCH', `/pages/${id}`, { properties }),
    appendBlocks: async (id, blocks) => {
      const created = [];
      for (let offset = 0; offset < blocks.length; offset += 8) {
        // API 요청에만 블록 유형을 붙여 본문이 같으면 기존 해시를 사용합니다.
        const children = blocks.slice(offset, offset + 8).map(serializeBlock);
        const { results } = await request('PATCH', `/blocks/${id}/children`, { children });
        created.push(...results);
      }
      return created;
    },
    updateToggle: (id, title) => request('PATCH', `/blocks/${id}`, { toggle: { rich_text: richText(title) } }),
    deleteBlock: (id) => request('DELETE', `/blocks/${id}`),
  };
}

function getPageKey(page) {
  const method = page.properties.Method?.select?.name;
  const endpoint = plainText(page.properties.Endpoint?.rich_text).trim();
  return method && endpoint ? `${method} ${endpoint}` : null;
}

function getPropertyChanges(source, properties, page) {
  const changes = {};
  for (const [name, value] of Object.entries(properties)) {
    const type = PROPERTY_TYPES[name];
    const definition = source.properties[name];
    if (definition?.type !== type) throw new Error(`노션 속성 ${name}의 유형은 ${type}이어야 합니다.`);
    const current = page?.properties[name]?.[type];
    if (type === 'select') {
      // 미등록 이름으로 저장하면 노션이 선택지를 추가할 수 있어, 확인한 기존 ID만 사용합니다.
      const option = definition.select.options.find((item) => item.name === value);
      if (!option) throw new Error(`노션 속성 ${name}에 등록되지 않은 선택지 ${value}`);
      if (current?.id !== option.id) changes[name] = { select: { id: option.id } };
    } else {
      const existing = plainText(current);
      if (PRESERVED_PROPERTIES.has(name) && existing.trim()) continue;
      if (existing !== value) changes[name] = { [type]: richText(value) };
    }
  }
  return changes;
}

async function syncSpecs(notion, specs, { apply = false, info = console.log, warn = console.warn } = {}) {
  const source = await notion.getDataSource();
  const pages = await notion.listPages();
  const pagesByKey = new Map();
  for (const page of pages) {
    const key = getPageKey(page);
    if (!specs.has(key)) {
      warn(`노션에만 있는 API ${key ?? page.id}`);
      continue;
    }
    const matches = pagesByKey.get(key) ?? [];
    matches.push(page);
    pagesByKey.set(key, matches);
  }

  // 기존 선택지와 속성을 모두 확인한 다음 쓰기를 시작합니다.
  const plans = [];
  for (const [key, spec] of specs) {
    if (!spec) continue;
    const [page, ...duplicates] = pagesByKey.get(key) ?? [];
    if (duplicates.length) {
      warn(`노션에 같은 API 행이 여러 개 있어 건너뜁니다 ${key}`);
      continue;
    }
    plans.push({ key, page, spec, changes: getPropertyChanges(source, spec.properties, page) });
  }

  let updatedCount = 0;
  for (const { key, page, spec, changes } of plans) {
    const blocks = buildBlocks(spec.sections);
    const title = `${TOGGLE_TITLE} [${getContentHash(spec.properties, blocks)}]`;
    const root = page ? await notion.listBlocks(page.id) : [];
    const toggles = root.filter((block) => block.type === 'toggle' && MANAGED_TOGGLE.test(plainText(block.toggle.rich_text)));
    if (toggles.length > 1) {
      warn(`자동 생성 명세 토글이 여러 개 있어 건너뜁니다 ${key}`);
      continue;
    }
    const [toggle] = toggles;
    const rewrite = !toggle?.has_children || plainText(toggle.toggle.rich_text) !== title;
    const hasChanges = Object.keys(changes).length > 0;
    if (!rewrite && !hasChanges) continue;
    updatedCount += 1;
    if (!apply) {
      const preview = {
        properties: Object.fromEntries(Object.keys(changes).map((name) => [name, spec.properties[name]])),
        sections: rewrite ? spec.sections : [],
      };
      info(`[dry-run] ${page ? '갱신' : '생성'} ${title}\n${formatPreview(key, preview)}`);
      continue;
    }
    const id = page?.id ?? (await notion.createPage(changes)).id;
    if (page && hasChanges) await notion.updatePage(id, changes);
    if (rewrite) {
      let managed = toggle;
      if (managed) {
        // 먼저 해시를 비워 둬야 쓰기 도중 실패해도 다음 실행에서 본문을 다시 생성합니다.
        await notion.updateToggle(managed.id, TOGGLE_TITLE);
        for (const child of await notion.listBlocks(managed.id)) await notion.deleteBlock(child.id);
      } else {
        [managed] = await notion.appendBlocks(id, [textBlock('toggle', TOGGLE_TITLE)]);
      }
      await notion.appendBlocks(managed.id, blocks);
      await notion.updateToggle(managed.id, title);
    }
    info(`${page ? '갱신' : '생성'} ${key}`);
  }
  info(`${apply ? '동기화' : 'dry-run'} ${updatedCount}건`);
}

async function main({ file, apply = false, offline = false, endpoint, info, warn }) {
  const specs = buildSpecs(JSON.parse(readFileSync(file, 'utf8')));
  if (endpoint && !specs.get(endpoint)) throw new Error(`출력할 API를 찾을 수 없습니다 ${endpoint}`);
  if (offline) {
    if (apply) throw new Error('오프라인에서는 dry-run만 실행할 수 있습니다.');
    for (const [key, spec] of specs) if (spec && (!endpoint || key === endpoint)) info(formatPreview(key, spec));
    return;
  }
  if (endpoint) throw new Error('개별 API 출력은 오프라인에서만 사용할 수 있습니다.');
  const { NOTION_TOKEN, NOTION_API_DATA_SOURCE_ID } = process.env;
  if (!NOTION_TOKEN || !NOTION_API_DATA_SOURCE_ID) {
    throw new Error('NOTION_TOKEN secret과 NOTION_API_DATA_SOURCE_ID variable을 설정하세요.');
  }
  await syncSpecs(createNotionClient(NOTION_TOKEN, NOTION_API_DATA_SOURCE_ID), specs, { apply, info, warn });
}

module.exports = { createNotionClient, main, syncSpecs };

if (require.main === module) {
  const { values, positionals } = parseArgs({
    allowPositionals: true, options: { offline: { type: 'boolean' }, endpoint: { type: 'string' } },
  });
  main({ file: positionals[0], ...values, info: console.log, warn: console.warn }).catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
