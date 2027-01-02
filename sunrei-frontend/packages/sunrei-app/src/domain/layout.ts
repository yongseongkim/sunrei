import type { LatLng, Snap } from '@/domain/map';

/**
 * 뷰포트 폭에 따른 3단계 배치 모드다.
 * - mobile (< 720px): 일반 모바일과 Fold 커버 화면. 1줄 유동 상단 바와 전체 폭 드래그 하단 시트를 쓴다.
 * - fold (720px~1023px): Fold·iPhone Duo 펼침과 소형 태블릿. 좌측 상단 플로팅 검색 필(320px)과
 *   좌측 도킹 드래그 하단 시트(320px, peek·half·full), 우측 Focus Area 지도를 쓴다.
 * - desktop (>= 1024px): 고정 408px 좌측 사이드바를 쓴다.
 */
export type LayoutMode = 'mobile' | 'fold' | 'desktop';
export type OverlayPlacement = 'bottom-full' | 'bottom-left' | 'center';

export interface MapFocusPadding {
  readonly top: number;
  readonly right: number;
  readonly bottom: number;
  readonly left: number;
}

export const FOLD_BREAKPOINT = 720;
export const DESKTOP_BREAKPOINT = 1024;
export const FOLD_SHEET_WIDTH_PX = 320;
export const FOLD_SHEET_LEFT_PX = 12;
/** 좌측 상단 검색 필(top 12px + 높이 44px)과 전체 펼침 시트 사이 간격(12px)을 합친 상단 여유 높이다. */
export const FOLD_TOP_CLEARANCE_PX = 68;
export const DRAG_ACTIVATION_PX = 6;
export const VELOCITY_STALE_MS = 80;
export const SUPPRESS_CLICK_WINDOW_MS = 120;

const DEFAULT_VIEWPORT_HEIGHT_PX = 660;
const MIN_VIEWPORT_HEIGHT_PX = 320;
const NEARBY_PEEK_HEIGHT_PX = 64;
const PANEL_PEEK_HEIGHT_PX = 98;
const SNAP_ORDER: readonly Snap[] = ['peek', 'half', 'full'];

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function resolveLayoutMode(widthPx: number): LayoutMode {
  if (widthPx >= DESKTOP_BREAKPOINT) return 'desktop';
  if (widthPx >= FOLD_BREAKPOINT) return 'fold';
  return 'mobile';
}

/**
 * 전역 시트(태그 필터·로그인)가 폴드 중앙 주름(50%)에 걸치지 않도록 화면 모드별 정렬 축을 정한다.
 */
export function resolveOverlayPlacement(layoutMode: LayoutMode): OverlayPlacement {
  if (layoutMode === 'mobile') return 'bottom-full';
  if (layoutMode === 'fold') return 'bottom-left';
  return 'center';
}

/**
 * 마커와 fitBounds 카메라가 상단 바나 바텀시트에 가리지 않도록 유효 지도 영역(Focus Area) 여백을 계산한다.
 */
export function resolveMapFocusPadding(input: {
  layoutMode: LayoutMode;
  sheetHeightPx?: number;
}): MapFocusPadding {
  if (input.layoutMode === 'desktop') {
    return { top: 64, right: 64, bottom: 64, left: 64 };
  }
  if (input.layoutMode === 'fold') {
    return {
      top: FOLD_TOP_CLEARANCE_PX,
      right: 56,
      bottom: 64,
      left: FOLD_SHEET_LEFT_PX + FOLD_SHEET_WIDTH_PX + 24,
    };
  }
  const sheetHeight = Number.isFinite(input.sheetHeightPx)
    ? (input.sheetHeightPx as number)
    : NEARBY_PEEK_HEIGHT_PX;
  return {
    top: 76,
    right: 44,
    bottom: clamp(Math.round(sheetHeight + 28), 92, 300),
    left: 44,
  };
}

const MAX_MERCATOR_LAT = 85.05112878;

/**
 * 대상 좌표가 padding으로 정한 Focus Area 중앙에 놓이도록 Web Mercator 기준으로 지도 중심 좌표를 보정한다.
 * 좌측 시트(Fold)나 하단 시트(모바일)가 덮는 폭만큼 카메라 중심을 반대 방향으로 옮긴다.
 */
