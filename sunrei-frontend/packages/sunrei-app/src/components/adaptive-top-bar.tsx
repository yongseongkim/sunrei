'use client';

import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { useTranslations } from 'next-intl';
import { ChevronDown, MapPin, Search } from 'lucide-react';
import {
  beginVerticalDrag,
  finishVerticalDrag,
  resolveTopBarCollapsedAfterDrag,
  SUPPRESS_CLICK_WINDOW_MS,
  updateVerticalDrag,
  type VerticalDragState,
} from '@/domain/layout';
import { AuthControl } from '@/components/auth';
import { MarkerIconSwitch, useAreaLabel } from '@/components/map-chrome';
import { useUiStore } from '@/stores/ui-store';
import { cn } from '@/lib/utils';

/**
 * 모바일(<720px)과 Fold 펼침(720px~1023px) 상단 크롬이다.
 * - mobile: 검색·지역·마커 전환·계정을 1줄(44px)로 묶고, 지도 드래그나 스와이프로 32px 풀탭으로 접는다.
 * - fold: 중앙 힌지(50%)를 침범하지 않도록 좌측 바텀시트와 같은 320px 폭의 검색 필을 좌상단에 고정하고,
 *   마커 전환과 계정은 우상단 Focus Area 모서리에 둔다.
 */
