import type { Snap } from '@/domain/map';

/**
 * 뷰포트 폭에 따른 3단계 배치 모드다.
 * - mobile (< 720px): 일반 모바일과 Fold 커버 화면. 1줄 유동 상단 바와 드래그 하단 시트를 쓴다.
 * - fold (720px~1023px): Fold 펼침(4:3)과 소형 태블릿. 접을 수 있는 좌측 304px 플로팅 패널과 풀하이트 지도를 쓴다.
 * - desktop (>= 1024px): 고정 408px 좌측 사이드바를 쓴다.
 */
export type LayoutMode = 'mobile' | 'fold' | 'desktop';

export const FOLD_BREAKPOINT = 720;
export const DESKTOP_BREAKPOINT = 1024;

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
 * 모바일 하단 시트의 단계별 높이(px)를 계산한다.
 * 짧은 세로 화면에서도 peek < half < full 순서를 보장한다.
 */
export function sheetSnapHeights(
  viewportHeightPx: number,
  hasPanel: boolean,
): Record<Snap, number> {
  const vh = Math.max(MIN_VIEWPORT_HEIGHT_PX, Math.round(viewportHeightPx));
  const peek = hasPanel ? PANEL_PEEK_HEIGHT_PX : NEARBY_PEEK_HEIGHT_PX;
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
 */
export function resolveSheetSnapAfterDrag(input: {
  currentHeight: number;
  startSnap: Snap;
  velocityY: number;
  viewportHeight: number;
  hasPanel: boolean;
}): Snap {
  const startIndex = SNAP_ORDER.indexOf(input.startSnap);
  if (input.velocityY <= -0.45) {
    return SNAP_ORDER[Math.min(SNAP_ORDER.length - 1, startIndex + 1)];
  }
  if (input.velocityY >= 0.45) {
    return SNAP_ORDER[Math.max(0, startIndex - 1)];
  }

  const targets = sheetSnapHeights(input.viewportHeight, input.hasPanel);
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
 */
export function resolveTopBarCollapsedAfterDrag(input: {
  collapsed: boolean;
  deltaY: number;
  velocityY: number;
}): boolean {
  if (!input.collapsed) {
    return input.deltaY <= -22 || input.velocityY <= -0.35;
  }
  return !(input.deltaY >= 16 || input.velocityY >= 0.3);
}
