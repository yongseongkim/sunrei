'use client';

import {
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react';
import { useTranslations } from 'next-intl';
import { ChevronUp } from 'lucide-react';
import {
  beginVerticalDrag,
  finishVerticalDrag,
  isSheetHeaderDragTarget,
  nextSheetSnap,
  resolveSheetSnapAfterDrag,
  sheetSnapHeights,
  SUPPRESS_CLICK_WINDOW_MS,
  updateVerticalDrag,
  type VerticalDragState,
} from '@/domain/layout';
import type { Snap } from '@/domain/map';
import { TagChipRail } from '@/components/panels';
import { SourceRail } from '@/components/desktop/SourceRail';
import { MapControls } from '@/components/map-chrome';
import { Handle, ViewToggle } from '@/components/wf';
import { useUiStore } from '@/stores/ui-store';
import { cn } from '@/lib/utils';

export type { Snap };

type SheetDragSession = {
  tracker: VerticalDragState;
  startHeight: number;
};

function readViewportHeight(): number {
  if (typeof window === 'undefined') return 660;
  return Math.round(window.visualViewport?.height ?? window.innerHeight);
}

/**
 * 모바일(<720px, 전체 폭)과 Fold 펼침(720px~1023px, 좌측 320px 도킹)이 공유하는 드래그 바텀시트다.
 * 상단 핸들뿐 아니라 가게·채널·시리즈 이름 등 확장 헤더([data-sheet-header]) 전체에서
 * 드래그와 탭 접기·펼치기를 지원해 작은 핸들을 정밀하게 조준하지 않아도 조작할 수 있다.
 */
export function PeekSheet({
  detailPanel,
  channelPanel,
  miniPanelHeader,
  listBody,
  count,
  showingPrevious,
}: {
  detailPanel: ReactNode | null;
  channelPanel: ReactNode | null;
  miniPanelHeader: ReactNode | null;
  listBody: ReactNode;
  count: number;
  showingPrevious: boolean;
}) {
  const t = useTranslations('list');
  const layoutMode = useUiStore((s) => s.layoutMode);
  const isFold = layoutMode === 'fold';
  const snap = useUiStore((s) => s.mobileSnap);
  const setSnap = useUiStore((s) => s.setMobileSnap);
  const videoPreview = useUiStore((s) => s.videoPreview);
  const streetViewExpanded = useUiStore((s) => s.streetViewExpanded);
  const searchOpen = useUiStore((s) => s.searchOpen);
  const hideForFoldSearch = isFold && searchOpen;

  const hasPanel = Boolean(detailPanel || channelPanel);
  const [viewportHeight, setViewportHeight] = useState(readViewportHeight);
  const [dragHeight, setDragHeight] = useState<number | null>(null);
  const dragRef = useRef<SheetDragSession | null>(null);
  const suppressClickUntilRef = useRef(0);

  useEffect(() => {
    const update = () => setViewportHeight(readViewportHeight());
    update();
    window.addEventListener('resize', update);
    window.visualViewport?.addEventListener('resize', update);
    return () => {
      window.removeEventListener('resize', update);
      window.visualViewport?.removeEventListener('resize', update);
    };
  }, []);

  const heights = sheetSnapHeights(viewportHeight, hasPanel, layoutMode);
  const activeHeight = dragHeight ?? heights[snap];
  const isDragging = dragHeight !== null;
  const hideRecenter =
    Boolean(videoPreview) ||
    snap === 'full' ||
    activeHeight > viewportHeight * 0.72;

  const clampHeight = (heightPx: number) =>
    Math.min(heights.full, Math.max(heights.peek, heightPx));

  const releaseCapture = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    if (!isSheetHeaderDragTarget(event.target)) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      tracker: beginVerticalDrag(
        event.pointerId,
        event.clientY,
        performance.now(),
        event.clientX,
      ),
      startHeight: heights[snap],
    };
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.tracker.pointerId !== event.pointerId) return;
    const { state, deltaY } = updateVerticalDrag(
      session.tracker,
      event.clientY,
      performance.now(),
      event.clientX,
    );
    session.tracker = state;
    if (state.moved) {
      setDragHeight(clampHeight(session.startHeight - deltaY));
    }
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.tracker.pointerId !== event.pointerId) return;
    releaseCapture(event);
    const now = performance.now();
    const result = finishVerticalDrag(
      session.tracker,
      event.clientY,
      now,
      event.clientX,
    );
    if (result.moved) {
      suppressClickUntilRef.current = now + SUPPRESS_CLICK_WINDOW_MS;
      const finalHeight = clampHeight(session.startHeight - result.deltaY);
      setSnap(
        resolveSheetSnapAfterDrag({
          currentHeight: finalHeight,
          velocityY: result.velocityY,
          viewportHeight,
          hasPanel,
          layoutMode,
        }),
      );
    } else if (result.tapped) {
      // 포인터 캡처 시 click target이 상위 컨테이너로 바뀌므로 탭 토글도 여기서 즉시 처리하고 합성 click 중복 실행은 막는다.
      suppressClickUntilRef.current = now + SUPPRESS_CLICK_WINDOW_MS;
      setSnap(nextSheetSnap(snap));
    }
    dragRef.current = null;
    setDragHeight(null);
  };

  const onPointerCancel = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.tracker.pointerId !== event.pointerId) return;
    releaseCapture(event);
    dragRef.current = null;
    setDragHeight(null);
  };

  // 키보드(Enter/Space)로 상단 핸들 버튼을 활성화했을 때만 동작한다.
  const handleKeyboardCycleClick = () => {
    if (performance.now() < suppressClickUntilRef.current) {
      suppressClickUntilRef.current = 0;
      return;
    }
    setSnap(nextSheetSnap(snap));
  };

  const showingMiniPanel =
    hasPanel && snap === 'peek' && !isDragging && Boolean(miniPanelHeader);
  const showingNearbyPeek = !hasPanel && snap === 'peek' && !isDragging;
  const inertPanelBody = showingMiniPanel && !streetViewExpanded;

  return (
    <div
      data-testid="mobile-peek-sheet"
      data-layout={layoutMode}
      data-snap={snap}
      inert={hideForFoldSearch || undefined}
      aria-hidden={hideForFoldSearch || undefined}
      style={{ height: `${activeHeight}px` }}
      className={cn(
        'absolute bottom-0 z-20 flex flex-col rounded-t-[18px] border-t border-line2 bg-card',
        isFold
          ? 'left-3 w-[320px] border-x shadow-[0_-4px_24px_rgba(26,24,22,0.13)]'
          : 'left-0 right-0 shadow-[0_-4px_16px_rgba(0,0,0,0.08)]',
        !isDragging && 'transition-[height,opacity] duration-200 ease-out',
        hideForFoldSearch && 'pointer-events-none opacity-0',
      )}
    >
      {/* 모바일(<720px)에서만 내 위치 버튼을 시트 상단 우측에 매달고, Fold는 우측 Focus Area 하단 컨트롤을 쓴다. */}
      {!isFold && (
        <div
          inert={hideRecenter || undefined}
          aria-hidden={hideRecenter || undefined}
          className={cn(
            'absolute -top-[48px] right-3 z-20 transition-opacity duration-150',
            hideRecenter && 'pointer-events-none opacity-0',
          )}
        >
          <MapControls zoom={false} />
        </div>
      )}

      {/* 본문 래퍼가 overflow-hidden으로 시트 높이에 맞춰 잘라 내고, 헤더 영역의 포인터 이벤트를 위임받아 처리한다. */}
      <div
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-t-[18px]"
      >
        <button
          type="button"
          data-sheet-handle
          onClick={handleKeyboardCycleClick}
          aria-label={t('resizeSheet')}
          className="w-full shrink-0 cursor-grab touch-none active:cursor-grabbing"
        >
          <Handle />
        </button>

        {hasPanel ? (
          <>
            {showingMiniPanel && miniPanelHeader}
            {/* peek 접힘에서도 스크롤 위치와 인라인 로드뷰 인스턴스를 보존하도록 언마운트나 display:none 대신 높이만 0으로 접는다. */}
            <div
              inert={inertPanelBody || undefined}
              aria-hidden={inertPanelBody || undefined}
              className={cn(
                'flex min-h-0 flex-1 flex-col overflow-hidden',
                showingMiniPanel && 'h-0 flex-none',
                inertPanelBody && 'pointer-events-none',
              )}
            >
              {detailPanel ?? channelPanel}
            </div>
          </>
        ) : (
          <>
            {showingNearbyPeek && (
              <div
                data-sheet-header
                className="flex flex-1 cursor-grab touch-none select-none items-center justify-between gap-2 px-4 pb-2 active:cursor-grabbing"
              >
                <div className="flex min-w-0 flex-1 items-baseline gap-2 text-left">
                  <span className="truncate text-[14.5px] font-extrabold text-foreground">
                    {showingPrevious ? t('showPrevious') : t('placesNear', { count })}
                  </span>
                  {!showingPrevious && !isFold && (
                    <span className="shrink-0 text-[11.5px] font-semibold text-ink3">
                      {t('nearestFirst')}
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setSnap('half')}
                  className={cn(
                    'inline-flex h-[30px] shrink-0 items-center gap-1 rounded-full border px-3 text-[12px] font-extrabold transition-colors',
                    showingPrevious
                      ? 'border-line2 bg-bg2 text-ink2'
                      : 'border-primary bg-accent-soft text-accent-ink',
                  )}
                >
                  {t('showList')}
                  <ChevronUp className="h-3.5 w-3.5" strokeWidth={2.4} />
                </button>
              </div>
            )}
            <div
              inert={showingNearbyPeek || undefined}
              aria-hidden={showingNearbyPeek || undefined}
              className={cn(
                'flex min-h-0 flex-1 flex-col overflow-hidden',
                showingNearbyPeek && 'h-0 flex-none pointer-events-none',
              )}
            >
              <div
                data-sheet-header
                className="flex shrink-0 cursor-grab touch-none select-none items-center justify-between px-4 pb-2 pt-0.5 active:cursor-grabbing"
              >
                <span className="text-[15px] font-extrabold">
                  {showingPrevious ? t('showPrevious') : t('placesNear', { count })}
                </span>
                <ViewToggle map={false} onChange={(m) => setSnap(m ? 'peek' : 'half')} />
              </div>
              <SourceRail />
              <TagChipRail />
              {listBody}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
