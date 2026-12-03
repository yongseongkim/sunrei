import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const srcRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src');
const moduleCache = new Map();

function resolveLocalTs(specifier, fromDir) {
  const base = specifier.startsWith('@/')
    ? path.join(srcRoot, specifier.slice(2))
    : path.resolve(fromDir, specifier);
  for (const candidate of [base, `${base}.ts`, `${base}.tsx`, path.join(base, 'index.ts')]) {
    if (existsSync(candidate) && !candidate.endsWith('/')) {
      try {
        readFileSync(candidate, 'utf8');
        return candidate;
      } catch {
        // Directory; continue checking candidates.
      }
    }
  }
  throw new Error(`Could not resolve local TS module "${specifier}" from "${fromDir}"`);
}

function loadTsCjs(filePath) {
  if (moduleCache.has(filePath)) return moduleCache.get(filePath).exports;
  const source = readFileSync(filePath, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  });
  const cjsModule = { exports: {} };
  moduleCache.set(filePath, cjsModule);
  const dir = path.dirname(filePath);
  const localRequire = (specifier) => {
    if (specifier.startsWith('@/') || specifier.startsWith('./') || specifier.startsWith('../')) {
      return loadTsCjs(resolveLocalTs(specifier, dir));
    }
    return require(specifier);
  };
  new Function('require', 'module', 'exports', outputText)(localRequire, cjsModule, cjsModule.exports);
  return cjsModule.exports;
}

const { PlaceCategory, SourceType } = loadTsCjs(path.join(srcRoot, 'api/admin/index.ts'));
const { SOURCE_TYPE_META, SOURCE_TYPES, isLinkOutSource, sourceTypeLabel, sourceTypeBehavior } = loadTsCjs(
  path.join(srcRoot, 'lib/source-types.ts'),
);
const {
  MAX_SUNREI_IMAGES,
  MAX_SPOT_IMAGES,
  placeInputSchema,
  spotSchema,
  sunreiSchema,
  sourceSchema,
} = loadTsCjs(path.join(srcRoot, 'lib/schemas.ts'));

const validImage = { images: [{ url: 'https://cdn.example.com/a.jpg', width: 800, height: 600 }] };
const validPlace = {
  name: 'Tokyo Station',
  address: '1 Chome Marunouchi',
  latitude: 35.6812,
  longitude: 139.7671,
  category: PlaceCategory.Transport,
  googleMapsId: 'ChIJC3Cf2PuLGGAROO00ukl8JwA',
};

test('SOURCE_TYPE_META covers every OpenAPI SourceType enum member', () => {
  const enumValues = Object.values(SourceType);
  assert.deepEqual([...SOURCE_TYPES].sort(), [...enumValues].sort());
  for (const type of enumValues) {
    assert.ok(SOURCE_TYPE_META[type], `missing metadata for ${type}`);
    assert.ok(sourceTypeLabel(type).length > 0);
    assert.ok(sourceTypeBehavior(type).length > 0);
  }
  assert.equal(isLinkOutSource(SourceType.Youtube), true);
  assert.equal(isLinkOutSource(SourceType.Instagram), true);
  assert.equal(isLinkOutSource(SourceType.Tv), false);
  assert.equal(isLinkOutSource(SourceType.Anime), false);
  assert.equal(isLinkOutSource(SourceType.Other), false);
});

test('placeInputSchema validates coordinate bounds, finiteness, and equator/prime meridian 0', () => {
  assert.equal(placeInputSchema.safeParse({ name: 'Null Island', latitude: 0, longitude: 0 }).success, true);
  assert.equal(placeInputSchema.safeParse({ name: 'Too North', latitude: 90.1, longitude: 0 }).success, false);
  assert.equal(placeInputSchema.safeParse({ name: 'Too West', latitude: 0, longitude: -180.1 }).success, false);
  assert.equal(placeInputSchema.safeParse({ name: 'NaN', latitude: Number.NaN, longitude: 0 }).success, false);
  assert.equal(placeInputSchema.safeParse({ name: 'Inf', latitude: 0, longitude: Number.POSITIVE_INFINITY }).success, false);
  assert.equal(placeInputSchema.safeParse({ ...validPlace, category: 'INVALID' }).success, false);
});

test('spotSchema requires a picked place, valid optional URL, and enforces MAX_SPOT_IMAGES', () => {
  assert.equal(MAX_SPOT_IMAGES, 5);
  const baseSpot = {
    title: 'Scene 1',
    context: 'Opening shot',
    sourceLink: '',
    place: validPlace,
    tagIds: [],
    images: [],
  };
  assert.equal(spotSchema.safeParse(baseSpot).success, true);
  assert.equal(spotSchema.safeParse({ ...baseSpot, place: null }).success, false);
  assert.equal(spotSchema.safeParse({ ...baseSpot, sourceLink: 'not-a-url' }).success, false);
  assert.equal(spotSchema.safeParse({ ...baseSpot, sourceLink: 'https://youtu.be/abc?t=12' }).success, true);
  assert.equal(spotSchema.safeParse({ ...baseSpot, images: Array(MAX_SPOT_IMAGES).fill(validImage) }).success, true);
  assert.equal(spotSchema.safeParse({ ...baseSpot, images: Array(MAX_SPOT_IMAGES + 1).fill(validImage) }).success, false);
});

test('sunreiSchema enforces required sourceId/title and MAX_SUNREI_IMAGES', () => {
  assert.equal(MAX_SUNREI_IMAGES, 10);
  const baseSunrei = {
    sourceId: 'src_123',
    published: false,
    title: 'Episode 1',
    link: '',
    images: [],
    spots: [],
  };
  assert.equal(sunreiSchema.safeParse(baseSunrei).success, true);
  assert.equal(sunreiSchema.safeParse({ ...baseSunrei, sourceId: '' }).success, false);
  assert.equal(sunreiSchema.safeParse({ ...baseSunrei, title: '' }).success, false);
  assert.equal(sunreiSchema.safeParse({ ...baseSunrei, images: Array(MAX_SUNREI_IMAGES).fill(validImage) }).success, true);
  assert.equal(sunreiSchema.safeParse({ ...baseSunrei, images: Array(MAX_SUNREI_IMAGES + 1).fill(validImage) }).success, false);
});

test('sourceSchema requires http(s) externalUrl for link-out sources and allows empty for managed works', () => {
  const base = { name: 'My Source', externalUrl: '', posterImage: null };
  assert.equal(sourceSchema.safeParse({ ...base, type: SourceType.Youtube }).success, false);
  assert.equal(sourceSchema.safeParse({ ...base, type: SourceType.Instagram }).success, false);
  assert.equal(
    sourceSchema.safeParse({ ...base, type: SourceType.Youtube, externalUrl: 'https://youtube.com/@chan' }).success,
    true,
  );
  assert.equal(
    sourceSchema.safeParse({ ...base, type: SourceType.Youtube, externalUrl: 'javascript:alert(1)' }).success,
    false,
  );
  assert.equal(sourceSchema.safeParse({ ...base, type: SourceType.Anime }).success, true);
  assert.equal(sourceSchema.safeParse({ ...base, type: SourceType.Tv }).success, true);
  assert.equal(
    sourceSchema.safeParse({ ...base, type: SourceType.Other, externalUrl: 'ftp://bad.example.com' }).success,
    false,
  );
});
