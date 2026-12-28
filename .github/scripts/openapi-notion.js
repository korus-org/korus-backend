'use strict';

const { createHash } = require('node:crypto');
const { STATUS_CODES } = require('node:http');

const METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'trace']);
const DOMAINS = new Map([
  ['보고서', 'reports (기능 10 · OCR/측정값)'],
  ['파일', 'files (기능 18 · 파일)'],
  ['시스템', 'system (헬스체크)'],
]);
const IMPLEMENTED = '구현 완료';
const FIELD_HEADERS = ['필드명', '타입', '필수', '제약 조건', '설명'];

function resolve(document, node) {
  while (node?.$ref) {
    const { $ref, ...overrides } = node;
    if (!$ref.startsWith('#/')) throw new Error(`지원하지 않는 OpenAPI 참조 ${$ref}`);
    const target = $ref.slice(2).split('/').reduce((value, key) =>
      value?.[decodeURIComponent(key).replaceAll('~1', '/').replaceAll('~0', '~')], document);
    if (!target) throw new Error(`OpenAPI 참조를 찾을 수 없습니다 ${$ref}`);
    node = { ...target, ...overrides };
  }
  return node ?? {};
}

function schemaType(document, schema) {
  const variants = schema.anyOf ?? schema.oneOf;
  if (variants) return variants.map((value) => schemaType(document, resolve(document, value))).join(' | ');
  if (schema.allOf) return schema.allOf.map((value) => schemaType(document, resolve(document, value))).join(' & ');
  if (schema.type === 'array') {
    const itemType = schemaType(document, resolve(document, schema.items));
    return / [|&] /.test(itemType) ? `(${itemType})[]` : `${itemType}[]`;
  }
  if (schema.type === 'string' && (schema.format === 'binary' || schema.contentMediaType === 'application/octet-stream')) return 'File';
  return Array.isArray(schema.type) ? schema.type.join(' | ') : (schema.type ?? (schema.properties ? 'object' : '—'));
}

function constraints(schema) {
  const labels = {
    minimum: '최솟값', maximum: '최댓값', exclusiveMinimum: '초과', exclusiveMaximum: '미만',
    minLength: '최소 길이', maxLength: '최대 길이', minItems: '최소 개수', maxItems: '최대 개수',
    format: '형식', pattern: '패턴', enum: '허용값', const: '고정값', default: '기본값',
  };
  return Object.entries(labels)
    .filter(([key]) => Object.hasOwn(schema, key))
    .map(([key, label]) => `${label} ${JSON.stringify(schema[key])}`).join(' · ');
}

function fieldRows(document, node, name, required, ancestors = new Set()) {
  const schema = resolve(document, node);
  const row = [name, schemaType(document, schema), required ? '필수' : '선택', constraints(schema), schema.description ?? ''];
  return [row, ...childRows(document, node, name, ancestors)];
}

function childRows(document, node, prefix = '', ancestors = new Set()) {
  if (!node || (node.$ref && ancestors.has(node.$ref))) return [];
  const schema = resolve(document, node);
  const references = node.$ref ? new Set([...ancestors, node.$ref]) : ancestors;
  const fields = Object.entries(schema.properties ?? {}).flatMap(([name, value]) =>
    fieldRows(document, value, prefix ? `${prefix}.${name}` : name, schema.required?.includes(name), references));
  const variants = (schema.allOf ?? schema.anyOf ?? schema.oneOf ?? []).flatMap((value) =>
    childRows(document, value, prefix, references));
  const items = schema.items ? childRows(document, schema.items, `${prefix || '본문'}[]`, references) : [];
  return [...new Map([...fields, ...variants, ...items].map((row) => [JSON.stringify(row), row])).values()];
}

function bodyRows(document, node, required) {
  const fields = childRows(document, node);
  return fields.length ? fields : fieldRows(document, node, '본문', required);
}

function getContentType(request, successes) {
  const media = Object.keys(request.content ?? {});
  if (media.includes('multipart/form-data')) return 'multipart/form-data';
  if (media.includes('application/json')) return 'application/json';
  const hasBinaryOrRedirect = successes.some(([code, response]) =>
    code.startsWith('3') || Object.entries(response.content ?? {}).some(([type, content]) =>
      /^(application\/octet-stream|image\/|audio\/|video\/)/.test(type) || content.schema?.format === 'binary'));
  return hasBinaryOrRedirect ? 'binary / redirect' : '없음';
}

function statusLabel(code) {
  return STATUS_CODES[code] ? `${code} ${STATUS_CODES[code]}` : code;
}

function getSuccessCode(successes) {
  return successes.length === 1 ? statusLabel(successes[0][0]) : successes.map(([code]) => code).join(' / ');
}

