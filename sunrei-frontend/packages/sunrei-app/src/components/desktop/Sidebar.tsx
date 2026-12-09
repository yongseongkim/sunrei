'use client';

import { useTranslations } from 'next-intl';
import { TagChipRail } from '@/components/panels';
import { AuthControl } from '@/components/auth';
import { SourceRail, SectionLabel } from '@/components/desktop/SourceRail';
import { SearchPill } from '@/components/wf';
import { useUiStore } from '@/stores/ui-store';
import type { ReactNode } from 'react';

export function Sidebar({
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
  const search = useTranslations('search');
  const openSearch = useUiStore((s) => s.openSearch);
  return (
    <aside className="relative z-10 flex w-[408px] shrink-0 flex-col border-r border-line bg-card">
      <div className="border-b border-line px-4 pb-[14px] pt-[18px]">
        <div className="mb-[13px] flex items-center gap-2">
          <svg
            viewBox="0 0 108 108"
            aria-hidden="true"
            className="h-6 w-6 shrink-0 rounded-md border border-line/80 bg-white"
          >
            <defs>
              <linearGradient id="sidebar-sunrei-p1" x1="18" y1="24" x2="40" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#5B8FF9" />
                <stop offset="100%" stopColor="#6B80EC" />
              </linearGradient>
              <linearGradient id="sidebar-sunrei-p2" x1="43" y1="24" x2="65" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#6E82EC" />
                <stop offset="100%" stopColor="#8474E2" />
              </linearGradient>
              <linearGradient id="sidebar-sunrei-p3" x1="68" y1="24" x2="90" y2="82" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#8575E2" />
                <stop offset="100%" stopColor="#9A6CD9" />
              </linearGradient>
              <mask id="sidebar-sunrei-cut">
                <rect width="108" height="108" fill="#FFFFFF" />
                <path
                  fill="#000000"
                  d="M25.8 55.2 C24.7 54.6 23.4 55.4 23.4 56.6 L23.4 68.4 C23.4 69.6 24.7 70.4 25.8 69.8 L35.4 63.9 C36.5 63.2 36.5 61.8 35.4 61.1 Z"
                />
                <rect x="47.2" y="45.7" width="13.6" height="13.6" rx="3.8" fill="#000000" />
                <circle cx="54.0" cy="52.5" r="3.1" fill="#FFFFFF" />
                <circle cx="57.7" cy="48.8" r="1.0" fill="#FFFFFF" />
                <path
                  fill="#000000"
                  d="M79.1 35.0 Q80.3 43.3 88.1 44.5 Q80.3 45.7 79.1 54.0 Q77.9 45.7 70.1 44.5 Q77.9 43.3 79.1 35.0 Z"
                />
              </mask>
            </defs>
            <g mask="url(#sidebar-sunrei-cut)">
              <path
                fill="url(#sidebar-sunrei-p1)"
                d="M18.0 33.2 C18.0 30.6 19.8 28.4 22.3 27.8 L37.0 24.4 C38.5 24.0 39.8 25.1 39.8 26.7 L39.8 75.3 C39.8 76.5 39.0 77.5 37.8 77.8 L22.3 81.4 C19.8 82.0 18.0 80.1 18.0 77.5 Z"
              />
              <path
                fill="url(#sidebar-sunrei-p2)"
                d="M43.1 26.7 C43.1 25.3 44.4 24.3 45.8 24.6 L62.9 28.1 C64.1 28.4 64.9 29.4 64.9 30.6 L64.9 79.0 C64.9 80.4 63.6 81.4 62.2 81.1 L45.1 77.6 C43.9 77.3 43.1 76.3 43.1 75.1 Z"
              />
              <path
                fill="url(#sidebar-sunrei-p3)"
                d="M68.2 30.6 C68.2 29.4 69.0 28.4 70.2 28.1 L85.7 24.4 C88.2 23.8 90.0 25.7 90.0 28.3 L90.0 74.7 C90.0 77.3 88.2 79.5 85.7 80.1 L70.9 83.6 C69.4 84.0 68.2 82.8 68.2 81.3 Z"
              />
            </g>
          </svg>
          <span className="mr-auto text-base font-extrabold tracking-tight">Sunrei</span>
          <AuthControl />
        </div>
        <SearchPill
          placeholder={search('placeholder')}
          onClick={openSearch}
          className="w-full"
        />
      </div>
      {detailPanel ?? channelPanel ?? (
        <>
          <SourceRail />
          <TagChipRail />
          <div className="px-4 pt-[15px]">
            <SectionLabel count={count} sub={showingPrevious ? t('showPrevious') : t('nearestFirst')}>
              {t('places')}
            </SectionLabel>
          </div>
          {listBody}
        </>
      )}
    </aside>
  );
}