export function AdaptiveTopBar({
  variant,
  showSearch = true,
}: {
  variant: 'mobile' | 'fold';
  showSearch?: boolean;
}) {
  const nav = useTranslations('nav');
  const searchT = useTranslations('search');
  const listT = useTranslations('list');
  const areaLabel = useAreaLabel();

  const collapsed = useUiStore((s) => s.topBarCollapsed);
  const setCollapsed = useUiStore((s) => s.setTopBarCollapsed);
  const openSearch = useUiStore((s) => s.openSearch);

  const [dragY, setDragY] = useState(0);
  const [dragging, setDragging] = useState(false);
  const dragRef = useRef<VerticalDragState | null>(null);
  const suppressClickUntilRef = useRef(0);

  if (variant === 'fold') {
    return (
      <>
        {showSearch && (
          <button
            type="button"
            data-testid="fold-search-pill"
            onClick={openSearch}
            className={cn(
              'absolute left-3 top-3 z-20 flex h-11 w-[320px] items-center gap-2 rounded-full border border-line2 bg-card px-3.5 text-left',
              'shadow-[0_2px_12px_rgba(0,0,0,0.10)] transition-colors hover:border-ink3',
            )}
          >
            <Search className="h-[15px] w-[15px] shrink-0 text-ink2" strokeWidth={2.2} />
            {areaLabel && (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-bg2 px-2 py-0.5 text-[11px] font-bold text-foreground">
                <MapPin className="h-3 w-3 text-accent-ink" strokeWidth={2.2} />
                <span className="max-w-[104px] truncate">{areaLabel}</span>
              </span>
            )}
            <span className="min-w-0 truncate text-[12.5px] font-medium text-ink3">
              {searchT('placeholder')}
            </span>
          </button>
        )}
        <div className="absolute right-3 top-3 z-20 flex items-center gap-1.5">
          <MarkerIconSwitch compact />
          {showSearch && <AuthControl variant="mobile" />}
        </div>
      </>
    );
  }

  const consumeSuppressedClick = (): boolean => {
    if (performance.now() < suppressClickUntilRef.current) {
      suppressClickUntilRef.current = 0;
      return true;
    }
    return false;
  };

  const releaseCapture = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const startDrag = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = beginVerticalDrag(
      event.pointerId,
      event.clientY,
      performance.now(),
    );
    setDragging(true);
  };

  const moveDrag = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    const { state, deltaY } = updateVerticalDrag(
      session,
      event.clientY,
      performance.now(),
    );
    dragRef.current = state;

    const clamped = collapsed
      ? Math.max(-6, Math.min(56, deltaY))
      : Math.max(-64, Math.min(14, deltaY));
    setDragY(clamped);
  };

  const endDrag = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    releaseCapture(event);
    const now = performance.now();
    const result = finishVerticalDrag(session, event.clientY, now);
    if (result.moved) {
      suppressClickUntilRef.current = now + SUPPRESS_CLICK_WINDOW_MS;
      setCollapsed(
        resolveTopBarCollapsedAfterDrag({
          collapsed,
          deltaY: result.deltaY,
          velocityY: result.velocityY,
        }),
      );
    }
    dragRef.current = null;
    setDragging(false);
    setDragY(0);
  };

  // OS 제스처 가로채기 등으로 pointercancel이 오면 상태를 바꾸거나 다음 탭을 삼키지 않고 드래그만 취소한다.
  const cancelDrag = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    releaseCapture(event);
    dragRef.current = null;
    setDragging(false);
    setDragY(0);
  };

  const handleToggleClick = (targetCollapsed: boolean) => {
    if (consumeSuppressedClick()) return;
    setCollapsed(targetCollapsed);
  };

  if (!showSearch) {
    return (
      <div className="absolute left-3 top-3 z-20 flex items-center gap-2">
        <MarkerIconSwitch compact />
      </div>
    );
  }

  const expandedTransform = collapsed
    ? 'translateY(-84px)'
    : `translateY(${dragging ? dragY : 0}px)`;
  const collapsedTransform = collapsed
    ? `translateY(${dragging ? Math.max(0, dragY) : 0}px)`
    : 'translateY(-44px)';

  return (
    <>
      <div
        data-testid="adaptive-top-bar"
        data-collapsed={collapsed ? 'true' : 'false'}
        inert={collapsed || undefined}
        aria-hidden={collapsed || undefined}
        style={{ transform: expandedTransform }}
        className={cn(
          'absolute left-3 right-3 top-3 z-20 flex flex-col items-start',
          !dragging && 'transition-[transform,opacity] duration-200 ease-out',
          collapsed ? 'pointer-events-none opacity-0' : 'opacity-100',
        )}
      >
        <div className="flex w-full items-center gap-1.5 sm:gap-2">
          <div className="relative min-w-0 flex-1">
            <button
              type="button"
              onClick={() => {
                if (consumeSuppressedClick()) return;
                openSearch();
              }}
              onPointerDown={startDrag}
              onPointerMove={moveDrag}
              onPointerUp={endDrag}
              onPointerCancel={cancelDrag}
              className={cn(
                'flex h-11 w-full touch-none items-center gap-2 rounded-full border border-line2 bg-card px-3.5 text-left',
                'shadow-[0_2px_10px_rgba(0,0,0,0.10)] transition-colors hover:border-ink3',
              )}
            >
              <Search className="h-[15px] w-[15px] shrink-0 text-ink2" strokeWidth={2.2} />
              {areaLabel ? (
                <span className="flex min-w-0 items-center gap-1 truncate">
                  <span className="truncate text-[12.5px] font-bold text-foreground">
                    {areaLabel}
                  </span>
                  <span className="shrink-0 text-[11.5px] font-medium text-ink3">
                    · {listT('compactSearchHint')}
                  </span>
                </span>
              ) : (
                <span className="min-w-0 truncate text-[13px] font-medium text-ink3">
                  {searchT('placeholder')}
                </span>
              )}
            </button>

            <button
              type="button"
              aria-label={nav('collapseTopBar')}
              onClick={() => handleToggleClick(true)}
              onPointerDown={startDrag}
              onPointerMove={moveDrag}
              onPointerUp={endDrag}
              onPointerCancel={cancelDrag}
              className={cn(
                'absolute left-1/2 top-[43px] flex h-[14px] w-[56px] -translate-x-1/2 touch-none items-center justify-center',
                'rounded-b-[8px] border-x border-b border-line bg-card shadow-[0_2px_6px_rgba(0,0,0,0.08)]',
                'after:absolute after:-inset-x-2 after:-bottom-2.5 after:top-0',
              )}
            >
              <span className="h-[3px] w-6 rounded-full bg-line2" />
            </button>
          </div>

          <MarkerIconSwitch compact />
          <AuthControl variant="mobile" />
        </div>
      </div>

      <div
        data-testid="adaptive-top-bar-collapsed"
        inert={!collapsed || undefined}
        aria-hidden={!collapsed || undefined}
        style={{ transform: collapsedTransform }}
        className={cn(
          'pointer-events-none absolute inset-x-0 top-0 z-20 flex items-start justify-center px-3',
          !dragging && 'transition-[transform,opacity] duration-200 ease-out',
          collapsed ? 'opacity-100' : 'opacity-0',
        )}
      >
        <button
          type="button"
          aria-label={nav('expandTopBar')}
          onClick={() => handleToggleClick(false)}
          onPointerDown={startDrag}
          onPointerMove={moveDrag}
          onPointerUp={endDrag}
          onPointerCancel={cancelDrag}
          className={cn(
            'inline-flex h-[32px] max-w-[216px] touch-none items-center gap-1.5 rounded-b-2xl border-x border-b border-line2 bg-card px-3.5',
            'shadow-[0_2px_10px_rgba(0,0,0,0.12)] transition-colors hover:bg-bg2',
            collapsed ? 'pointer-events-auto' : 'pointer-events-none',
          )}
        >
          <Search className="h-3.5 w-3.5 shrink-0 text-accent-ink" strokeWidth={2.3} />
          <span className="truncate text-[12px] font-bold text-foreground">
            {areaLabel ?? listT('compactSearchHint')}
          </span>
          <ChevronDown className="h-3.5 w-3.5 shrink-0 text-ink3" strokeWidth={2.4} />
        </button>
      </div>
    </>
  );
}