export function offsetCenterForFocus(
  point: LatLng,
  zoom: number,
  padding: MapFocusPadding,
): LatLng {
  const offsetX = (padding.left - padding.right) / 2;
  const offsetY = (padding.top - padding.bottom) / 2;
  if (offsetX === 0 && offsetY === 0) return point;

  const worldSize = 256 * 2 ** zoom;
  const clampedLat = clamp(point.lat, -MAX_MERCATOR_LAT, MAX_MERCATOR_LAT);
  const sinLat = Math.sin((clampedLat * Math.PI) / 180);
  const x = ((point.lng + 180) / 360) * worldSize - offsetX;
  const y =
    (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * worldSize -
    offsetY;

  const rawLng = (x / worldSize) * 360 - 180;
  const lng = ((((rawLng + 180) % 360) + 360) % 360) - 180;
  const n = Math.PI - (2 * Math.PI * clamp(y, 0, worldSize)) / worldSize;
  const lat = (180 / Math.PI) * Math.atan(Math.sinh(n));
  return { lat, lng };
}

/**
 * 모바일(전체 폭)과 Fold(좌측 320px 도킹) 하단 시트의 단계별 높이(px)를 계산한다.
 * Fold의 full은 좌측 상단 검색 필 바로 아래(vh - 68px)에 도킹되며, 모든 화면에서 peek < half < full을 보장한다.
 */
export function sheetSnapHeights(
  viewportHeightPx: number,
  hasPanel: boolean,
  layoutMode: LayoutMode = 'mobile',
): Record<Snap, number> {
  const safeHeight = Number.isFinite(viewportHeightPx)
    ? viewportHeightPx
    : DEFAULT_VIEWPORT_HEIGHT_PX;
  const vh = Math.max(MIN_VIEWPORT_HEIGHT_PX, Math.round(safeHeight));
  const peek = hasPanel ? PANEL_PEEK_HEIGHT_PX : NEARBY_PEEK_HEIGHT_PX;

  if (layoutMode === 'fold') {
    const full = Math.max(peek + 80, vh - FOLD_TOP_CLEARANCE_PX);
    const rawHalf = hasPanel
      ? clamp(Math.round(vh * 0.54), 260, 420)
      : clamp(Math.round(vh * 0.5), 240, 380);
    const half = clamp(rawHalf, peek + 40, full - 40);
    return { peek, half, full };
  }

  const full = Math.max(peek + 80, Math.round(vh * 0.88));
  const rawHalf = hasPanel
    ? clamp(Math.round(vh * 0.48), 260, 440)
    : clamp(Math.round(vh * 0.38), 220, 340);
  const half = clamp(rawHalf, peek + 40, full - 40);
  return { peek, half, full };
}

/**
 * 하단 시트 드래그가 끝났을 때 정착할 단계를 정한다.
 * velocityY는 화면 좌표 기준(px/ms)으로 위쪽 스와이프가 음수, 아래쪽 스와이프가 양수다.
 * 빠른 플릭은 시작 단계가 아니라 손을 뗀 높이(currentHeight) 기준으로 진행 방향의 다음 단계로만 보내,
 * 한 번에 길게 끌어 올렸을 때 반대 방향으로 되돌아가는 역스냅을 막는다.
 */
export function resolveSheetSnapAfterDrag(input: {
  currentHeight: number;
  velocityY: number;
  viewportHeight: number;
  hasPanel: boolean;
  layoutMode?: LayoutMode;
}): Snap {
  const targets = sheetSnapHeights(
    input.viewportHeight,
    input.hasPanel,
    input.layoutMode ?? 'mobile',
  );
  if (input.velocityY <= -0.45) {
    for (const snap of SNAP_ORDER) {
      if (targets[snap] > input.currentHeight) return snap;
    }
    return 'full';
  }
  if (input.velocityY >= 0.45) {
    for (let i = SNAP_ORDER.length - 1; i >= 0; i--) {
      const snap = SNAP_ORDER[i];
      if (targets[snap] < input.currentHeight) return snap;
    }
    return 'peek';
  }

  let best: Snap = 'peek';
  let bestDist = Infinity;
  for (const snap of SNAP_ORDER) {
    const dist = Math.abs(input.currentHeight - targets[snap]);
    if (dist < bestDist) {
      bestDist = dist;
      best = snap;
    }
  }
  return best;
}

export function nextSheetSnap(snap: Snap): Snap {
  return snap === 'peek' ? 'half' : snap === 'half' ? 'full' : 'peek';
}

/**
 * 유동 상단 바의 수직 드래그가 끝났을 때 접힘 여부를 정한다.
 * deltaY(px)와 velocityY(px/ms)는 위쪽이 음수, 아래쪽이 양수다.
 * 손을 떼기 직전 반대 방향으로 빠르게 되돌리면 그 방향을 우선한다.
 */
export function resolveTopBarCollapsedAfterDrag(input: {
  collapsed: boolean;
  deltaY: number;
  velocityY: number;
}): boolean {
  if (!input.collapsed) {
    if (input.velocityY >= 0.35) return false;
    return input.deltaY <= -22 || (input.deltaY < 0 && input.velocityY <= -0.35);
  }
  if (input.velocityY <= -0.35) return true;
  return !(input.deltaY >= 16 || (input.deltaY > 0 && input.velocityY >= 0.3));
}

/**
 * 모달 하단 시트(SheetModal) 핸들을 아래로 당겼을 때 닫을지 판정한다.
 * 손을 떼기 직전 위로 되돌리면 열린 상태를 유지한다.
 */
export function resolveSheetModalDismissAfterDrag(input: {
  deltaY: number;
  velocityY: number;
}): boolean {
  if (input.velocityY <= -0.35) return false;
  return input.deltaY >= 36 || (input.deltaY > 0 && input.velocityY >= 0.35);
}

export interface VerticalDragState {
  readonly pointerId: number;
  readonly startX: number;
  readonly startY: number;
  readonly lastY: number;
  readonly lastTimeMs: number;
  readonly velocityY: number;
  readonly moved: boolean;
  readonly cancelledTap: boolean;
}

export function beginVerticalDrag(
  pointerId: number,
  clientY: number,
  nowMs: number,
  clientX = 0,
): VerticalDragState {
  return {
    pointerId,
    startX: clientX,
    startY: clientY,
    lastY: clientY,
    lastTimeMs: nowMs,
    velocityY: 0,
    moved: false,
    cancelledTap: false,
  };
}

export function updateVerticalDrag(
  state: VerticalDragState,
  clientY: number,
  nowMs: number,
  clientX = state.startX,
): { state: VerticalDragState; deltaY: number } {
  const deltaX = clientX - state.startX;
  const deltaY = clientY - state.startY;
  const dt = Math.max(1, nowMs - state.lastTimeMs);
  const instantVelocity = (clientY - state.lastY) / dt;
  const velocityY = state.moved
    ? state.velocityY * 0.3 + instantVelocity * 0.7
    : instantVelocity;
  const moved = state.moved || Math.abs(deltaY) >= DRAG_ACTIVATION_PX;
  const cancelledTap =
    state.cancelledTap || moved || Math.abs(deltaX) >= DRAG_ACTIVATION_PX;
  return {
    state: {
      ...state,
      lastY: clientY,
      lastTimeMs: nowMs,
      velocityY,
      moved,
      cancelledTap,
    },
    deltaY,
  };
}

/**
 * 손을 멈춘 채 버티다가 떼면 직전 이동 속도가 아니라 정지 상태(velocityY = 0)로 판정하고,
 * 가로 스와이프는 세로 스냅도 탭 토글도 일으키지 않게 구분한다.
 */
export function finishVerticalDrag(
  state: VerticalDragState,
  clientY: number,
  nowMs: number,
  clientX = state.startX,
): { moved: boolean; tapped: boolean; deltaY: number; velocityY: number } {
  const deltaX = clientX - state.startX;
  const deltaY = clientY - state.startY;
  const moved = state.moved || Math.abs(deltaY) >= DRAG_ACTIVATION_PX;
  const cancelledTap =
    state.cancelledTap || moved || Math.abs(deltaX) >= DRAG_ACTIVATION_PX;
  const stale = nowMs - state.lastTimeMs > VELOCITY_STALE_MS;
  return {
    moved,
    tapped: !cancelledTap,
    deltaY,
    velocityY: stale ? 0 : state.velocityY,
  };
}

export interface SheetTargetLike {
  closest?: (selector: string) => unknown | null;
  parentElement?: SheetTargetLike | null;
}

const SHEET_INTERACTIVE_SELECTOR =
  'button, a[href], input, select, textarea, [role="button"], [data-no-sheet-drag]';

/**
 * 바텀시트 드래그와 탭 접기·펼치기를 시작할 수 있는 헤더 영역인지 판정한다.
 * 상단 전용 핸들([data-sheet-handle])은 항상 허용하고, 확장 헤더([data-sheet-header],
 * 가게·채널·시리즈 이름 섹션 등)에서는 뒤로 가기·길찾기 같은 내부 버튼·링크만 제외한다.
 */
export function isSheetHeaderDragTarget(target: unknown): boolean {
  if (!target || typeof target !== 'object') return false;
  const candidate = target as SheetTargetLike;
  const el =
    typeof candidate.closest === 'function'
      ? candidate
      : candidate.parentElement;
  if (!el || typeof el.closest !== 'function') return false;
  if (el.closest('[data-sheet-handle]')) return true;
  if (!el.closest('[data-sheet-header]')) return false;
  return !el.closest(SHEET_INTERACTIVE_SELECTOR);
}
