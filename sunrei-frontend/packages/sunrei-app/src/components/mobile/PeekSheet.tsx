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
  nextSheetSnap,
  resolveSheetSnapAfterDrag,
  sheetSnapHeights,
} from '@/domain/layout';
import type { Snap } from '@/domain/map';
import { TagChipRail } from '@/components/panels';
import { SourceRail } from '@/components/desktop/SourceRail';
import { MapControls } from '@/components/map-chrome';
import { Handle, ViewToggle } from '@/components/wf';
import { useUiStore } from '@/stores/ui-store';
import { cn } from '@/lib/utils';

export type { Snap };

type DragSession = {
  pointerId: number;
  startY: number;
  startHeight: number;
  startSnap: Snap;
  lastY: number;
  lastTime: number;
  velocityY: number;
  moved: boolean;
};

function readViewportHeight(): number {
  if (typeof window === 'undefined') return 660;
  return Math.round(window.visualViewport?.height ?? window.innerHeight);
}

/**
 * 모바일(<720px) 하단 시트다.
 * 기본 64px peek으로 시작해 지도 영역을 최대화하고, 핸들 드래그로
 * peek ↔ half(38%·패널 48%) ↔ full(88%) 사이를 부드럽게 조절한다.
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
  const snap = useUiStore((s) => s.mobileSnap);
  const setSnap = useUiStore((s) => s.setMobileSnap);
  const videoPreview = useUiStore((s) => s.videoPreview);

  const hasPanel = Boolean(detailPanel || channelPanel);
  const [viewportHeight, setViewportHeight] = useState(readViewportHeight);
  const [dragHeight, setDragHeight] = useState<number | null>(null);
  const dragRef = useRef<DragSession | null>(null);
  const suppressClickRef = useRef(false);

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

  const heights = sheetSnapHeights(viewportHeight, hasPanel);
  const activeHeight = dragHeight ?? heights[snap];
  const isDragging = dragHeight !== null;
  const hideRecenter =
    Boolean(videoPreview) ||
    snap === 'full' ||
    activeHeight > viewportHeight * 0.72;

  const onPointerDown = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      startHeight: heights[snap],
      startSnap: snap,
      lastY: event.clientY,
      lastTime: performance.now(),
      velocityY: 0,
      moved: false,
    };
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    const now = performance.now();
    const dt = Math.max(1, now - session.lastTime);
    const dy = event.clientY - session.startY;
    session.velocityY = (event.clientY - session.lastY) / dt;
    session.lastY = event.clientY;
    session.lastTime = now;
    if (Math.abs(dy) >= 6) session.moved = true;

    const nextHeight = Math.min(
      heights.full,
      Math.max(heights.peek, session.startHeight - dy),
    );
    setDragHeight(nextHeight);
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (session.moved) {
      suppressClickRef.current = true;
      const finalHeight = Math.min(
        heights.full,
        Math.max(heights.peek, session.startHeight - (event.clientY - session.startY)),
      );
      setSnap(
        resolveSheetSnapAfterDrag({
          currentHeight: finalHeight,
          startSnap: session.startSnap,
          velocityY: session.velocityY,
          viewportHeight,
          hasPanel,
        }),
      );
    }
    dragRef.current = null;
    setDragHeight(null);
  };

  const handleCycleClick = () => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    setSnap(nextSheetSnap(snap));
  };

  const showingMiniPanel = hasPanel && snap === 'peek' && !isDragging && miniPanelHeader;
  const showingNearbyPeek = !hasPanel && snap === 'peek' && !isDragging;

  return (
    <div
      data-testid="mobile-peek-sheet"
      data-snap={snap}
      style={{ height: `${activeHeight}px` }}
      className={cn(
        'absolute bottom-0 left-0 right-0 z-20 flex flex-col rounded-t-[18px] border-t border-line2 bg-card',
        'shadow-[0_-4px_16px_rgba(0,0,0,0.08)]',
        !isDragging && 'transition-[height] duration-200 ease-out',
      )}
    >
      {/* 내 위치 버튼은 시트 상단 우측에 매달려 드래그 높이를 그대로 따라 움직인다. */}
      <div
        className={cn(
          'absolute -top-[48px] right-3 z-20 transition-opacity duration-150',
          hideRecenter && 'pointer-events-none opacity-0',
        )}
      >
        <MapControls zoom={false} />
      </div>

      <button
        type="button"
        onClick={handleCycleClick}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        aria-label={t('resizeSheet')}
        className="w-full shrink-0 cursor-grab touch-none active:cursor-grabbing"
      >
        <Handle />
      </button>

      {showingMiniPanel ? (
        miniPanelHeader
      ) : detailPanel ? (
        detailPanel
      ) : channelPanel ? (
        channelPanel
      ) : showingNearbyPeek ? (
        <div className="flex flex-1 items-center justify-between gap-2 px-4 pb-2">
          <button
            type="button"
            onClick={() => setSnap('half')}
            className="flex min-w-0 flex-1 items-baseline gap-2 text-left"
          >
            <span className="truncate text-[14.5px] font-extrabold text-foreground">
              {showingPrevious ? t('showPrevious') : t('placesNear', { count })}
            </span>
            {!showingPrevious && (
              <span className="shrink-0 text-[11.5px] font-semibold text-ink3">
                {t('nearestFirst')}
              </span>
            )}
          </button>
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
      ) : (
        <>
          <div className="flex shrink-0 items-center justify-between px-[14px] pb-2 pt-0.5">
            <span className="text-[15px] font-extrabold">
              {showingPrevious ? t('showPrevious') : t('placesNear', { count })}
            </span>
            <ViewToggle map={false} onChange={(m) => setSnap(m ? 'peek' : 'half')} />
          </div>
          <SourceRail />
          <TagChipRail />
          {listBody}
        </>
      )}
    </div>
  );
}
