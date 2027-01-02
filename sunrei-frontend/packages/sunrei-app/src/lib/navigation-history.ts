import type { Bounds, LatLng, Snap, UiOverlay, VideoPreview } from '@/domain/map';

export interface NavigationSnapshot {
  sourceIds: string[];
  tagIds: string[];
  placeId: string | null;
  spotId?: string | null;
  streetViewOpen?: boolean;
  streetViewExpanded?: boolean;
  streetViewCamera?: { panoramaId: string; heading: number; pitch: number; zoom: number } | null;
  preview: VideoPreview | null;
  searchOpen: boolean;
  searchQuery: string;
  overlay: UiOverlay;
  sourceFromSearch: boolean;
  mobileSnap: Snap;
  scrollTop: number;
  map: {
    center: LatLng | null;
    zoom: number;
    bounds: Bounds | null;
    pendingBounds: Bounds | null;
    empty: boolean;
    savedView: { center: LatLng; zoom: number } | null;
  };
}

const HISTORY_KEY = 'sunreiNavigation';
interface NavigationEntry {
  version: 1;
  session: string;
  index: number;
  placeParentIndex?: number | null;
  snapshot: NavigationSnapshot;
}

function historyEntry(state: unknown): NavigationEntry | null {
  if (!state || typeof state !== 'object' || !(HISTORY_KEY in state)) return null;
  const entry = (state as Record<string, unknown>)[HISTORY_KEY] as NavigationEntry | undefined;
  if (
    entry?.version !== 1 || typeof entry.session !== 'string' ||
    !Number.isInteger(entry.index) || entry.index < 0 ||
    !Array.isArray(entry.snapshot?.sourceIds) || !Array.isArray(entry.snapshot?.tagIds) ||
    !entry.snapshot.map || typeof entry.snapshot.searchQuery !== 'string'
  ) return null;
  return entry;
}

const ids = (value: string | null) => [...new Set((value ?? '').split(',').map((id) => id.trim()).filter(Boolean))];

export function navigationFromUrl(url: URL, current: NavigationSnapshot): NavigationSnapshot {
  const sourceIds = ids(url.searchParams.get('sourceIds'));
  const sunreiId = url.searchParams.get('sunrei')?.trim() || null;
  const placeId = url.searchParams.get('place') || null;
  const opensPanel = Boolean(placeId || sunreiId || sourceIds.length > 0);
  return {
    ...current,
    sourceIds,
    tagIds: ids(url.searchParams.get('tags')),
    placeId,
    spotId: url.searchParams.has('place') ? url.searchParams.get('spot') || null : null,
    streetViewOpen: !!placeId && !!url.searchParams.get('spot') && url.searchParams.get('view') === 'streetview',
    streetViewExpanded: false,
    streetViewCamera: null,
    preview: sunreiId ? { sunreiId } : null,
    searchOpen: url.searchParams.has('search'),
    searchQuery: url.searchParams.get('search') ?? '',
    overlay: null,
    sourceFromSearch: false,
    mobileSnap: opensPanel && current.mobileSnap === 'peek' ? 'half' : current.mobileSnap,
    scrollTop: 0,
  };
}

export function navigationUrl(snapshot: NavigationSnapshot, current: URL): string {
  const url = new URL(current);
  const params = url.searchParams;
  const values = {
    sourceIds: snapshot.sourceIds.join(','),
    tags: snapshot.tagIds.join(','),
    place: snapshot.placeId,
    spot: snapshot.placeId ? snapshot.spotId : null,
    view: snapshot.placeId && snapshot.spotId && snapshot.streetViewOpen ? 'streetview' : null,
    sunrei: snapshot.preview?.sunreiId,
  };
  for (const [key, value] of Object.entries(values)) {
    if (value) params.set(key, value);
    else params.delete(key);
  }
  if (snapshot.searchOpen) params.set('search', snapshot.searchQuery);
  else params.delete('search');
  return url.pathname + url.search + url.hash;
}

