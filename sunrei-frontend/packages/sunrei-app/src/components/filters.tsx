'use client';

import { useLocale, useTranslations } from 'next-intl';
import { X } from 'lucide-react';
import { useUiStore } from '@/stores/ui-store';
import { useFilterStore } from '@/stores/filter-store';
import { useTags } from '@/hooks/use-discovery';
import { useTagLabel } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import { navigateBack } from '@/lib/navigation-history';
import { resolveOverlayPlacement } from '@/domain/layout';
import { dimmedPlaceIds } from '@/domain/map';
import { SheetModal } from '@/components/wf';
import type { PlaceCardDTO } from '@/dto';

export function FiltersPanel({ places }: { places: PlaceCardDTO[] }) {
  const t = useTranslations('tags');
  const nav = useTranslations('nav');
  const tagLabel = useTagLabel();
  const locale = useLocale();
  const open = useUiStore((s) => s.overlay === 'filters');
  const setOverlay = useUiStore((s) => s.setOverlay);
  const placement = useUiStore((s) => resolveOverlayPlacement(s.layoutMode));
  const isSheet = placement !== 'center';
  const { data: tags = [] } = useTags();
  const activeTagIds = useFilterStore((s) => s.activeTagIds);
  const toggleTag = useFilterStore((s) => s.toggleTag);
  const clear = useFilterStore((s) => s.clear);

  const close = () => navigateBack(() => setOverlay(null));
  const matched = places.length - dimmedPlaceIds(places, activeTagIds).size;

  return (
    <SheetModal
      open={open}
      placement={placement}
      label={t('title')}
      onClose={close}
      backdropClassName={cn(
        'absolute z-40',
        placement === 'bottom-left' ? 'bg-black/15' : 'bg-black/30',
      )}
      panelClassName={
        placement === 'center'
          ? 'w-[440px] max-w-[92vw] rounded-2xl shadow-[0_12px_40px_rgba(0,0,0,0.18)]'
          : undefined
      }
    >
      <div className={cn('flex max-h-[80vh] flex-col', isSheet ? 'px-[18px] pb-[22px] pt-1' : 'p-[22px]')}>
        <div className="flex items-center">
          <span className="text-[16px] font-extrabold">{t('title')}</span>
          <button onClick={close} aria-label={nav('close')} className="ml-auto text-ink2 hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="mt-4 flex-1 overflow-auto">
          {tags.length === 0 ? (
            <p className="py-6 text-center text-sm text-ink3">—</p>
          ) : (
            <div className="flex flex-wrap gap-[7px]">
              {tags.map((tag) => {
                const on = activeTagIds.includes(tag.id);
                return (
                  <button
                    key={tag.id}
                    onClick={() => toggleTag(tag.id)}
                    className={cn(
                      'rounded-xl border px-[13px] py-1.5 text-left transition-colors',
                      on
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'bg-card border-line hover:bg-accent-soft',
                    )}
                  >
                    <span className="block text-[13px] font-semibold leading-tight">
                      {tagLabel(tag)}
                    </span>
                    {/* 영어 라벨은 한국어 화면에서만 덧붙인다. 영어 화면에서는 첫 줄과 같은 말이다. */}
                    {locale === 'ko' && tag.labelEn && tag.labelEn !== tag.labelKo && (
                      <span className={cn('block text-[10px]', on ? 'text-primary-foreground/80' : 'text-ink3')}>
                        {tag.labelEn}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <div className="mt-5 flex gap-2">
          <button
            onClick={clear}
            disabled={activeTagIds.length === 0}
            className="h-[42px] rounded-full border border-line2 bg-card px-[18px] text-[13.5px] font-extrabold text-foreground disabled:opacity-40"
          >
            {t('reset')}
          </button>
          <button
            onClick={close}
            className="h-[42px] flex-1 rounded-full bg-primary px-[18px] text-[13.5px] font-extrabold text-primary-foreground shadow-[0_4px_12px_oklch(0.66_0.13_264/0.3)]"
          >
            {t('showPlaces', { count: matched })}
          </button>
        </div>
      </div>
    </SheetModal>
  );
}
