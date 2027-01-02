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

const {
  FOLD_BREAKPOINT,
  DESKTOP_BREAKPOINT,
  FOLD_SHEET_WIDTH_PX,
  FOLD_SHEET_LEFT_PX,
  FOLD_TOP_CLEARANCE_PX,
  DRAG_ACTIVATION_PX,
  VELOCITY_STALE_MS,
  resolveLayoutMode,
  resolveOverlayPlacement,
  resolveMapFocusPadding,
  offsetCenterForFocus,
  sheetSnapHeights,
  resolveSheetSnapAfterDrag,
  nextSheetSnap,
  resolveTopBarCollapsedAfterDrag,
  resolveSheetModalDismissAfterDrag,
  beginVerticalDrag,
  updateVerticalDrag,
  finishVerticalDrag,
  isSheetHeaderDragTarget,
} = loadTs('../src/domain/layout.ts');

test('resolveLayoutMode maps cover/mobile, fold unfolded, and desktop widths to 3 tiers', () => {
  assert.equal(FOLD_BREAKPOINT, 720);
  assert.equal(DESKTOP_BREAKPOINT, 1024);
  assert.equal(FOLD_SHEET_WIDTH_PX, 320);
  assert.equal(FOLD_SHEET_LEFT_PX, 12);
  assert.equal(FOLD_TOP_CLEARANCE_PX, 68);
  assert.equal(resolveLayoutMode(390), 'mobile');
  assert.equal(resolveLayoutMode(412), 'mobile');
  assert.equal(resolveLayoutMode(719), 'mobile');
  assert.equal(resolveLayoutMode(720), 'fold');
  assert.equal(resolveLayoutMode(768), 'fold');
  assert.equal(resolveLayoutMode(816), 'fold');
  assert.equal(resolveLayoutMode(1023), 'fold');
  assert.equal(resolveLayoutMode(1024), 'desktop');
  assert.equal(resolveLayoutMode(1440), 'desktop');
});

test('resolveOverlayPlacement docks modals as left bottom sheets on fold to avoid center hinge', () => {
  assert.equal(resolveOverlayPlacement('mobile'), 'bottom-full');
  assert.equal(resolveOverlayPlacement('fold'), 'bottom-left');
  assert.equal(resolveOverlayPlacement('desktop'), 'center');
});

test('resolveMapFocusPadding reserves right-hand Focus Area on fold and bottom sheet clearance on mobile', () => {
  assert.deepEqual(resolveMapFocusPadding({ layoutMode: 'desktop' }), {
    top: 64,
    right: 64,
    bottom: 64,
    left: 64,
  });
  const foldPad = resolveMapFocusPadding({ layoutMode: 'fold' });
  assert.equal(foldPad.left, 356);
  assert.ok(foldPad.left > FOLD_SHEET_LEFT_PX + FOLD_SHEET_WIDTH_PX);
  assert.equal(foldPad.right, 56);

  const mobilePeekPad = resolveMapFocusPadding({ layoutMode: 'mobile', sheetHeightPx: 64 });
  const mobileHalfPad = resolveMapFocusPadding({ layoutMode: 'mobile', sheetHeightPx: 251 });
  assert.ok(mobileHalfPad.bottom > mobilePeekPad.bottom);
});