function contentKey(snapshot: NavigationSnapshot): string {
  // Typing, filtering, moving the map and resizing the sheet update the current entry.
  return JSON.stringify([snapshot.sourceIds, snapshot.preview?.sunreiId, snapshot.placeId, snapshot.spotId ?? null, snapshot.searchOpen]);
}

export function navigationViewKey(snapshot: NavigationSnapshot): string {
  return JSON.stringify([contentKey(snapshot), snapshot.overlay ?? null]);
}

export function mapScopeKey(snapshot: Pick<NavigationSnapshot, 'sourceIds' | 'preview'>): string {
  if (snapshot.preview) return 'preview:' + snapshot.preview.sunreiId;
  return snapshot.sourceIds.length ? 'source:' + snapshot.sourceIds.join(',') : 'nearby';
}

export function navigationScrollKey(snapshot: Pick<NavigationSnapshot, 'searchOpen' | 'placeId' | 'preview' | 'sourceIds'>): string {
  if (snapshot.searchOpen) return 'search-results';
  if (snapshot.placeId) return 'place-detail:' + encodeURIComponent(snapshot.placeId);
  if (snapshot.preview) return 'video-places:' + encodeURIComponent(snapshot.preview.sunreiId);
  return snapshot.sourceIds.length ? 'source-series:' + encodeURIComponent(snapshot.sourceIds[0]) : 'nearby-list';
}

interface HistoryOptions {
  browser: Pick<Window, 'history' | 'location' | 'addEventListener' | 'removeEventListener'>;
  read: () => NavigationSnapshot;
  restore: (snapshot: NavigationSnapshot, restoreViewport: boolean) => void;
  onNavigate?: () => void;
}

