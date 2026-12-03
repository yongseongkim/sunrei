import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const MESSAGES_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../messages');

function flatten(obj, prefix = '') {
  const out = new Map();
  for (const [key, value] of Object.entries(obj)) {
    const fullKey = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      for (const [k, v] of flatten(value, fullKey)) {
        out.set(k, v);
      }
    } else {
      out.set(fullKey, value);
    }
  }
  return out;
}

test('ko.json and en.json have identical non-empty message keys', () => {
  const ko = flatten(JSON.parse(fs.readFileSync(path.join(MESSAGES_DIR, 'ko.json'), 'utf8')));
  const en = flatten(JSON.parse(fs.readFileSync(path.join(MESSAGES_DIR, 'en.json'), 'utf8')));

  const missingInEn = [...ko.keys()].filter((k) => !en.has(k));
  const missingInKo = [...en.keys()].filter((k) => !ko.has(k));
  assert.deepEqual(missingInEn, [], `Keys missing in en.json: ${missingInEn.join(', ')}`);
  assert.deepEqual(missingInKo, [], `Keys missing in ko.json: ${missingInKo.join(', ')}`);

  for (const [key, val] of ko) {
    assert.equal(typeof val, 'string', `ko.json ${key} must be a string`);
    assert.ok(val.trim().length > 0, `ko.json ${key} must be non-empty`);
  }
  for (const [key, val] of en) {
    assert.equal(typeof val, 'string', `en.json ${key} must be a string`);
    assert.ok(val.trim().length > 0, `en.json ${key} must be non-empty`);
  }
});
