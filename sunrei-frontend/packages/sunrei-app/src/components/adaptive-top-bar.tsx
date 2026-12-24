'use client';

import { useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import { useTranslations } from 'next-intl';
import { ChevronDown, MapPin, Search } from 'lucide-react';
import { resolveTopBarCollapsedAfterDrag } from '@/domain/layout';
import { AuthControl } from '@/components/auth';
import { MarkerIconSwitch, useAreaLabel } from '@/components/map-chrome';
import { useUiStore } from '@/stores/ui-store';
import { cn } from '@/lib/utils';

type DragSession = {
  pointerId: number;
  startY: number;
  lastY: number;
  lastTime: number;
  velocityY: number;
  moved: boolean;
};

/**
 * 모바일(<720px)과 Fold 펼침 패널 접힘 상태에서 쓰는 1줄 유동 상단 바다.
 * 검색·지역·마커 전환·계정을 한 줄(44px)로 묶고, 지도 드래그나 위아래 스와이프로
 * 화면 상단 30px 풀탭으로 접었다 펼칠 수 있다.
 */
export function AdaptiveTopBar({
  variant,
  leadingSlot,
  collapsedLeadingSlot,
  showSearch = true,
}: {
  variant: 'mobile' | 'fold';
  leadingSlot?: ReactNode;
  collapsedLeadingSlot?: ReactNode;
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
  const dragRef = useRef<DragSession | null>(null);
  const suppressClickRef = useRef(false);

  const startDrag = (event: ReactPointerEvent<HTMLElement>) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      lastY: event.clientY,
      lastTime: performance.now(),
      velocityY: 0,
      moved: false,
    };
    setDragging(true);
  };

  const moveDrag = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    const now = performance.now();
    const dt = Math.max(1, now - session.lastTime);
    const dy = event.clientY - session.startY;
    session.velocityY = (event.clientY - session.lastY) / dt;
    session.lastY = event.clientY;
    session.lastTime = now;
    if (Math.abs(dy) >= 6) session.moved = true;

    // 접힘 방향과 펼침 방향 모두 손가락을 따라 부드럽게 이동하되 과도한 오버스클로를 제한한다.
    const clamped = collapsed
      ? Math.max(-6, Math.min(56, dy))
      : Math.max(-64, Math.min(14, dy));
    setDragY(clamped);
  };

  const endDrag = (event: ReactPointerEvent<HTMLElement>) => {
    const session = dragRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    const deltaY = event.clientY - session.startY;
    if (session.moved) {
      suppressClickRef.current = true;
      const next = resolveTopBarCollapsedAfterDrag({
        collapsed,
        deltaY,
        velocityY: session.velocityY,
      });
      setCollapsed(next);
    }
    dragRef.current = null;
    setDragging(false);
    setDragY(0);
  };

  const handleToggleClick = (targetCollapsed: boolean) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    setCollapsed(targetCollapsed);
  };

  // 미리보기 모드에서는 검색 바를 감추고 마커 전환만 상단 좌측에 간결히 남긴다.
  if (!showSearch) {
    return (
      <div className="absolute left-3 top-3 z-20 flex items-center gap-2">
        {leadingSlot}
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
      {/* 펼침 상태: 1줄(44px) 통합 상단 바 + 아래쪽 스와이프 핸들 */}
      <div
        data-testid="adaptive-top-bar"
        data-collapsed={collapsed ? 'true' : 'false'}
        style={{ transform: expandedTransform }}
        className={cn(
          'absolute left-3 right-3 top-3 z-20 flex flex-col items-start',
          !dragging && 'transition-[transform,opacity] duration-200 ease-out',
          collapsed ? 'pointer-events-none opacity-0' : 'opacity-100',
        )}
      >
        <div className="flex w-full items-center gap-1.5 sm:gap-2">
          {leadingSlot}

          <div className="relative min-w-0 flex-1">
            <button
              type="button"
              onClick={() => {
                if (suppressClickRef.current) {
                  suppressClickRef.current = false;
                  return;
                }
                openSearch();
              }}
              onPointerDown={startDrag}
              onPointerMove={moveDrag}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
              className={cn(
                'flex h-11 w-full touch-none items-center gap-2 rounded-full border border-line2 bg-card px-3.5 text-left',
                'shadow-[0_2px_10px_rgba(0,0,0,0.10)] transition-colors hover:border-ink3',
              )}
            >
              <Search className="h-[15px] w-[15px] shrink-0 text-ink2" strokeWidth={2.2} />
              {variant === 'fold' ? (
                <>
                  {areaLabel && (
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-bg2 px-2 py-0.5 text-[11px] font-bold text-foreground">
                      <MapPin className="h-3 w-3 text-accent-ink" strokeWidth={2.2} />
                      <span className="max-w-[140px] truncate">{areaLabel}</span>
                    </span>
                  )}
                  <span className="min-w-0 truncate text-[12.5px] font-medium text-ink3">
                    {searchT('placeholder')}
                  </span>
                </>
              ) : areaLabel ? (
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

            {/* 검색 필 하단 중앙에 붙는 접기 스와이프 핸들 */}
            <button
              type="button"
              aria-label={nav('collapseTopBar')}
              onClick={() => handleToggleClick(true)}
              onPointerDown={startDrag}
              onPointerMove={moveDrag}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
              className={cn(
                'absolute left-1/2 top-[43px] flex h-[14px] w-[56px] -translate-x-1/2 touch-none items-center justify-center',
                'rounded-b-[8px] border-x border-b border-line bg-card shadow-[0_2px_6px_rgba(0,0,0,0.08)]',
              )}
            >
              <span className="h-[3px] w-6 rounded-full bg-line2" />
            </button>
          </div>

          <MarkerIconSwitch compact />
          <AuthControl variant="mobile" />
        </div>
      </div>

      {/* 접힘 상태: 상단 가장자리에 붙는 30px 미니 풀탭 (탭하거나 아래로 당겨 복원) */}
      <div
        data-testid="adaptive-top-bar-collapsed"
        style={{ transform: collapsedTransform }}
        className={cn(
          'pointer-events-none absolute inset-x-0 top-0 z-20 flex items-start justify-center px-3',
          !dragging && 'transition-[transform,opacity] duration-200 ease-out',
          collapsed ? 'opacity-100' : 'opacity-0',
        )}
      >
        {collapsedLeadingSlot && (
          <div className={cn('absolute left-3 top-2', collapsed && 'pointer-events-auto')}>
            {collapsedLeadingSlot}
          </div>
        )}
        <button
          type="button"
          aria-label={nav('expandTopBar')}
          onClick={() => handleToggleClick(false)}
          onPointerDown={startDrag}
          onPointerMove={moveDrag}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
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