/** Own only our state key: Next.js keeps its router tree in the same history entry. */
export function createNavigationHistory({ browser, read, restore, onNavigate }: HistoryOptions) {
  const existing = historyEntry(browser.history.state);
  let entry: NavigationEntry = existing ?? {
    version: 1,
    session: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
    index: 0,
    placeParentIndex: null,
    snapshot: navigationFromUrl(new URL(browser.location.href), read()),
  };
  let restoring = false;
  let scheduled = false;
  let disposed = false;
  let replaceNext = false;
  let traversing = false;
  let scrollDirty = false;
  let pendingFallback: (() => void) | null = null;
  const remembered = new Map<string, NavigationSnapshot>();
  const entryKey = (value: NavigationEntry) => `${value.session}:${value.index}`;

  const write = (method: 'pushState' | 'replaceState') => {
    remembered.set(entryKey(entry), entry.snapshot);
    browser.history[method](
      { ...browser.history.state, [HISTORY_KEY]: entry },
      '',
      navigationUrl(entry.snapshot, new URL(browser.location.href)),
    );
  };
  const apply = (snapshot: NavigationSnapshot, viewport: boolean) => {
    restoring = true;
    try { restore(snapshot, viewport); }
    finally { restoring = false; }
  };

  apply(entry.snapshot, !!existing?.snapshot.map.center);
  write('replaceState');

  const flush = () => {
    scheduled = false;
    if (disposed || restoring || traversing) return;
    const snapshot = read();
    const changedView = navigationViewKey(snapshot) !== navigationViewKey(entry.snapshot);
    const changedContent = contentKey(snapshot) !== contentKey(entry.snapshot);
    const method = changedView && !replaceNext ? 'pushState' : 'replaceState';
    replaceNext = false;
    if (JSON.stringify(snapshot) === JSON.stringify(entry.snapshot) && !scrollDirty) return;
    if (changedView) {
      if (scrollDirty) write('replaceState');
      if (changedContent && navigationScrollKey(snapshot) !== navigationScrollKey(entry.snapshot)) {
        snapshot.scrollTop = 0;
        onNavigate?.();
      }
    }
    scrollDirty = false;
    const nextPlaceParentIndex = !snapshot.placeId
      ? null
      : snapshot.placeId === entry.snapshot.placeId
        ? (entry.placeParentIndex ?? null)
        : method === 'pushState'
          ? entry.index
          : (entry.placeParentIndex ?? null);
    entry = {
      ...entry,
      index: entry.index + (method === 'pushState' ? 1 : 0),
      placeParentIndex: nextPlaceParentIndex,
      snapshot,
    };
    write(method);
  };

  const schedule = () => {
    if (disposed || restoring || scheduled) return;
    scheduled = true;
    queueMicrotask(flush);
  };

  const pop = (event: PopStateEvent) => {
    traversing = false;
    const latest = read();
    // Camera persistence may be debounced; Back must still remember the last visible POV.
    if (contentKey(latest) === contentKey(entry.snapshot)) {
      entry = { ...entry, snapshot: latest };
      remembered.set(entryKey(entry), latest);
    }
    const previous = entry.snapshot;
    const target = historyEntry(event.state);
    entry = target ? { ...target, snapshot: remembered.get(entryKey(target)) ?? target.snapshot } : {
      version: 1,
      session: entry.session,
      index: 0,
      snapshot: navigationFromUrl(new URL(browser.location.href), read()),
    };
    // Closing/reopening a temporary dialog must keep the filters and viewport just edited.
    if (target && (previous.overlay || entry.snapshot.overlay) && contentKey(previous) === contentKey(entry.snapshot)) {
      entry = { ...entry, snapshot: { ...previous, overlay: entry.snapshot.overlay ?? null } };
    }
    replaceNext = false;
    scrollDirty = false;
    apply(entry.snapshot, !!target?.snapshot.map.center);
    if (pendingFallback) {
      const runFallback = pendingFallback;
      pendingFallback = null;
      restoring = true;
      try { runFallback(); }
      finally { restoring = false; }
      const next = read();
      entry = {
        ...entry,
        placeParentIndex: next.placeId ? (entry.placeParentIndex ?? null) : null,
        snapshot: next,
      };
    }
    write('replaceState');
  };
  browser.addEventListener('popstate', pop);

  return {
    schedule,
    replace(update: () => void) { replaceNext = true; update(); schedule(); },
    recordScroll(scrollTop: number) {
      if (disposed || restoring || traversing || scrollTop === entry.snapshot.scrollTop) return;
      entry = { ...entry, snapshot: { ...entry.snapshot, scrollTop } };
      remembered.set(entryKey(entry), entry.snapshot);
      scrollDirty = true;
    },
    back(fallback: () => void, options?: NavigationBackOptions) {
      if (traversing) return;
      flush();
      if (options?.leavePlace && entry.snapshot.placeId != null) {
        if (entry.placeParentIndex != null && entry.placeParentIndex < entry.index) {
          traversing = true;
          browser.history.go(entry.placeParentIndex - entry.index);
          return;
        }
        if (entry.index > 0) {
          // 직접 진입한 장소 상세 안에서 spot을 선택했다면 루트 엔트리로 되돌아가 장소를 닫아 뒤로가기 루프를 막는다.
          pendingFallback = fallback;
          traversing = true;
          browser.history.go(-entry.index);
          return;
        }
        replaceNext = true;
        fallback();
        schedule();
        return;
      }
      if (entry.index > 0) {
        traversing = true;
        browser.history.back();
      } else {
        // A directly opened detail has no in-app parent entry. Do not create a back loop.
        replaceNext = true;
        fallback();
        schedule();
      }
    },
    dispose() {
      disposed = true;
      pendingFallback = null;
      browser.removeEventListener('popstate', pop);
    },
  };
}

export interface NavigationBackOptions {
  leavePlace?: boolean;
}

let activeBack: ((fallback: () => void, options?: NavigationBackOptions) => void) | undefined;

export function registerNavigationBack(back: (fallback: () => void, options?: NavigationBackOptions) => void) {
  activeBack = back;
  return () => { if (activeBack === back) activeBack = undefined; };
}

export function navigateBack(fallback: () => void, options?: NavigationBackOptions) {
  if (activeBack) activeBack(fallback, options);
  else fallback();
}

let activeReplace: ((update: () => void) => void) | undefined;
export function registerNavigationReplace(replace: (update: () => void) => void) {
  activeReplace = replace;
  return () => { if (activeReplace === replace) activeReplace = undefined; };
}
export function replaceNavigationSelection(update: () => void) {
  if (activeReplace) activeReplace(update);
  else update();
}
