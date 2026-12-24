'use client';

import { useTranslations } from 'next-intl';
import { ChevronLeft, PanelLeftClose } from 'lucide-react';
import { TagChipRail } from '@/components/panels';
import { SourceRail, SectionLabel } from '@/components/desktop/SourceRail';
import { SearchPill } from '@/components/wf';
import { BrandMark } from '@/components/wf/BrandMark';
import { useUiStore } from '@/stores/ui-store';
import { cn } from '@/lib/utils';
import type { ReactNode } from 'react';

/**
 * Galaxy Z Fold 8 펼침(4:3, 720px~1023px)용 접이식 좌측 플로팅 패널이다.
 * 짧은 세로 화면에서 하단 시트 대신 좌측 304px 영역을 차지하고, 접으면 지도 전체를 노출한다.
 */
export function FoldPanel({
  detailPanel,
  channelPanel,
  listBody,
  count,
  showingPrevious,
}: {
  detailPanel: ReactNode | null;
  channelPanel: ReactNode | null;
  listBody: ReactNode;
  count: number;
  showingPrevious: boolean;
}) {
  const t = useTranslations('list');
  const nav = useTranslations('nav');
  const search = useTranslations('search');
  const openSearch = useUiStore((s) => s.openSearch);
  const foldPanelOpen = useUiStore((s) => s.foldPanelOpen);
  const setFoldPanelOpen = useUiStore((s) => s.setFoldPanelOpen);

  const hasSubPanel = Boolean(detailPanel || channelPanel);

  return (
    <aside
      data-testid="fold-floating-panel"
      data-open={foldPanelOpen ? 'true' : 'false'}
      className={cn(
        'absolute bottom-3 left-3 top-3 z-20 flex w-[304px] flex-col rounded-2xl border border-line2 bg-card',
        'shadow-[0_8px_28px_rgba(26,24,22,0.14)] transition-transform duration-200 ease-out',
        foldPanelOpen ? 'translate-x-0' : '-translate-x-[332px] pointer-events-none',
      )}
    >
      {/* 우측 중앙 가장자리 탭으로 어느 패널을 보고 있든 한 번에 접는다. */}
      <button
        type="button"
        onClick={() => setFoldPanelOpen(false)}
        aria-label={nav('collapsePanel')}
        className={cn(
          'absolute -right-4 top-1/2 z-10 flex h-12 w-4 -translate-y-1/2 items-center justify-center',
          'rounded-r-[10px] border-y border-r border-line2 bg-card text-ink2 shadow-[2px_2px_8px_rgba(26,24,22,0.10)] hover:bg-bg2',
          !foldPanelOpen && 'hidden',
        )}
      >
        <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2.4} />
      </button>

      {hasSubPanel ? (
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl">
          <button
            type="button"
            onClick={() => setFoldPanelOpen(false)}
            aria-label={nav('collapsePanel')}
            className="absolute right-3 top-2 z-10 inline-flex h-7 items-center gap-1 rounded-lg border border-line2 bg-bg2 px-2 text-[11px] font-bold text-ink2 hover:bg-line"
          >
            <PanelLeftClose className="h-3.5 w-3.5" strokeWidth={2} />
            {nav('collapsePanel')}
          </button>
          {detailPanel ?? channelPanel}
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl">
          <div className="border-b border-line px-3 pb-3 pt-3">
            <div className="mb-2.5 flex items-center gap-2">
              <BrandMark className="h-[20px] w-[24px]" />
              <span className="mr-auto text-[14.5px] font-extrabold tracking-tight text-foreground">
                Sunrei
              </span>
              <button
                type="button"
                onClick={() => setFoldPanelOpen(false)}
                className="inline-flex h-7 items-center gap-1 rounded-lg border border-line2 bg-bg2 px-2 text-[11px] font-bold text-ink2 hover:bg-line"
              >
                <PanelLeftClose className="h-3.5 w-3.5" strokeWidth={2} />
                {nav('collapsePanel')}
              </button>
            </div>
            <SearchPill
              placeholder={search('placeholder')}
              onClick={openSearch}
              className="h-9 w-full px-3"
            />
          </div>
          <SourceRail />
          <TagChipRail />
          <div className="px-4 pt-3">
            <SectionLabel count={count} sub={showingPrevious ? t('showPrevious') : t('nearestFirst')}>
              {t('places')}
            </SectionLabel>
          </div>
          {listBody}
        </div>
      )}
    </aside>
  );
}
