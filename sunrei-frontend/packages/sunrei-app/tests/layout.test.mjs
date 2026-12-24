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
  resolveLayoutMode,
  sheetSnapHeights,
  resolveSheetSnapAfterDrag,
  nextSheetSnap,
  resolveTopBarCollapsedAfterDrag,
} = loadTs('../src/domain/layout.ts');

test('resolveLayoutMode maps cover/mobile, fold unfolded, and desktop widths to 3 tiers', () => {
  assert.equal(FOLD_BREAKPOINT, 720);
  assert.equal(DESKTOP_BREAKPOINT, 1024);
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

test('sheetSnapHeights computes ordered peek, half, and full heights for nearby and detail panels', () => {
  const nearby = sheetSnapHeights(660, false);
  assert.equal(nearby.peek, 64);
  assert.equal(nearby.half, 251);
  assert.equal(nearby.full, 581);
  assert.ok(nearby.peek < nearby.half && nearby.half < nearby.full);

  const detail = sheetSnapHeights(660, true);
  assert.equal(detail.peek, 98);
  assert.equal(detail.half, 317);
  assert.equal(detail.full, 581);
  assert.ok(detail.peek < detail.half && detail.half < detail.full);

  const tiny = sheetSnapHeights(360, true);
  assert.ok(tiny.peek < tiny.half && tiny.half < tiny.full && tiny.full <= 360);
});

test('resolveSheetSnapAfterDrag snaps by flick velocity or nearest target height', () => {
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 90, startSnap: 'peek', velocityY: -0.6, viewportHeight: 660, hasPanel: false }),
    'half',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 280, startSnap: 'half', velocityY: -0.6, viewportHeight: 660, hasPanel: false }),
    'full',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 290, startSnap: 'half', velocityY: 0.6, viewportHeight: 660, hasPanel: true }),
    'peek',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 110, startSnap: 'half', velocityY: 0.05, viewportHeight: 660, hasPanel: false }),
    'peek',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 270, startSnap: 'peek', velocityY: -0.05, viewportHeight: 660, hasPanel: false }),
    'half',
  );
  assert.equal(
    resolveSheetSnapAfterDrag({ currentHeight: 490, startSnap: 'half', velocityY: -0.05, viewportHeight: 660, hasPanel: false }),
    'full',
  );
});

test('nextSheetSnap cycles peek -> half -> full -> peek', () => {
  assert.equal(nextSheetSnap('peek'), 'half');
  assert.equal(nextSheetSnap('half'), 'full');
  assert.equal(nextSheetSnap('full'), 'peek');
});

test('resolveTopBarCollapsedAfterDrag collapses on upward swipe and expands on downward pull', () => {
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -28, velocityY: -0.1 }), true);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -8, velocityY: -0.5 }), true);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: false, deltaY: -10, velocityY: -0.05 }), false);

  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 20, velocityY: 0.05 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 6, velocityY: 0.4 }), false);
  assert.equal(resolveTopBarCollapsedAfterDrag({ collapsed: true, deltaY: 6, velocityY: 0.05 }), true);
});

test('ui-store defaults to peek sheet, syncs layoutMode with isMobile, and lifts peek when opening a place', () => {
  const { useUiStore } = loadTs('../src/stores/ui-store.ts');
  const ui = () => useUiStore.getState();

  assert.equal(ui().mobileSnap, 'peek');
  assert.equal(ui().topBarCollapsed, false);
  assert.equal(ui().foldPanelOpen, true);

  ui().setLayoutMode('mobile');
  assert.equal(ui().layoutMode, 'mobile');
  assert.equal(ui().isMobile, true);

  ui().setLayoutMode('fold');
  assert.equal(ui().layoutMode, 'fold');
  assert.equal(ui().isMobile, false);

  ui().setLayoutMode('desktop');
  assert.equal(ui().layoutMode, 'desktop');
  assert.equal(ui().isMobile, false);

  ui().setMobileSnap('peek');
  ui().setFoldPanelOpen(false);
  ui().setActivePlace('place-1');
  assert.equal(ui().mobileSnap, 'half');
  assert.equal(ui().foldPanelOpen, true);
  ui().setMobileSnap('full');
  ui().setActivePlace('place-2');
  assert.equal(ui().mobileSnap, 'full');
  ui().setMobileSnap('peek');
  assert.equal(ui().mobileSnap, 'peek');
});
