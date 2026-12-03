import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src');

// Tailwind v4-only class syntax that silently compiles to nothing in Tailwind 3.4.
const FORBIDDEN_PATTERNS = [
  { name: 'var(--spacing)', re: /--spacing\b/ },
  { name: 'v4 shorthand var utility like origin-(--...)', re: /(?:^|[\s"'`:])(?:[a-z-]+-)\(--[a-z0-9-]+\)/ },
  { name: 'v4 deep-child variant **:', re: /(?:^|[\s"'`])\*\*:/ },
  { name: 'v4 direct-child data variant *:data-', re: /(?:^|[\s"'`])\*:data-/ },
  { name: 'v4 direct-child arbitrary variant *:[', re: /(?:^|[\s"'`])\*:\[/ },
  { name: 'v4 has-data- variant', re: /(?:^|[\s"'`])has-data-\[/ },
  { name: 'v4 in-data- variant', re: /(?:^|[\s"'`])in-data-\[/ },
  { name: 'v4 shadow-xs utility', re: /(?:^|[\s"'`:])shadow-xs(?=$|[\s"'`])/ },
  { name: 'v4 rounded-xs utility', re: /(?:^|[\s"'`:])rounded-xs(?=$|[\s"'`])/ },
  { name: 'v4 outline-hidden utility', re: /(?:^|[\s"'`:])outline-hidden(?=$|[\s"'`])/ },
  { name: 'v4 @container/ prefix', re: /(?:^|[\s"'`])@container\// },
  { name: 'hsl() wrapping oklch sidebar var', re: /hsl\(var\(--sidebar-/ },
];

function walk(dir, files = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'api') continue;
      walk(full, files);
    } else if (/\.(ts|tsx)$/.test(entry.name)) {
      files.push(full);
    }
  }
  return files;
}

test('sunrei-admin uses only Tailwind 3.4 compatible utility syntax', () => {
  const violations = [];
  for (const file of walk(SRC_DIR)) {
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    const rel = path.relative(SRC_DIR, file);
    lines.forEach((line, idx) => {
      for (const { name, re } of FORBIDDEN_PATTERNS) {
        if (re.test(line)) {
          violations.push(`${rel}:${idx + 1} [${name}]: ${line.trim()}`);
        }
      }
    });
  }
  assert.deepEqual(violations, []);
});
