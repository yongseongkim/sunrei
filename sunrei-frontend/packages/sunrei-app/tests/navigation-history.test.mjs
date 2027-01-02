import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

// Run the production module without a browser bundle or an additional test dependency.
const source = readFileSync(new URL('../src/lib/navigation-history.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { createNavigationHistory, navigationFromUrl, navigationUrl, navigationScrollKey, mapScopeKey } =
  await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'));

const copy = (value) => structuredClone(value);
const tick = () => new Promise((resolve) => setImmediate(resolve));
const initial = () => ({
  sourceIds: [], tagIds: [], placeId: null, preview: null,
  searchOpen: false, searchQuery: '', sourceFromSearch: false,
  overlay: null,
  mobileSnap: 'half', scrollTop: 0,
  map: {
    center: { lat: 37.5665, lng: 126.978 }, zoom: 12,
    bounds: { swLat: 37, swLng: 126, neLat: 38, neLng: 128 },
    pendingBounds: null, empty: false, savedView: null,
  },
});

function browser(href = 'https://sunrei.test/', state = { __NA: true, __PRIVATE_NEXTJS_INTERNALS_TREE: ['app'] }) {
  const events = new EventTarget();
  const entries = [{ href, state: copy(state) }];
  let index = 0;
  const location = { href };
  const result = {
    location, entries, exits: 0, writes: [],
    addEventListener: events.addEventListener.bind(events),
    removeEventListener: events.removeEventListener.bind(events),
    pop(state) {
      const event = new Event('popstate');
      Object.defineProperty(event, 'state', { value: copy(state) });
      events.dispatchEvent(event);
    },
  };
  const go = (delta) => queueMicrotask(() => {
    if (!entries[index + delta]) { result.exits++; return; }
    index += delta;
    location.href = entries[index].href;
    result.pop(entries[index].state);
  });
  result.history = {
    get state() { return copy(entries[index].state); },
    get length() { return entries.length; },
    pushState(data, _, url) {
      const href = new URL(url, location.href).href;
      entries.splice(index + 1, entries.length, { href, state: copy(data) });
      index++;
      location.href = href;
      result.writes.push('push');
    },
    replaceState(data, _, url) {
      location.href = new URL(url, location.href).href;
      entries[index] = { href: location.href, state: copy(data) };
      result.writes.push('replace');
    },
    back() { go(-1); },
    forward() { go(1); },
    go(delta) { go(delta); },
  };
  return result;
}

function harness(url, historyState) {
  const win = browser(url, historyState);
  let current = initial();
  let controller;
  const restored = [];
  controller = createNavigationHistory({
    browser: win,
    read: () => copy(current),
    restore(snapshot, viewport) {
      current = copy(snapshot);
      restored.push({ snapshot: copy(snapshot), viewport });
      controller?.schedule(); // Store subscriptions must not write during popstate restoration.
    },
    onNavigate() { current.scrollTop = 0; },
  });
  return {
    win, controller, restored,
    get current() { return current; },
    update(patch) { current = { ...current, ...copy(patch) }; controller.schedule(); },
    scroll(top) { current.scrollTop = top; controller.recordScroll(top); },
    get saved() { return win.history.state.sunreiNavigation.snapshot; },
  };
}

test('Back and Forward traverse nearby → source → series → place without adding entries', async () => {
  const h = harness();
  h.update({ sourceIds: ['source-1'] }); await tick();
  h.update({ preview: { sunreiId: 'series-1' } }); await tick();
  h.update({ placeId: 'place-1' }); await tick();
  assert.equal(h.win.history.length, 4);
  h.win.history.back(); await tick();
  assert.equal(h.current.placeId, null);
  assert.equal(h.current.preview.sunreiId, 'series-1');
  h.win.history.back(); await tick();
  assert.equal(h.current.preview, null);
  assert.deepEqual(h.current.sourceIds, ['source-1']);
  h.win.history.back(); await tick();
  assert.deepEqual(h.current.sourceIds, []);
  for (let i = 0; i < 3; i++) { h.win.history.forward(); await tick(); }
  assert.equal(h.current.placeId, 'place-1');
  assert.equal(h.win.history.length, 4);
  h.controller.dispose();
});

test('typing, filters, viewport changes and sheet size update the current screen', async () => {
  const h = harness();
  h.update({ searchOpen: true }); await tick();
  for (const searchQuery of ['카', '카덴']) { h.update({ searchQuery }); await tick(); }
  const map = { ...h.current.map, center: { lat: 35.16, lng: 129.16 }, zoom: 14 };
  h.update({ tagIds: ['food'], mobileSnap: 'full', map }); await tick();
  assert.equal(h.win.history.length, 2);
  h.win.history.back(); await tick();
  assert.equal(h.current.searchOpen, false);
  h.win.history.forward(); await tick();
  assert.equal(h.current.searchQuery, '카덴');
  assert.deepEqual(h.current.tagIds, ['food']);
  assert.equal(h.current.mobileSnap, 'full');
  assert.deepEqual(h.current.map.center, map.center);
  assert.equal(h.current.map.zoom, 14);
  assert.equal(h.restored.at(-1).viewport, true);
  h.controller.dispose();
});

test('one result selection coalesces updates across multiple stores into one history entry', async () => {
  const h = harness();
  h.update({ searchOpen: true, searchQuery: '비밀이야' }); await tick();
  h.scroll(420);
  h.update({ sourceIds: ['bimirya'] });
  h.update({ sourceFromSearch: true });
  h.update({ searchOpen: false });
  await tick();
  assert.equal(h.win.history.length, 3);
  assert.equal(h.saved.scrollTop, 0);
  h.win.history.back(); await tick();
  assert.equal(h.current.searchOpen, true);
  assert.equal(h.current.searchQuery, '비밀이야');
  assert.equal(h.current.scrollTop, 420);
  assert.deepEqual(h.current.sourceIds, []);
  h.controller.dispose();
});

test('a direct series/place link retains both selections without a duplicate history entry', () => {
  const h = harness('https://sunrei.test/?sourceIds=s1,s1&sunrei=v1&place=p1&tags=t1');
  assert.deepEqual(h.current.sourceIds, ['s1']);
  assert.equal(h.current.placeId, 'p1');
  assert.deepEqual(h.current.preview, { sunreiId: 'v1' });
  assert.deepEqual(h.current.tagIds, ['t1']);
  assert.equal(h.win.history.length, 1);
  h.controller.dispose();
});

test('in-app Back uses the existing entry, and a new selection discards only the forward branch', async () => {
  const h = harness();
  h.update({ sourceIds: ['s1'] }); await tick();
  h.update({ preview: { sunreiId: 'v1' } }); await tick();
  h.controller.back(() => assert.fail('must use browser history'));
  await tick();
  assert.equal(h.current.preview, null);
  assert.deepEqual(h.current.sourceIds, ['s1']);
  h.update({ preview: { sunreiId: 'v2' } }); await tick();
  assert.equal(h.win.history.length, 3);
  assert.equal(h.current.preview.sunreiId, 'v2');
  assert.equal(h.win.entries[2].state.sunreiNavigation.snapshot.preview.sunreiId, 'v2');
  h.controller.dispose();
});

test('a direct-entry in-app Back replaces the entry instead of creating a return loop', async () => {
  const h = harness('https://sunrei.test/?place=p1');
  h.controller.back(() => h.update({ placeId: null })); await tick();
  assert.equal(h.current.placeId, null);
  assert.equal(h.win.history.length, 1);
  assert.equal(new URL(h.win.location.href).search, '');
  h.win.history.back(); await tick();
  assert.equal(h.win.exits, 1); // The first entry still allows leaving Sunrei.
  h.controller.dispose();
});

test('Next.js router state and unrelated URL parameters/hash survive all transitions', async () => {
  const h = harness('https://sunrei.test/?utm_source=test#map');
  h.update({ sourceIds: ['s1'] }); await tick();
  h.update({ placeId: 'p1' }); await tick();
  h.win.history.back(); await tick();
  for (const entry of h.win.entries) {
    assert.equal(entry.state.__NA, true);
    assert.deepEqual(entry.state.__PRIVATE_NEXTJS_INTERNALS_TREE, ['app']);
    assert.equal(new URL(entry.href).searchParams.get('utm_source'), 'test');
    assert.equal(new URL(entry.href).hash, '#map');
  }
  h.controller.dispose();
});

test('reload restores search text, origin, viewport, list offset and mobile expansion', async () => {
  const h = harness();
  h.update({ searchOpen: true, searchQuery: '한국', sourceFromSearch: true, mobileSnap: 'full' }); await tick();
  h.scroll(500); h.controller.schedule(); await tick();
  const expected = copy(h.current);
  h.controller.dispose();
  const restored = harness(h.win.location.href, h.win.history.state);
  assert.deepEqual(restored.current, expected);
  assert.equal(restored.win.history.state.sunreiNavigation.index, 1);
  assert.equal(restored.restored[0].viewport, true);
  restored.controller.dispose();
});

test('scroll positions are remembered without a history write per scroll event', async () => {
  const h = harness();
  h.update({ sourceIds: ['s1'] }); await tick();
  const count = h.win.writes.length;
  for (let top = 1; top <= 100; top++) h.scroll(top);
  assert.equal(h.win.writes.length, count);
  h.win.history.back(); await tick();
  h.win.history.forward(); await tick();
  assert.equal(h.current.scrollTop, 100);
  h.controller.dispose();
});

test('entries without Sunrei state rehydrate the URL and clear stale panels', async () => {
  const h = harness();
  h.update({ sourceIds: ['s1'], preview: { sunreiId: 'v1' } }); await tick();
  h.win.history.replaceState({ __NA: true }, '', '/?place=p2');
  h.win.pop(h.win.history.state); await tick();
  assert.deepEqual(h.current.sourceIds, []);
  assert.equal(h.current.preview, null);
  assert.equal(h.current.placeId, 'p2');
  h.controller.dispose();
});

test('Back flushes a pending selection before traversing it', async () => {
  const h = harness();
  h.update({ placeId: 'p1' });
  h.controller.back(() => assert.fail('selection should be recorded first'));
  await tick();
  assert.equal(h.current.placeId, null);
  assert.equal(h.win.history.length, 2);
  h.controller.dispose();
});

test('cleanup cancels pending writes and removes the popstate listener', async () => {
  const h = harness();
  h.update({ sourceIds: ['s1'] });
  h.controller.dispose(); await tick();
  assert.equal(h.win.history.length, 1);
  const count = h.restored.length;
  h.win.pop(h.win.history.state); await tick();
  assert.equal(h.restored.length, count);
});

test('URL parsing/formatting preserves search and each panel has a distinct scroll owner', () => {
  const url = new URL('https://sunrei.test/?sourceIds=s1&sunrei=v1&place=p1&search=카덴&extra=keep#map');
  const parsed = navigationFromUrl(url, initial());
  assert.equal(new URL(navigationUrl(parsed, url), url).searchParams.get('search'), '카덴');
  assert.equal(navigationScrollKey(parsed), 'search-results');
  parsed.searchOpen = false;
  assert.equal(navigationScrollKey(parsed), 'place-detail:p1');
  parsed.placeId = null;
  assert.equal(navigationScrollKey(parsed), 'video-places:v1');
  assert.equal(mapScopeKey(parsed), 'preview:v1');
  parsed.preview = null;
  assert.equal(navigationScrollKey(parsed), 'source-series:s1');
  assert.equal(mapScopeKey(parsed), 'source:s1');
  parsed.sourceIds = [];
  assert.equal(navigationScrollKey(parsed), 'nearby-list');
  assert.equal(mapScopeKey(parsed), 'nearby');
});

test('Back dismisses a root filter dialog without exiting and keeps the applied filters', async () => {
  const h = harness();
  h.scroll(320);
  h.update({ overlay: 'filters' }); await tick();
  assert.equal(h.saved.scrollTop, 320);
  h.update({ tagIds: ['food'] }); await tick();
  h.win.history.back(); await tick();
  assert.equal(h.current.overlay, null);
  assert.deepEqual(h.current.tagIds, ['food']);
  assert.equal(h.current.scrollTop, 320);
  assert.equal(h.win.exits, 0);
  h.win.history.back(); await tick();
  assert.equal(h.win.exits, 1);
  h.controller.dispose();
});

test('dialog close, Forward and reload keep the current content and latest filters', async () => {
  const h = harness();
  h.update({ sourceIds: ['s1'] }); await tick();
  h.update({ overlay: 'filters' }); await tick();
  h.update({ tagIds: ['food'] }); await tick();
  h.controller.back(() => assert.fail('dialog has a parent entry')); await tick();
  assert.deepEqual(h.current.sourceIds, ['s1']);
  h.update({ tagIds: ['coffee'] }); await tick();
  h.win.history.forward(); await tick();
  assert.equal(h.current.overlay, 'filters');
  assert.deepEqual(h.current.tagIds, ['coffee']);
  const restored = harness(h.win.location.href, h.win.history.state);
  assert.equal(restored.current.overlay, 'filters');
  assert.deepEqual(restored.current.tagIds, ['coffee']);
  restored.controller.dispose();
  h.controller.dispose();
});

test('login Back preserves a place, and the next Back returns to its list', async () => {
  const h = harness();
  h.update({ placeId: 'p1' }); await tick();
  h.update({ overlay: 'login' }); await tick();
  h.controller.back(() => assert.fail('login has a parent entry')); await tick();
  assert.equal(h.current.overlay, null);
  assert.equal(h.current.placeId, 'p1');
  h.win.history.back(); await tick();
  assert.equal(h.current.placeId, null);
  h.controller.dispose();
});

test('history entries created before dialogs were tracked still restore', () => {
  const old = harness();
  const state = old.win.history.state;
  delete state.sunreiNavigation.snapshot.overlay;
  const restored = harness(old.win.location.href, state);
  assert.equal(restored.current.placeId, null);
  assert.equal(restored.win.history.length, 1);
  restored.controller.dispose();
  old.controller.dispose();
});

test('spot selection pushes once while Roadview camera, expansion and close replace', async () => {
  const h = harness('https://sunrei.test/?sourceIds=s1&sunrei=v1&tags=t1&extra=keep#map');
  h.update({ placeId: 'p1', spotId: 'spot-1', streetViewOpen: true }); await tick();
  assert.equal(h.win.history.length, 2);
  const map = copy(h.current.map);
  h.update({ streetViewCamera: { panoramaId: 'walking', heading: 45, pitch: 10, zoom: 2 }, streetViewExpanded: true }); await tick();
  h.update({ streetViewExpanded: false, streetViewOpen: false }); await tick();
  assert.equal(h.win.history.length, 2);
  assert.equal(new URL(h.win.location.href).searchParams.has('view'), false);
  h.update({ spotId: 'spot-2', streetViewOpen: true, streetViewCamera: null }); await tick();
  h.win.history.back(); await tick();
  assert.equal(h.current.spotId, 'spot-1');
  assert.equal(h.current.streetViewOpen, false);
  assert.equal(h.current.streetViewCamera.panoramaId, 'walking');
  assert.deepEqual(h.current.map, map);
  assert.deepEqual(h.current.tagIds, ['t1']);
  assert.equal(h.current.preview.sunreiId, 'v1');
  assert.equal(new URL(h.win.location.href).searchParams.get('extra'), 'keep');
  assert.equal(new URL(h.win.location.href).hash, '#map');
  h.win.history.forward(); await tick();
  assert.equal(h.current.spotId, 'spot-2');
  assert.equal(h.current.streetViewCamera, null);
  h.controller.dispose();
});

test('invalid spot cleanup replaces the link without a history loop', async () => {
  const h = harness('https://sunrei.test/?place=p1&spot=private&view=streetview&extra=keep');
  assert.equal(h.current.streetViewOpen, true);
  h.controller.replace(() => h.update({ spotId: null, streetViewOpen: false, streetViewCamera: null })); await tick();
  assert.equal(h.win.history.length, 1);
  assert.equal(h.current.placeId, 'p1');
  assert.equal(new URL(h.win.location.href).searchParams.has('spot'), false);
  assert.equal(new URL(h.win.location.href).searchParams.has('view'), false);
  assert.equal(new URL(h.win.location.href).searchParams.get('extra'), 'keep');
  h.controller.dispose();
});

test('Roadview requires both place and spot and a shared link starts at the saved camera', () => {
  for (const query of ['view=streetview', 'spot=s&view=streetview', 'place=p&view=streetview', 'place=&spot=s&view=streetview']) {
    const parsed = navigationFromUrl(new URL(`https://sunrei.test/?${query}`), initial());
    assert.equal(parsed.streetViewOpen, false);
  }
  const parsed = navigationFromUrl(new URL('https://sunrei.test/?place=p&spot=s&view=streetview'), { ...initial(), streetViewCamera: { panoramaId: 'old' }, streetViewExpanded: true });
  assert.equal(parsed.spotId, 's');
  assert.equal(parsed.streetViewCamera, null);
  assert.equal(parsed.streetViewExpanded, false);
});

test('changing a scene within the same Place preserves detail scroll and sheet height', async () => {
  const h = harness('https://sunrei.test/?place=p1');
  h.scroll(480); h.controller.schedule(); await tick();
  h.update({ spotId: 's1', streetViewOpen: true }); await tick();
  assert.equal(h.saved.scrollTop, 480);
  assert.equal(h.saved.mobileSnap, 'half');
  h.update({ spotId: 's2', streetViewOpen: false }); await tick();
  assert.equal(h.saved.scrollTop, 480);
  h.win.history.back(); await tick();
  assert.equal(h.current.spotId, 's1');
  assert.equal(h.current.scrollTop, 480);
  h.controller.dispose();
});

test('Back preserves a pending camera update for Forward without creating a new entry', async () => {
  const h = harness();
  h.update({ placeId: 'p1', spotId: 's1', streetViewOpen: true }); await tick();
  // Camera writes may be delayed while dragging, but read() already sees the latest POV.
  h.current.streetViewCamera = { panoramaId: 'walked', heading: 55, pitch: 3, zoom: 1 };
  h.win.history.back(); await tick();
  assert.equal(h.current.placeId, null);
  h.win.history.forward(); await tick();
  assert.equal(h.current.streetViewCamera.panoramaId, 'walked');
  assert.equal(h.win.history.length, 2);
  h.controller.dispose();
});

test('deep links lift mobileSnap from peek to half for panels while preserving nearby peek and explicit reloads', async () => {
  const peekInitial = () => ({ ...initial(), mobileSnap: 'peek' });

  assert.equal(
    navigationFromUrl(new URL('https://sunrei.test/'), peekInitial()).mobileSnap,
    'peek',
  );
  for (const query of [
    'place=p1',
    'sunrei=v1',
    'sourceIds=s1',
    'place=p1&spot=s1&view=streetview',
  ]) {
    const parsed = navigationFromUrl(new URL(`https://sunrei.test/?${query}`), peekInitial());
    assert.equal(parsed.mobileSnap, 'half', `expected half for ?${query}`);
  }

  // If the user explicitly collapsed a detail panel to peek and reloads, history state keeps peek.
  const win = browser('https://sunrei.test/?place=p1');
  let current = peekInitial();
  const c1 = createNavigationHistory({
    browser: win,
    read: () => copy(current),
    restore(snapshot) { current = copy(snapshot); },
  });
  assert.equal(current.mobileSnap, 'half');
  current = { ...current, mobileSnap: 'peek' };
  c1.schedule();
  await tick();
  c1.dispose();

  let reloaded = peekInitial();
  const c2 = createNavigationHistory({
    browser: win,
    read: () => copy(reloaded),
    restore(snapshot) { reloaded = copy(snapshot); },
  });
  assert.equal(reloaded.mobileSnap, 'peek');
  c2.dispose();
});

test('Place Detail in-app Back leaves the place in one click even after selecting spots or reloading', async () => {
  const h = harness();
  h.update({ placeId: 'p1' }); await tick();
  h.update({ spotId: 's1', streetViewOpen: true }); await tick();
  h.update({ streetViewOpen: false }); await tick();
  h.update({ spotId: 's2', streetViewOpen: true }); await tick();
  assert.equal(h.win.history.length, 4);

  // Place Detail's Back button returns directly to the parent list in one click.
  h.controller.back(() => assert.fail('must return to parent history entry'), { leavePlace: true });
  await tick();
  assert.equal(h.current.placeId, null);
  assert.equal(h.current.spotId, null);
  assert.equal(new URL(h.win.location.href).search, '');

  // Same guarantee holds after a page reload while inside a spot selection.
  h.win.history.go(3); await tick();
  assert.equal(h.current.spotId, 's2');
  const savedHref = h.win.location.href;
  const savedState = h.win.history.state;
  const winEntries = copy(h.win.entries);
  h.controller.dispose();

  const reloadedWin = browser(savedHref, savedState);
  reloadedWin.entries.splice(0, reloadedWin.entries.length, ...winEntries);
  let reloadIndex = 3;
  let current = copy(savedState.sunreiNavigation.snapshot);
  const c = createNavigationHistory({
    browser: {
      ...reloadedWin,
      history: {
        ...reloadedWin.history,
        get state() { return copy(reloadedWin.entries[reloadIndex].state); },
        replaceState(data, _, url) {
          reloadedWin.location.href = new URL(url, reloadedWin.location.href).href;
          reloadedWin.entries[reloadIndex] = { href: reloadedWin.location.href, state: copy(data) };
        },
        go(delta) {
          queueMicrotask(() => {
            reloadIndex += delta;
            const target = reloadedWin.entries[reloadIndex];
            reloadedWin.location.href = target.href;
            reloadedWin.pop(target.state);
          });
        },
      },
    },
    read: () => copy(current),
    restore(snapshot) { current = copy(snapshot); },
  });
  c.back(() => assert.fail('must use persisted placeParentIndex after reload'), { leavePlace: true });
  await tick();
  assert.equal(current.placeId, null);
  c.dispose();
});

test('Direct-entry Place Detail in-app Back closes the place in one click after spot selection without a back loop', async () => {
  const h = harness('https://sunrei.test/?place=p1');
  h.update({ spotId: 's1', streetViewOpen: true }); await tick();
  assert.equal(h.win.history.length, 2);

  h.controller.back(() => h.update({ placeId: null, spotId: null, streetViewOpen: false }), { leavePlace: true });
  await tick();
  await tick();
  assert.equal(h.current.placeId, null);
  assert.equal(h.current.spotId, null);
  assert.equal(new URL(h.win.location.href).search, '');

  // Pressing browser Back from the replaced root entry leaves Sunrei cleanly instead of re-opening p1.
  h.win.history.back(); await tick();
  assert.equal(h.win.exits, 1);
  h.controller.dispose();
});