test('offsetCenterForFocus shifts the camera center so the target renders inside the Focus Area', () => {
  const seoul = { lat: 37.5446, lng: 127.056 };
  const zoom = 15;
  const worldSize = 256 * 2 ** zoom;
  const toWorld = (p) => {
    const sinLat = Math.sin((p.lat * Math.PI) / 180);
    return {
      x: ((p.lng + 180) / 360) * worldSize,
      y: (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * worldSize,
    };
  };

  // Desktop symmetric padding keeps the target at the exact center.
  const desktopCenter = offsetCenterForFocus(seoul, zoom, resolveMapFocusPadding({ layoutMode: 'desktop' }));
  assert.deepEqual(desktopCenter, seoul);

  // Fold reserves 356px on the left and 56px on the right -> camera shifts west by 150px so the pin appears right of center.
  const foldPad = resolveMapFocusPadding({ layoutMode: 'fold' });
  const foldCenter = offsetCenterForFocus(seoul, zoom, foldPad);
  assert.ok(foldCenter.lng < seoul.lng);
  const foldDeltaX = toWorld(seoul).x - toWorld(foldCenter).x;
  const foldDeltaY = toWorld(seoul).y - toWorld(foldCenter).y;
  assert.ok(Math.abs(foldDeltaX - (foldPad.left - foldPad.right) / 2) < 0.01);
  assert.ok(Math.abs(foldDeltaY - (foldPad.top - foldPad.bottom) / 2) < 0.01);

  // Mobile reserves space at the bottom for the sheet -> camera shifts south so the pin appears above the sheet.
  const mobilePad = resolveMapFocusPadding({ layoutMode: 'mobile', sheetHeightPx: 320 });
  const mobileCenter = offsetCenterForFocus(seoul, zoom, mobilePad);
  assert.ok(Math.abs(mobileCenter.lng - seoul.lng) < 1e-9);
  assert.ok(mobileCenter.lat < seoul.lat);
  const mobileDeltaY = toWorld(seoul).y - toWorld(mobileCenter).y;
  assert.ok(Math.abs(mobileDeltaY - (mobilePad.top - mobilePad.bottom) / 2) < 0.01);

  // Antimeridian crossing stays normalized within [-180, 180].
  const nearDateLine = offsetCenterForFocus({ lat: 35.0, lng: -179.99 }, 10, foldPad);
  assert.ok(nearDateLine.lng >= -180 && nearDateLine.lng <= 180);
  assert.ok(nearDateLine.lng > 170);
});

test('sheetSnapHeights computes ordered peek, half, and full heights for mobile and fold left-docked sheet', () => {
  const nearby = sheetSnapHeights(660, false, 'mobile');
  assert.equal(nearby.peek, 64);
  assert.equal(nearby.half, 251);
  assert.equal(nearby.full, 581);
  assert.ok(nearby.peek < nearby.half && nearby.half < nearby.full);

  const detail = sheetSnapHeights(660, true, 'mobile');
  assert.equal(detail.peek, 98);
  assert.equal(detail.half, 317);
  assert.equal(detail.full, 581);
  assert.ok(detail.peek < detail.half && detail.half < detail.full);

  // Fold unfolded (768x576): full docks 12px below the 44px top-left search pill (576 - 68 = 508px).
  const foldNearby = sheetSnapHeights(576, false, 'fold');
  assert.equal(foldNearby.peek, 64);
  assert.equal(foldNearby.half, 288);
  assert.equal(foldNearby.full, 508);
  assert.ok(foldNearby.peek < foldNearby.half && foldNearby.half < foldNearby.full);

  const foldDetail = sheetSnapHeights(576, true, 'fold');
  assert.equal(foldDetail.peek, 98);
  assert.equal(foldDetail.full, 508);
  assert.ok(foldDetail.peek < foldDetail.half && foldDetail.half < foldDetail.full);

  const tiny = sheetSnapHeights(360, true, 'fold');
  assert.ok(tiny.peek < tiny.half && tiny.half < tiny.full && tiny.full <= 360);
});

test('resolveSheetSnapAfterDrag snaps monotonically by flick direction for both mobile and fold', () => {
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 90, velocityY: -0.6, viewportHeight: 660, hasPanel: false }),
    'half',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 280, velocityY: -0.6, viewportHeight: 660, hasPanel: false }),
    'full',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 520, velocityY: -0.8, viewportHeight: 660, hasPanel: false }),
    'full',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 290, velocityY: 0.6, viewportHeight: 660, hasPanel: true }),
    'peek',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 100, velocityY: 0.8, viewportHeight: 660, hasPanel: false }),
    'peek',
  );
  // Fold sheet snapping against fold targets (64 / 288 / 508 at vh=576)
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 460, velocityY: -0.05, viewportHeight: 576, hasPanel: false, layoutMode: 'fold' }),
    'full',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 275, velocityY: 0.05, viewportHeight: 576, hasPanel: false, layoutMode: 'fold' }),
    'half',
  );
});

test('nextSheetSnap cycles peek -> half -> full -> peek', () => {
  assert.equal(nextSheetSnap('peek'), 'half');
  assert.equal(nextSheetSnap('half'), 'full');
  assert.equal(nextSheetSnap('full'), 'peek');
});

test('resolveTopBarCollapsedAfterDrag collapses on upward swipe, expands on downward pull, and respects reversals', () => {
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -28, velocityY: -0.1 }), true);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -8, velocityY: -0.5 }), true);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -10, velocityY: -0.05 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -28, velocityY: 0.5 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: 6, velocityY: -0.5 }), false);

  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 20, velocityY: 0.05 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 6, velocityY: 0.4 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 6, velocityY: 0.05 }), true);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 24, velocityY: -0.5 }), true);
});

test('resolveSheetModalDismissAfterDrag dismisses on downward pull or flick and cancels on upward reversal', () => {
  assert.equal(resolveSheetModalDismissAfterDrag({ deltaY: 44, velocityY: 0.05 }), true);
  assert.equal(resolveSheetModalDismissAfterDrag({ deltaY: 14, velocityY: 0.45 }), true);
  assert.equal(resolveSheetModalDismissAfterDrag({ deltaY: 18, velocityY: 0.05 }), false);
  assert.equal(resolveSheetModalDismissAfterDrag({ deltaY: -12, velocityY: 0.5 }), false);
  // Pulled down 50px, then flicked upward to keep modal open.
  assert.equal(resolveSheetModalDismissAfterDrag({ deltaY: 50, velocityY: -0.45 }), false);
});

