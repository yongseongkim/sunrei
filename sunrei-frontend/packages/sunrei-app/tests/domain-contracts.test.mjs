import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';

const require = createRequire(import.meta.url);

function loadTs(relPath) {
  const source = readFileSync(new URL(relPath, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  });
  const cjsModule = { exports: {} };
  new Function('require', 'module', 'exports', outputText)(require, cjsModule, cjsModule.exports);
  return cjsModule.exports;
}

const { resolveActivePanel, dimmedPlaceIds, formatDistance, groupSpotsByPlace } =
  loadTs('../src/domain/map.ts');
const { fittedImageUrl } = loadTs('../src/components/wf/source-meta.ts');
const { linkKind } = loadTs('../src/lib/utils.ts');

test('resolveActivePanel enforces precedence: place detail > video preview > source channel > nearby', () => {
  assert.deepEqual(
    resolveActivePanel({ activePlaceId: 'p1', videoPreview: { sunreiId: 's1' }, mode: 'source', selectedSourceIds: ['src1'] }),
    { kind: 'place-detail', placeId: 'p1' },
  );
  assert.deepEqual(
    resolveActivePanel({ activePlaceId: null, videoPreview: { sunreiId: 's1' }, mode: 'source', selectedSourceIds: ['src1'] }),
    { kind: 'video-preview', sunreiId: 's1' },
  );
  assert.deepEqual(
    resolveActivePanel({ activePlaceId: null, videoPreview: null, mode: 'source', selectedSourceIds: ['src1'] }),
    { kind: 'source-channel', sourceId: 'src1' },
  );
  assert.deepEqual(
    resolveActivePanel({ activePlaceId: null, videoPreview: null, mode: 'nearby', selectedSourceIds: ['src1'] }),
    { kind: 'nearby-list' },
  );
});

test('dimmedPlaceIds uses AND semantics across active tags', () => {
  const cards = [
    { place: { id: 'p1' }, tags: [{ id: 't1' }, { id: 't2' }] },
    { place: { id: 'p2' }, tags: [{ id: 't1' }] },
    { place: { id: 'p3' }, tags: [] },
  ];
  assert.deepEqual([...dimmedPlaceIds(cards, [])], []);
  assert.deepEqual([...dimmedPlaceIds(cards, ['t1'])], ['p3']);
  assert.deepEqual([...dimmedPlaceIds(cards, ['t1', 't2'])], ['p2', 'p3']);
});

test('formatDistance formats meters and kilometers cleanly', () => {
  assert.equal(formatDistance(null), '');
  assert.equal(formatDistance(undefined), '');
  assert.equal(formatDistance(NaN), '');
  assert.equal(formatDistance(0), '0 m');
  assert.equal(formatDistance(423.6), '424 m');
  assert.equal(formatDistance(1000), '1.0 km');
  assert.equal(formatDistance(2450), '2.5 km');
});

test('groupSpotsByPlace aggregates repeated visits to the same place into one card with takes', () => {
  const sunrei = {
    id: 'sr1',
    title: 'Tokyo Tour',
    link: 'https://youtu.be/abc',
    source: { id: 'src1', type: 'YOUTUBE', name: 'Chan' },
    spots: [
      {
        id: 'sp1',
        title: 'Part 1',
        context: 'Lunch',
        sourceLink: 'https://youtu.be/abc?t=10',
        images: [],
        tags: [{ id: 't1', labelEn: 'Ramen', labelKo: '라멘' }],
        place: { id: 'p1', name: 'Shop A', latitude: 35.6, longitude: 139.7, isClosed: false },
        distanceMeters: 250,
        streetView: { panoramaId: 'pano1', heading: 0, pitch: 0, zoom: 1, reviewedAt: '2026-01-01T00:00:00Z' },
      },
      {
        id: 'sp2',
        title: 'Part 2',
        context: 'Dinner',
        sourceLink: 'https://youtu.be/abc?t=90',
        images: [],
        tags: [{ id: 't1', labelEn: 'Ramen', labelKo: '라멘' }, { id: 't2', labelEn: 'Night', labelKo: '야식' }],
        place: { id: 'p1', name: 'Shop A', latitude: 35.6, longitude: 139.7, isClosed: false },
        distanceMeters: 250,
        streetView: null,
      },
      {
        id: 'sp3',
        title: 'Cafe stop',
        context: null,
        sourceLink: null,
        images: [],
        tags: [],
        place: { id: 'p2', name: 'Cafe B', latitude: 35.7, longitude: 139.8, isClosed: false },
        distanceMeters: null,
        streetView: null,
      },
    ],
  };
  const grouped = groupSpotsByPlace(sunrei);
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].card.place.id, 'p1');
  assert.equal(grouped[0].card.spotCount, 2);
  assert.equal(grouped[0].card.tags.length, 2);
  assert.deepEqual(
    grouped[0].takes.map((t) => [t.spotId, t.hasStreetView]),
    [['sp1', true], ['sp2', false]],
  );
  assert.equal(grouped[1].card.place.id, 'p2');
  assert.equal(grouped[1].card.spotCount, 1);
});

test('linkKind classifies YouTube, Instagram, and fallback URLs by host', () => {
  assert.equal(linkKind('https://www.youtube.com/watch?v=abc'), 'youtube');
  assert.equal(linkKind('https://youtu.be/abc'), 'youtube');
  assert.equal(linkKind('https://www.instagram.com/reel/xyz/'), 'instagram');
  assert.equal(linkKind('https://evil-youtube.com/fake'), 'web');
  assert.equal(linkKind('not a url'), 'web');
});

test('fittedImageUrl chooses the smallest image covering 2x display width', () => {
  const multi = {
    images: [
      { url: 'https://cdn/1200.jpg', width: 1200, height: 900 },
      { url: 'https://cdn/400.jpg', width: 400, height: 300 },
      { url: 'https://cdn/120.jpg', width: 120, height: 90 },
    ],
  };
  assert.equal(fittedImageUrl(multi, 44), 'https://cdn/120.jpg');
  assert.equal(fittedImageUrl(multi, 100), 'https://cdn/400.jpg');
  assert.equal(fittedImageUrl(multi, 500), 'https://cdn/1200.jpg');
  assert.equal(fittedImageUrl(null, 100), undefined);
});
