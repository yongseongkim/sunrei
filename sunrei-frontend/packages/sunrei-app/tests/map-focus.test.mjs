import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';

const nodeRequire = createRequire(import.meta.url);
const cache = new Map();

function loadTs(relPath) {
  const url = new URL(relPath, import.meta.url);
  if (cache.has(url.href)) return cache.get(url.href);
  const source = readFileSync(url, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  });
  const cjsModule = { exports: {} };
  cache.set(url.href, cjsModule.exports);
  const customRequire = (id) => {
    if (id.startsWith('@/')) return loadTs(`../src/${id.slice(2)}.ts`);
    return nodeRequire(id);
  };
  new Function('require', 'module', 'exports', outputText)(
    customRequire,
    cjsModule,
    cjsModule.exports,
  );
  cache.set(url.href, cjsModule.exports);
  return cjsModule.exports;
}

const { resolveMapFocusPadding } = loadTs('../src/domain/layout.ts');
const { useMapStore, SEOUL } = loadTs('../src/stores/map-store.ts');

const SEOUL_BOUNDS = { swLat: 37.45, swLng: 126.85, neLat: 37.68, neLng: 127.12 };
const FOCUSED_BOUNDS = { swLat: 37.53, swLng: 127.03, neLat: 37.56, neLng: 127.08 };
const DRAGGED_BOUNDS = { swLat: 37.51, swLng: 127.01, neLat: 37.54, neLng: 127.06 };
const SEONGSU = { lat: 37.5446, lng: 127.056 };

function createMockMap(initialCenter = SEOUL, initialZoom = 12) {
  let center = { ...initialCenter };
  let zoom = initialZoom;
  const calls = [];
  return {
    calls,
    getCenter: () => ({ toJSON: () => ({ ...center }) }),
    getZoom: () => zoom,
    panTo: (next) => {
      center = { ...next };
      calls.push(['panTo', { ...next }]);
    },
    setZoom: (next) => {
      zoom = next;
      calls.push(['setZoom', next]);
    },
  };
}

function resetStore(overrides = {}) {
  useMapStore.setState({
    mode: 'nearby',
    selectedSourceIds: [],
    committedBounds: SEOUL_BOUNDS,
    committedEmpty: false,
    pendingArea: null,
    commitNextIdle: false,
    suppressNextIdle: false,
    mapCenter: SEOUL,
    initialSeed: SEOUL,
    zoom: 12,
    map: null,
    savedView: null,
    restoredScopeKey: null,
    ...overrides,
  });
}

test('focusPoint zooms and pans into Focus Area without mutating mapCenter or pendingArea on the resulting idle', () => {
  const map = createMockMap(SEOUL, 12);
  resetStore({ map });

  const foldPad = resolveMapFocusPadding({ layoutMode: 'fold' });
  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15, padding: foldPad });

  assert.equal(map.getZoom(), 15);
  assert.ok(map.getCenter().toJSON().lng < SEONGSU.lng);

  // Programmatic idle from focusPoint must not trigger refetch or "이 주변 검색".
  useMapStore.getState().onIdle(FOCUSED_BOUNDS, map.getCenter().toJSON(), 15);
  let state = useMapStore.getState();
  assert.deepEqual(state.mapCenter, SEOUL);
  assert.equal(state.zoom, 12);
  assert.deepEqual(state.committedBounds, SEOUL_BOUNDS);
  assert.equal(state.pendingArea, null);

  // A subsequent user drag idle must behave normally and mark pendingArea.
  const draggedCenter = { lat: 37.525, lng: 127.035 };
  useMapStore.getState().onIdle(DRAGGED_BOUNDS, draggedCenter, 15);
  state = useMapStore.getState();
  assert.deepEqual(state.mapCenter, draggedCenter);
  assert.equal(state.zoom, 15);
  assert.deepEqual(state.pendingArea, DRAGGED_BOUNDS);
});

test('focusPoint never zooms out when the user is already zoomed closer than minZoom', () => {
  const map = createMockMap(SEOUL, 17);
  resetStore({ map, zoom: 17 });

  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15 });

  assert.equal(map.getZoom(), 17);
  assert.equal(
    map.calls.some(([name]) => name === 'setZoom'),
    false,
  );
  assert.deepEqual(map.getCenter().toJSON(), SEONGSU);
});

test('focusPoint is a no-op when already at target center and zoom so suppression is not left armed', () => {
  const map = createMockMap(SEONGSU, 15);
  resetStore({ map, zoom: 15 });

  useMapStore.getState().focusPoint(SEONGSU, {
    minZoom: 15,
    padding: resolveMapFocusPadding({ layoutMode: 'desktop' }),
  });
  assert.equal(map.calls.length, 0);

  // Because no programmatic move occurred, the next user idle must not be swallowed.
  const draggedCenter = { lat: 37.525, lng: 127.035 };
  useMapStore.getState().onIdle(DRAGGED_BOUNDS, draggedCenter, 15);
  assert.deepEqual(useMapStore.getState().pendingArea, DRAGGED_BOUNDS);
});

test('clearSuppressedIdle lets a user gesture interrupt an in-flight focus move', () => {
  const map = createMockMap(SEOUL, 12);
  resetStore({ map });

  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15 });
  useMapStore.getState().clearSuppressedIdle();

  const draggedCenter = { lat: 37.525, lng: 127.035 };
  useMapStore.getState().onIdle(DRAGGED_BOUNDS, draggedCenter, 14);
  const state = useMapStore.getState();
  assert.deepEqual(state.mapCenter, draggedCenter);
  assert.equal(state.zoom, 14);
  assert.deepEqual(state.pendingArea, DRAGGED_BOUNDS);
});

test('focusPoint preserves commitNextIdle for explicit area jumps such as UnifiedSearch', () => {
  const map = createMockMap(SEOUL, 12);
  resetStore({ map, commitNextIdle: true });

  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15 });
  useMapStore.getState().onIdle(FOCUSED_BOUNDS, SEONGSU, 15);

  const state = useMapStore.getState();
  assert.deepEqual(state.committedBounds, FOCUSED_BOUNDS);
  assert.deepEqual(state.mapCenter, SEONGSU);
  assert.equal(state.zoom, 15);
  assert.equal(state.pendingArea, null);
  assert.equal(state.commitNextIdle, false);
});

test('focusPoint does not block the first nearby idle before initial committedBounds exist', () => {
  const map = createMockMap(SEOUL, 12);
  resetStore({ map, committedBounds: null, mapCenter: null });

  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15 });
  useMapStore.getState().onIdle(FOCUSED_BOUNDS, SEONGSU, 15);

  const state = useMapStore.getState();
  assert.deepEqual(state.committedBounds, FOCUSED_BOUNDS);
  assert.deepEqual(state.mapCenter, SEONGSU);
});

test('focusPoint suppresses idle in source mode even without nearby committedBounds', () => {
  const map = createMockMap(SEOUL, 12);
  resetStore({
    map,
    mode: 'source',
    selectedSourceIds: ['src-1'],
    committedBounds: null,
    mapCenter: SEOUL,
  });

  useMapStore.getState().focusPoint(SEONGSU, { minZoom: 15 });
  useMapStore.getState().onIdle(FOCUSED_BOUNDS, SEONGSU, 15);

  const state = useMapStore.getState();
  assert.deepEqual(state.mapCenter, SEOUL);
  assert.equal(state.zoom, 12);
});