test('vertical drag tracker distinguishes tap, horizontal swipe, and vertical drag while decaying stale velocity', () => {
  assert.equal(DRAG_ACTIVATION_PX, 6);
  assert.equal(VELOCITY_STALE_MS, 80);

  // Clean tap (< 6px in both axes)
  let tapState = beginVerticalDrag(1, 500, 1000, 120);
  ({ state: tapState } = updateVerticalDrag(tapState, 498, 1016, 123));
  const tapResult = finishVerticalDrag(tapState, 498, 1030, 123);
  assert.equal(tapResult.moved, false);
  assert.equal(tapResult.tapped, true);

  // Pure horizontal swipe across header must not misfire as a tap or vertical drag
  let horizState = beginVerticalDrag(2, 500, 1000, 100);
  ({ state: horizState } = updateVerticalDrag(horizState, 502, 1030, 155));
  const horizResult = finishVerticalDrag(horizState, 502, 1045, 155);
  assert.equal(horizResult.moved, false);
  assert.equal(horizResult.tapped, false);

  // Vertical drag crosses 6px threshold
  let state = beginVerticalDrag(3, 500, 1000, 100);
  ({ state } = updateVerticalDrag(state, 496, 1016, 101));
  assert.equal(state.moved, false);

  ({ state } = updateVerticalDrag(state, 440, 1040, 102));
  assert.equal(state.moved, true);
  assert.ok(state.velocityY < -1);

  const flick = finishVerticalDrag(state, 440, 1050, 102);
  assert.equal(flick.moved, true);
  assert.equal(flick.tapped, false);
  assert.equal(flick.deltaY, -60);
  assert.ok(flick.velocityY < -1);

  // Holding finger still > 80ms before lifting decays release velocity to 0
  const paused = finishVerticalDrag(state, 440, 1180, 102);
  assert.equal(paused.moved, true);
  assert.equal(paused.tapped, false);
  assert.equal(paused.deltaY, -60);
  assert.equal(paused.velocityY, 0);
});

test('isSheetHeaderDragTarget allows handle and header text (e.g. store name) while excluding buttons and links', () => {
  const fakeEl = (matches) => ({
    closest(selector) {
      return selector
        .split(',')
        .map((s) => s.trim())
        .some((s) => matches.includes(s))
        ? {}
        : null;
    },
  });

  // Top handle button itself is always draggable/tappable even though it is a <button>.
  assert.equal(isSheetHeaderDragTarget(fakeEl(['[data-sheet-handle]', 'button'])), true);

  // Store name, tag chip, distance/address, or header blank space inside [data-sheet-header].
  assert.equal(isSheetHeaderDragTarget(fakeEl(['[data-sheet-header]'])), true);

  // Interactive controls inside [data-sheet-header] (BackPill, ViewToggle, Directions link, X button) keep native clicks.
  assert.equal(isSheetHeaderDragTarget(fakeEl(['[data-sheet-header]', 'button'])), false);
  assert.equal(isSheetHeaderDragTarget(fakeEl(['[data-sheet-header]', 'a[href]'])), false);
  assert.equal(isSheetHeaderDragTarget(fakeEl(['[data-sheet-header]', '[role="button"]'])), false);

  // Body content outside [data-sheet-header] (scroll list, PlaceCard, TagChipRail, Roadview) is ignored.
  assert.equal(isSheetHeaderDragTarget(fakeEl([])), false);
  assert.equal(isSheetHeaderDragTarget(null), false);
});

test('ui-store shares a single Snap model across mobile and fold without separate foldPanelOpen state', () => {
  const { useUiStore } = loadTs('../src/stores/ui-store.ts');
  const ui = () => useUiStore.getState();

  assert.equal('isMobile' in ui(), false);
  assert.equal('setIsMobile' in ui(), false);
  assert.equal('foldPanelOpen' in ui(), false);
  assert.equal('setFoldPanelOpen' in ui(), false);
  assert.equal(ui().layoutMode, 'desktop');
  assert.equal(ui().mobileSnap, 'peek');
  assert.equal(ui().topBarCollapsed, false);

  let emissions = 0;
  const unsub = useUiStore.subscribe(() => { emissions++; });

  ui().setLayoutMode('mobile');
  assert.equal(ui().layoutMode, 'mobile');
  assert.equal(emissions, 1);

  ui().setLayoutMode('mobile');
  assert.equal(emissions, 1);

  // Unfolding from mobile -> fold preserves the current Snap while resetting mobile topBarCollapsed.
  ui().setTopBarCollapsed(true);
  ui().setActivePlace('place-1');
  assert.equal(ui().mobileSnap, 'half');

  ui().setLayoutMode('fold');
  assert.equal(ui().layoutMode, 'fold');
  assert.equal(ui().mobileSnap, 'half');
  assert.equal(ui().topBarCollapsed, false);

  unsub();

  ui().setMobileSnap('full');
  ui().setActivePlace('place-2');
  assert.equal(ui().mobileSnap, 'full');
  ui().setMobileSnap('peek');
  assert.equal(ui().mobileSnap, 'peek');
});
