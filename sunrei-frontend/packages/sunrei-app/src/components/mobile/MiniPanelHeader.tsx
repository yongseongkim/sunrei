'use client';

import { useTranslations } from 'next-intl';
import { ChevronLeft, ChevronUp, Navigation } from 'lucide-react';
import { formatDistance, groupSpotsByPlace, type ActivePanel } from '@/domain/map';
import { navigateBack } from '@/lib/navigation-history';
import { usePlaceDetail, useSourceDetail, useSunreiDetail } from '@/hooks/use-map';
import { useTagLabel } from '@/lib/i18n';
import { useMapStore } from '@/stores/map-store';
import { useUiStore } from '@/stores/ui-store';
import { Avatar, sourceAvatarUrl } from '@/components/wf';
import { ClosedChip } from '@/components/place-card';

function distanceMeters(
  a: { lat: number; lng: number },
  b: { lat: number; lng: number },
): number {
  const R = 6371000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

/**
 * 모바일(<720px)에서 장소 상세·채널·시리즈 미리보기를 peek(98px)으로 접었을 때 보여 주는 미니 요약 바다.
 * 지도의 핀 맥락을 유지하면서 뒤로 가기·길찾기·상세 펼치기를 한 번에 수행할 수 있다.
 */
export function MiniPanelHeader({ panel }: { panel: ActivePanel }) {
  if (panel.kind === 'place-detail') {
    return <MiniPlaceBar placeId={panel.placeId} />;
  }
  if (panel.kind === 'source-channel') {
    return <MiniSourceBar sourceId={panel.sourceId} />;
  }
  if (panel.kind === 'video-preview') {
    return <MiniPreviewBar sunreiId={panel.sunreiId} />;
  }
  return null;
}

function MiniPlaceBar({ placeId }: { placeId: string }) {
  const t = useTranslations('detail');
  const listT = useTranslations('list');
  const nav = useTranslations('nav');
  const typeT = useTranslations('sourceType');
  const tagLabel = useTagLabel();
  const mapCenter = useMapStore((s) => s.mapCenter);
  const setActivePlace = useUiStore((s) => s.setActivePlace);
  const setMobileSnap = useUiStore((s) => s.setMobileSnap);
  const { data } = usePlaceDetail(placeId);

  const place = data?.place;
  const mentions = data?.mentions ?? [];
  const firstTag = mentions.flatMap((m) => m.tags)[0];
  const dist =
    place && mapCenter
      ? distanceMeters(mapCenter, { lat: place.latitude, lng: place.longitude })
      : null;

  const firstSource = mentions[0]?.source;
  const extraSources = Math.max(
    0,
    new Set(mentions.map((m) => m.source.id)).size - 1,
  );
  const sourceSummary = firstSource
    ? [
        `${firstSource.name} · ${typeT(firstSource.type)}`,
        extraSources > 0
          ? listT('andOtherSources', { count: extraSources })
          : null,
      ]
        .filter(Boolean)
        .join(' ')
    : place?.address ?? '';

  const mapsDir = place
    ? `https://www.google.com/maps/dir/?api=1&destination=${place.latitude},${place.longitude}${
        place.googleMapsId ? `&destination_place_id=${place.googleMapsId}` : ''
      }`
    : null;

  return (
    <div className="flex flex-1 flex-col justify-center gap-1.5 px-3.5 pb-2">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => navigateBack(() => setActivePlace(null))}
          aria-label={nav('back')}
          className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-primary bg-accent-soft text-accent-ink"
        >
          <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2.5} />
        </button>

        <button
          type="button"
          onClick={() => setMobileSnap('half')}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
        >
          <span className="truncate text-[15px] font-extrabold text-foreground">
            {place?.name ?? t('loadingPlace')}
          </span>
          {place?.isClosed && <ClosedChip label={t('closed')} />}
          {firstTag && !place?.isClosed && (
            <span className="shrink-0 rounded-full bg-bg2 px-2 py-0.5 text-[10.5px] font-bold text-ink2">
              {tagLabel(firstTag)}
            </span>
          )}
          {dist != null && (
            <span className="shrink-0 text-[11.5px] font-extrabold text-accent-ink">
              {formatDistance(dist)}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setMobileSnap('half')}
          className="inline-flex h-[26px] shrink-0 items-center gap-0.5 rounded-full border border-primary bg-accent-soft px-2.5 text-[11.5px] font-extrabold text-accent-ink"
        >
          {t('showDetail')}
          <ChevronUp className="h-3 w-3" strokeWidth={2.5} />
        </button>
      </div>

      <div className="flex items-center justify-between gap-2 pl-0.5">
        <span className="min-w-0 truncate text-[11.5px] font-medium text-ink2">
          {sourceSummary}
        </span>
        {mapsDir && (
          <a
            href={mapsDir}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-[26px] shrink-0 items-center gap-1 rounded-lg bg-primary px-2.5 text-[11px] font-extrabold text-primary-foreground"
          >
            <Navigation className="h-3 w-3" />
            {t('directions')}
          </a>
        )}
      </div>
    </div>
  );
}