function buildSections(document, method, path, operation, pathItem, body, responses) {
  const sections = [
    { heading: '개요', text: [`${method} ${path}`, IMPLEMENTED, operation.summary, operation.description].join('\n') },
    { heading: '요청 (Request)' },
  ];
  // 작업별 매개변수 선언이 같은 경로의 공통 선언에 우선합니다.
  const parameters = new Map([...(pathItem.parameters ?? []), ...(operation.parameters ?? [])]
    .map((parameter) => resolve(document, parameter)).map((parameter) => [`${parameter.in}.${parameter.name}`, parameter]));
  const rows = [...parameters].flatMap(([name, parameter]) =>
    fieldRows(document, { ...parameter.schema, ...(parameter.description && { description: parameter.description }) }, name, parameter.required));
  if (rows.length) sections.push({ text: '매개변수', headers: FIELD_HEADERS, rows });
  for (const [mediaType, { schema }] of Object.entries(body.content ?? {})) {
    sections.push({ text: `Content-Type: ${mediaType}`, headers: FIELD_HEADERS, rows: bodyRows(document, schema, body.required) });
  }
  if (!rows.length && !Object.keys(body.content ?? {}).length) sections.push({ text: '요청 매개변수와 본문 없음' });

  for (const [code, response] of responses.filter(([code]) => /^[23]/.test(code))) {
    sections.push({ heading: `성공 응답 (${statusLabel(code)})`, text: response.description });
    for (const [mediaType, { schema }] of Object.entries(response.content ?? {})) {
      sections.push({ text: mediaType, headers: FIELD_HEADERS, rows: bodyRows(document, schema, true) });
    }
    const headers = Object.entries(response.headers ?? {}).flatMap(([name, header]) => {
      const { schema, description, required } = resolve(document, header);
      return fieldRows(document, { ...schema, description }, name, required);
    });
    if (headers.length) sections.push({ text: '응답 헤더', headers: FIELD_HEADERS, rows: headers });
  }

  sections.push({ heading: '에러 응답' });
  const errors = responses.filter(([code]) => !/^[23]/.test(code));
  if (!errors.length) sections.push({ text: '선언된 에러 응답 없음' });
  for (const [code, response] of errors) {
    sections.push({ text: `${statusLabel(code)} · ${response.description}` });
    for (const [mediaType, { schema }] of Object.entries(response.content ?? {})) {
      sections.push({ text: mediaType, headers: FIELD_HEADERS, rows: bodyRows(document, schema, true) });
    }
  }
  return sections;
}

function buildSpecs(document) {
  const specs = new Map();
  for (const [path, pathItem] of Object.entries(document.paths)) {
    if (path === '/metrics') continue;
    for (const [verb, operation] of Object.entries(pathItem)) {
      if (!METHODS.has(verb)) continue;
      const method = verb.toUpperCase();
      const key = `${method} ${path}`;
      if (operation['x-spec-status'] === 'draft') {
        specs.set(key, null);
        continue;
      }
      const domain = (operation.tags ?? []).map((tag) => DOMAINS.get(tag)).find(Boolean);
      if (!domain) throw new Error(`${key} API 태그에 해당하는 노션 도메인이 없습니다.`);
      if (!operation.summary?.trim() || !operation.description?.trim()) {
        throw new Error(`${key} API에 summary와 description을 모두 적어 주세요.`);
      }
      const request = resolve(document, operation.requestBody);
      const responses = Object.entries(operation.responses).map(([code, response]) => [code, resolve(document, response)]);
      const successes = responses.filter(([code]) => /^[23]/.test(code));
      const properties = {
        'API 명': operation.summary,
        '요약': operation.description,
        Method: method,
        Endpoint: path,
        'Content-Type': getContentType(request, successes),
        '성공 코드': getSuccessCode(successes),
        '구현 상태': IMPLEMENTED,
        '도메인': domain,
      };
      if (Object.hasOwn(operation, 'x-db-write')) properties['DB 쓰기'] = operation['x-db-write'];
      const sections = buildSections(document, method, path, operation, pathItem, request, responses);
      specs.set(key, { properties, sections });
    }
  }
  return specs;
}

function getContentHash(properties, blocks) {
  return createHash('sha256').update(JSON.stringify({ properties, blocks })).digest('hex').slice(0, 16);
}

function formatPreview(key, spec) {
  const { properties, sections } = spec;
  const row = (values) => `| ${values.map((value) => String(value).replaceAll('|', '\\|').replaceAll('\n', ' ')).join(' | ')} |`;
  return [
    `### ${key}`, JSON.stringify(properties, null, 2),
    ...sections.flatMap(({ heading, text, headers, rows }) => [
      heading && `## ${heading}`, text,
      ...(headers ? [row(headers), row(headers.map(() => '---')), ...rows.map(row)] : []),
    ].filter(Boolean)),
  ].join('\n');
}

module.exports = { buildSpecs, formatPreview, getContentHash };