function MiniSourceBar({ sourceId }: { sourceId: string }) {
  const nav = useTranslations('nav');
  const td = useTranslations('detail');
  const typeT = useTranslations('sourceType');
  const clearSources = useMapStore((s) => s.clearSources);
  const sourceFromSearch = useUiStore((s) => s.sourceFromSearch);
  const setSourceFromSearch = useUiStore((s) => s.setSourceFromSearch);
  const setSearchOpen = useUiStore((s) => s.setSearchOpen);
  const setMobileSnap = useUiStore((s) => s.setMobileSnap);
  const { data } = useSourceDetail(sourceId);

  const source = data?.source;
  const back = () => {
    clearSources();
    if (sourceFromSearch) setSearchOpen(true);
    setSourceFromSearch(false);
  };

  return (
    <div className="flex flex-1 items-center gap-2.5 px-3.5 pb-2">
      <button
        type="button"
        onClick={() => navigateBack(back)}
        aria-label={nav('back')}
        className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-primary bg-accent-soft text-accent-ink"
      >
        <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2.5} />
      </button>
      {source && (
        <Avatar label={source.name} src={sourceAvatarUrl(source, 30)} size={30} />
      )}
      <button
        type="button"
        onClick={() => setMobileSnap('half')}
        className="min-w-0 flex-1 text-left"
      >
        <div className="truncate text-[14.5px] font-extrabold text-foreground">
          {source?.name ?? '…'}
        </div>
        {source && (
          <div className="truncate text-[11.5px] font-medium text-ink2">
            {typeT(source.type)}
            {source.placeCount != null &&
              ` · ${td('spotCount', { count: source.placeCount })}`}
          </div>
        )}
      </button>
      <button
        type="button"
        onClick={() => setMobileSnap('half')}
        className="inline-flex h-[28px] shrink-0 items-center gap-0.5 rounded-full border border-primary bg-accent-soft px-2.5 text-[11.5px] font-extrabold text-accent-ink"
      >
        {td('showDetail')}
        <ChevronUp className="h-3 w-3" strokeWidth={2.5} />
      </button>
    </div>
  );
}

function MiniPreviewBar({ sunreiId }: { sunreiId: string }) {
  const nav = useTranslations('nav');
  const td = useTranslations('detail');
  const listT = useTranslations('list');
  const exit = useUiStore((s) => s.exitVideoPreview);
  const setMobileSnap = useUiStore((s) => s.setMobileSnap);
  const { data } = useSunreiDetail(sunreiId);

  const sunrei = data?.sunrei;
  const count = sunrei ? groupSpotsByPlace(sunrei).length : 0;

  return (
    <div className="flex flex-1 items-center gap-2.5 px-3.5 pb-2">
      <button
        type="button"
        onClick={() => navigateBack(exit)}
        aria-label={nav('back')}
        className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-primary bg-accent-soft text-accent-ink"
      >
        <ChevronLeft className="h-3.5 w-3.5" strokeWidth={2.5} />
      </button>
      {sunrei && (
        <Avatar
          label={sunrei.source.name}
          src={sourceAvatarUrl(sunrei.source, 30)}
          size={30}
        />
      )}
      <button
        type="button"
        onClick={() => setMobileSnap('half')}
        className="min-w-0 flex-1 text-left"
      >
        <div className="truncate text-[14px] font-extrabold text-foreground">
          {sunrei?.title ?? '…'}
        </div>
        {sunrei && (
          <div className="truncate text-[11.5px] font-bold text-accent-ink">
            {sunrei.source.name} · {td('spotCount', { count })}
          </div>
        )}
      </button>
      <button
        type="button"
        onClick={() => setMobileSnap('half')}
        className="inline-flex h-[28px] shrink-0 items-center gap-0.5 rounded-full border border-primary bg-accent-soft px-2.5 text-[11.5px] font-extrabold text-accent-ink"
      >
        {listT('viewList')}
        <ChevronUp className="h-3 w-3" strokeWidth={2.5} />
      </button>
    </div>
  );
}
