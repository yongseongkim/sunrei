'use client';

import { useTranslations } from 'next-intl';
import { Camera, ChevronLeft, ExternalLink, Loader2, MapPin, Navigation, Play, Search, Star, X } from 'lucide-react';
import { StreetViewWindow } from '@/components/street-view';
import { Avatar, fittedImageUrl, sourceAvatarUrl } from '@/components/wf';
import { cn } from '@/lib/utils';
import {
  buildMentionMediaList,
  LINK_LABEL_KEY,
  type MentionMediaItem,
  type MentionMediaThumbnail,
} from '@/lib/place-detail';
import { navigateBack } from '@/lib/navigation-history';
import { useMapStore } from '@/stores/map-store';
import { useUiStore } from '@/stores/ui-store';
import { useFilterStore } from '@/stores/filter-store';
import { usePlaceDetail, useSunreiDetail } from '@/hooks/use-map';
import { useSearch, useTags } from '@/hooks/use-discovery';
import {
  useGooglePlaceAutocomplete,
  useGooglePlaceDetails,
  resolveGooglePlace,
  type GooglePlaceInfo,
} from '@/hooks/use-google-places';
import { useTagLabel } from '@/lib/i18n';
import {
  distanceMeters,
  formatDistance,
  googleMapsDirectionsUrl,
  googleMapsSearchUrl,
  groupSpotsByPlace,
} from '@/domain/map';
import { ClosedChip, PlaceCard } from './place-card';
import type { PlaceMentionDTO, SourceType, SunreiSpotDTO } from '@/dto';
import { useEffect, useState } from 'react';
import { isAxiosError } from 'axios';

/** 장소 상세, 채널, 미리보기 패널 위쪽의 뒤로 버튼이다. */
export function BackPill({
  onClick,
  leavePlace = false,
  children,
}: {
  onClick: () => void;
  leavePlace?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={() => navigateBack(onClick, leavePlace ? { leavePlace: true } : undefined)}
      className="mb-3 inline-flex min-w-0 max-w-full items-center gap-1 rounded-full border border-primary bg-accent-soft py-[7px] pl-2 pr-3 text-[12.5px] font-extrabold text-accent-ink"
    >
      <ChevronLeft className="h-3.5 w-3.5 shrink-0" strokeWidth={2.4} />
      <span className="truncate">{children}</span>
    </button>
  );
}

/**
 * 지도를 아직 안 부른 영역으로 옮겼을 때 그 영역을 불러오는 버튼이다.
 * 모바일은 유동 상단 바 아래에, Fold는 우측 Focus Area 중앙(로드뷰 표시 중에는 상단 크롬 아래)에,
 * 데스크톱은 가시 지도 하단 가운데에 둔다.
 */
export function SearchNearbyButton({
  isFetching,
  hidden,
  avoidBottomOverlay = false,
}: {
  isFetching: boolean;
  hidden?: boolean;
  avoidBottomOverlay?: boolean;
}) {
  const t = useTranslations('list');
  const pendingArea = useMapStore((s) => s.pendingArea);
  const commit = useMapStore((s) => s.commitSearchArea);
  const mode = useMapStore((s) => s.mode);
  const videoPreview = useUiStore((s) => s.videoPreview);
  const layoutMode = useUiStore((s) => s.layoutMode);
  const topBarCollapsed = useUiStore((s) => s.topBarCollapsed);
  // source 모드와 미리보기는 화면 영역과 관계없이 장소를 보여 주므로 버튼을 띄우지 않는다.
  if (mode !== 'nearby' || videoPreview || hidden) return null;

  const finding = isFetching && !pendingArea;
  if (!pendingArea && !finding) return null;

  const positionClass =
    layoutMode === 'mobile'
      ? cn(
          'left-1/2 -translate-x-1/2 transition-[top] duration-200 ease-out',
          topBarCollapsed ? 'top-[42px]' : 'top-[74px]',
        )
      : layoutMode === 'fold'
        ? cn(
            'left-[calc(50%+166px)] -translate-x-1/2',
            avoidBottomOverlay ? 'top-16' : 'bottom-6',
          )
        : 'bottom-7 left-1/2 -translate-x-1/2';

  return (
    <div className={cn('absolute z-20', positionClass)}>
      <button
        onClick={commit}
        disabled={finding}
        className="inline-flex items-center gap-2 whitespace-nowrap rounded-full bg-primary px-4 py-2 text-[12.5px] font-extrabold text-primary-foreground shadow-[0_4px_12px_oklch(0.66_0.13_264/0.3)] disabled:opacity-90"
      >
        {finding ? (
          <>
            <Loader2 className="h-[13px] w-[13px] animate-spin" /> {t('finding')}
          </>
        ) : (
          <>
            <Search className="h-[13px] w-[13px]" strokeWidth={2.4} /> {t('searchNearby')}
          </>
        )}
      </button>
    </div>
  );
}

export function TagChipRail() {
  const t = useTranslations('nav');
  const tagLabel = useTagLabel();
  const { data: tags = [] } = useTags();
  const activeTagIds = useFilterStore((s) => s.activeTagIds);
  const toggleTag = useFilterStore((s) => s.toggleTag);
  const setOverlay = useUiStore((s) => s.setOverlay);
  if (tags.length === 0) return null;
  return (
    <div className="flex items-center gap-1.5 overflow-x-auto px-4 pt-3">
      <button
        onClick={() => setOverlay('filters')}
        className="shrink-0 inline-flex items-center gap-1 text-xs font-bold whitespace-nowrap px-[11px] py-[5px] rounded-full border border-dashed border-primary bg-card text-accent-ink hover:bg-accent-soft"
      >
        ✦ {t('filters')}
      </button>
      {tags.map((tag) => {
        const active = activeTagIds.includes(tag.id);
        return (
          <button
            key={tag.id}
            onClick={() => toggleTag(tag.id)}
            className={
              'shrink-0 rounded-full border px-[11px] py-[5px] text-xs font-semibold transition-colors ' +
              (active
                ? 'bg-primary text-primary-foreground border-primary'
                : 'bg-card border-line text-ink2 hover:bg-accent-soft')
            }
          >
            {tagLabel(tag)}
          </button>
        );
      })}
      {activeTagIds.length > 0 && (
        <button
          onClick={() => useFilterStore.getState().clear()}
          className="shrink-0 px-1 py-1 text-xs font-bold text-ink2 underline underline-offset-[3px]"
        >
          {t('clear')}
        </button>
      )}
    </div>
  );
}

export function UnifiedSearch({ onClose }: { onClose: () => void }) {
  const t = useTranslations('search');
  const nav = useTranslations('nav');
  const typeT = useTranslations('sourceType');
  const q = useUiStore((s) => s.searchQuery);
  const setQ = useUiStore((s) => s.setSearchQuery);
  const [debounced, setDebounced] = useState(q);
  const mapCenter = useMapStore((s) => s.mapCenter);
  const setSourceMode = useMapStore((s) => s.setSourceMode);
  const clearSources = useMapStore((s) => s.clearSources);
  const panTo = useMapStore((s) => s.panTo);
  const setActivePlace = useUiStore((s) => s.setActivePlace);
  const enterPreview = useUiStore((s) => s.enterVideoPreview);
  const setSourceFromSearch = useUiStore((s) => s.setSourceFromSearch);
  const isFold = useUiStore((s) => s.layoutMode === 'fold');

  useEffect(() => {
    const id = setTimeout(() => setDebounced(q), 250);
    return () => clearTimeout(id);
  }, [q]);

  const { data, isFetching } = useSearch(debounced, mapCenter, debounced.length > 0);
  const gPredictions = useGooglePlaceAutocomplete(debounced);

  const selectGooglePlace = async (placeId: string) => {
    const loc = await resolveGooglePlace(placeId);
    if (loc) {
      // 위치를 고르면 source 모드를 풀고 nearby 모드에서 그 지역을 바로 불러온다.
      clearSources();
      useUiStore.setState({ activePlaceId: null, videoPreview: null, sourceFromSearch: false });
      panTo(loc, 14, true);
      onClose();
    }
  };

  const total =
    (data?.places.length ?? 0) +
    (data?.sources.length ?? 0) +
    (data?.sunreis.length ?? 0) +
    gPredictions.length;

  const searchPanel = (
    <div
      onClick={(e) => e.stopPropagation()}
      className={cn(
        'flex flex-col bg-card',
        isFold
          ? 'absolute bottom-3 left-3 top-3 w-[320px] overflow-hidden rounded-2xl border border-line2 shadow-[0_8px_28px_rgba(26,24,22,0.16)]'
          : 'h-full w-full',
      )}
    >
      {/* Fold에서는 좌상단 320px 검색 필 자리에서 바로 열려 중앙 힌지를 침범하지 않고, 데스크톱에서는 가운데 640px로 읽기 쉽게 둔다. */}
      <div>
        <div
          className={cn(
            'flex w-full items-center gap-2',
            isFold
              ? 'border-b border-line px-3 py-2'
              : 'mx-auto max-w-[640px] gap-2 px-4 pt-2 lg:px-6 lg:pt-7',
          )}
        >
          <label className="flex h-[42px] min-w-0 flex-1 items-center gap-2.5 rounded-full border border-line2 bg-card px-4">
            <Search className="h-[15px] w-[15px] shrink-0 text-ink3" />
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t('placeholder')}
              className="min-w-0 flex-1 bg-transparent text-[13.5px] font-semibold text-foreground outline-none placeholder:font-normal placeholder:text-ink3"
            />
          </label>
          <button
            type="button"
            onClick={() => navigateBack(onClose)}
            aria-label={nav('back')}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-ink2 hover:bg-bg2"
          >
            <X className="h-[17px] w-[17px]" strokeWidth={2} />
          </button>
        </div>
      </div>
      <div
        data-navigation-scroll="search-results"
        className={cn(
          'w-full flex-1 overflow-auto pb-4',
          isFold ? 'px-3' : 'mx-auto max-w-[640px] px-4 lg:px-6',
        )}
      >
        {isFetching && (
          <div className="mt-[18px] flex justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-ink3" />
          </div>
        )}
        {!isFetching && debounced && (
          <>
            <Section title={t('areas')}>
              {(data?.places ?? []).map((p) => (
                <ResultRow
                  key={p.place.id}
                  icon={<IconCircle><MapPin className="h-3.5 w-3.5" /></IconCircle>}
                  title={p.place.name}
                  sub={p.place.address ?? ''}
                  hint={t('moveMap')}
                  onClick={() => {
                    clearSources();
                    useUiStore.setState({ videoPreview: null, sourceFromSearch: false });
                    panTo({ lat: p.place.latitude, lng: p.place.longitude }, 14, true);
                    setActivePlace(p.place.id);
                    onClose();
                  }}
                />
              ))}
              {gPredictions.map((g) => (
                <ResultRow
                  key={g.placeId}
                  icon={<IconCircle><MapPin className="h-3.5 w-3.5" /></IconCircle>}
                  title={g.primary}
                  sub={g.secondary}
                  hint={`Google · ${t('moveMap')}`}
                  onClick={() => selectGooglePlace(g.placeId)}
                />
              ))}
            </Section>
            <Section title={t('channels')}>
              {(data?.sources ?? []).map((s) => (
                <ResultRow
                  key={s.id}
                  icon={<Avatar label={s.name} src={sourceAvatarUrl(s, 28)} size={28} />}
                  title={s.name}
                  sub={typeT(s.type)}
                  hint={t('open')}
                  onClick={() => {
                    setSourceMode([s.id]);
                    useUiStore.setState((state) => ({
                      activePlaceId: null,
                      videoPreview: null,
                      mobileSnap:
                        state.mobileSnap === 'peek' ? 'half' : state.mobileSnap,
                    }));
                    setSourceFromSearch(true);
                    onClose();
                  }}
                />
              ))}
            </Section>
            <Section title={t('videos')}>
              {(data?.sunreis ?? []).map((s) => (
                <ResultRow
                  key={s.id}
                  icon={<VideoThumb url={s.images?.[0]?.images?.[0]?.url} />}
                  title={s.title}
                  sub={s.sourceName}
                  hint={t('open')}
                  onClick={() => {
                    enterPreview(s.id, true);
                    onClose();
                  }}
                />
              ))}
            </Section>
            {total === 0 && (
              <p className="py-14 text-center text-[13.5px] font-bold text-ink3">{t('noResults')}</p>
            )}
          </>
        )}
      </div>
    </div>
  );

  if (isFold) {
    return (
      <div
        data-testid="fold-search-overlay"
        className="absolute inset-0 z-50 bg-black/15"
        onClick={() => navigateBack(onClose)}
      >
        {searchPanel}
      </div>
    );
  }

  return <div className="absolute inset-0 z-50">{searchPanel}</div>;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const arr = Array.isArray(children) ? children.flat() : [children];
  if (!arr.filter(Boolean).length) return null;
  return (
    <div className="mt-4">
      <h3 className="mb-1 text-[12px] font-extrabold text-ink2">{title}</h3>
      <div>{children}</div>
    </div>
  );
}

function IconCircle({ children }: { children: React.ReactNode }) {
  return <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-bg2 text-ink2">{children}</span>;
}

/** 영상 결과를 장소나 채널 결과와 바로 구분할 수 있도록 썸네일을 보여 준다. */
function VideoThumb({ url }: { url?: string }) {
  return (
    <span
      className="relative shrink-0 overflow-hidden rounded-md border border-line bg-bg2"
      style={{ width: 56, height: 34 }}
    >
      {url ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt="" className="h-full w-full object-cover" />
          <span className="absolute inset-0 grid place-items-center">
            <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-black/50">
              <Play className="h-2 w-2 text-white" fill="currentColor" strokeWidth={0} />
            </span>
          </span>
        </>
      ) : (
        <span className="grid h-full w-full place-items-center text-ink3">
          <Play className="h-3.5 w-3.5" fill="currentColor" strokeWidth={0} />
        </span>
      )}
    </span>
  );
}

function ResultRow({
  title,
  sub,
  hint,
  icon,
  onClick,
}: {
  title: string;
  sub?: string;
  hint?: string;
  icon?: React.ReactNode;
  onClick: () => void;
}) {
  return (
    <button onClick={onClick} className="flex w-full items-center gap-[11px] rounded-md px-0.5 py-[9px] text-left hover:bg-accent-soft">
      {icon}
      <div className="min-w-0 flex-1">
        <div className="truncate text-[13.5px] font-bold">{title}</div>
        {sub && <div className="truncate text-[11.5px] text-ink3">{sub}</div>}
      </div>
      {hint && <span className="shrink-0 text-[11.5px] font-bold text-ink3">{hint}</span>}
    </button>
  );
}

/** PlaceCard는 언급을 두 개까지만 보여 주고, 장소 상세는 이 장소의 모든 언급을 보여 준다. */
export function PlaceDetail({ placeId }: { placeId: string }) {
  const t = useTranslations('detail');
  const nav = useTranslations('nav');
  const tagLabel = useTagLabel();
  const mapCenter = useMapStore((s) => s.mapCenter);
  const setActivePlace = useUiStore((s) => s.setActivePlace);
  const isSheetLayout = useUiStore((s) => s.layoutMode !== 'desktop');
  const { data, isLoading, isFetching, error, refetch } = usePlaceDetail(placeId);
  const info = useGooglePlaceDetails(data?.place.googleMapsId ?? null);

  if (isLoading || !data) {
    const notFound = isAxiosError(error) && error.response?.status === 404;
    return (
      <div className="flex flex-1 flex-col overflow-hidden">
        <div
          data-sheet-header
          className={cn(
            'border-b border-line px-4 pb-4 pt-2 lg:pt-4',
            isSheetLayout && 'cursor-grab touch-none select-none active:cursor-grabbing',
          )}
        >
          <BackPill onClick={() => setActivePlace(null)} leavePlace>{nav('back')}</BackPill>
        </div>
        <div className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-8 text-center">
          {isLoading ? (
            <div role="status" className="flex items-center gap-2 text-sm text-ink2">
              <Loader2 className="h-5 w-5 animate-spin" />
              {t('loadingPlace')}
            </div>
          ) : (
            <>
              <p role="alert" className="text-sm font-semibold text-ink2">
                {notFound ? t('placeNotFound') : t('placeLoadFailed')}
              </p>
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="rounded-full border border-line2 px-4 py-2 text-sm font-bold hover:bg-bg2 disabled:opacity-50"
              >
                {t('retry')}
              </button>
            </>
          )}
        </div>
      </div>
    );
  }

  const { place, mentions } = data;
  const tag = mentions.flatMap((m) => m.tags)[0];
  const dist = mapCenter
    ? distanceMeters(mapCenter, { lat: place.latitude, lng: place.longitude })
    : null;
  const sourceCount = new Set(mentions.map((m) => m.source.id)).size;
  const mapsView = googleMapsSearchUrl(place);
  const mapsDir = googleMapsDirectionsUrl(place);

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="border-b border-line px-4 pb-4 pt-2 lg:pt-4">
        <div
          data-sheet-header
          className={cn(
            isSheetLayout && 'cursor-grab touch-none select-none active:cursor-grabbing',
          )}
        >
          <BackPill onClick={() => setActivePlace(null)} leavePlace>{nav('back')}</BackPill>

          <div className="flex items-center gap-2">
            <span className="min-w-0 flex-1 truncate text-[20px] font-extrabold tracking-tight text-foreground">
              {place.name}
            </span>
            {place.isClosed && <ClosedChip label={t('closed')} />}
            {tag && (
              <span className="shrink-0 rounded-full bg-bg2 px-[10px] py-[3px] text-[10.5px] font-bold text-ink2">
                {tagLabel(tag)}
              </span>
            )}
          </div>
          <div className="mt-2 flex items-center gap-2">
            {dist != null && (
              <>
                <span className="text-[12px] font-extrabold text-accent-ink">{formatDistance(dist)}</span>
                <span className="h-[3px] w-[3px] rounded-full bg-line2" />
              </>
            )}
            {place.address && <span className="min-w-0 truncate text-[12px] text-ink2">{place.address}</span>}
          </div>
        </div>

        <div className="mt-3 flex gap-2">
          <a
            href={mapsDir}
            target="_blank"
            rel="noreferrer"
            className="flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-[10px] bg-primary px-3 py-2.5 text-[13px] font-extrabold text-primary-foreground hover:opacity-95"
          >
            <Navigation className="h-[15px] w-[15px] shrink-0" /> {t('directions')}
          </a>
          <a
            href={mapsView}
            target="_blank"
            rel="noreferrer"
            className="flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-[10px] border border-line2 bg-card px-3 py-2.5 text-[13px] font-extrabold text-foreground hover:border-ink3"
          >
            {t('viewOnGoogleMaps')}
            <span className="text-ink3">↗</span>
          </a>
        </div>
      </div>

      <div data-navigation-scroll={`place-detail:${encodeURIComponent(placeId)}`} className="flex-1 overflow-auto px-4 py-4">
        {info && <GoogleInfoCard info={info} />}

        <div className="mt-4 flex items-baseline gap-2">
          <span className="text-[12px] font-extrabold text-foreground">
            {t('introducedBy')}
          </span>
          {sourceCount > 0 && (
            <span className="text-[11.5px] font-extrabold text-accent-ink">
              {t('sourceCount', { count: sourceCount })}
            </span>
          )}
        </div>
        <div className="mt-1">
          {mentions.map((m) => (
            <PDMention key={m.spotId} m={m} spots={data.spots.filter(spot => spot.sunreiId === m.sunreiId)} />
          ))}
        </div>
      </div>
    </div>
  );
}

function TypeBadge({ type }: { type: SourceType }) {
  const typeT = useTranslations('sourceType');
  return (
    <span className="shrink-0 rounded bg-bg2 px-1.5 py-0.5 text-[10px] font-bold text-ink2">
      {typeT(type)}
    </span>
  );
}

function PDMention({
  m,
  spots,
}: {
  m: PlaceMentionDTO;
  spots: SunreiSpotDTO[];
}) {
  const t = useTranslations('detail');
  const { items, header } = buildMentionMediaList(m, spots);

  return (
    <div className="border-t border-line py-3">
      <div className="flex items-center gap-2.5">
        <Avatar
          label={m.source.name}
          src={sourceAvatarUrl(m.source, 34)}
          size={34}
        />
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-extrabold text-foreground">
            {m.source.name}
          </div>
          <div className="mt-0.5 flex items-center gap-1.5">
            <TypeBadge type={m.source.type} />
            <span className="min-w-0 truncate text-[11px] font-semibold text-ink3">
              {m.sunreiTitle}
            </span>
          </div>
        </div>
      </div>

      {m.context && (
        <p className="mt-2.5 text-[12.5px] leading-relaxed text-ink2">
          {m.context}
        </p>
      )}

      <div className="mt-2.5">
        {header && (
          <div className="mb-1.5 flex items-baseline justify-between gap-2">
            <span className="text-[11px] font-extrabold text-ink2">
              {t(header.labelKey, { count: items.length })}
            </span>
            {header.hintKey && (
              <span className="text-[10.5px] font-medium text-ink3">
                {t(header.hintKey)}
              </span>
            )}
          </div>
        )}
        <div className="divide-y divide-line overflow-hidden rounded-[10px] border border-line bg-card">
          {items.map((item) => (
            <MentionMediaRow
              key={item.id}
              item={item}
              sourceName={m.source.name}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * 한 시리즈 안에서 이 장소를 다룬 개별 영상·게시물 행이다.
 * 행 본문은 각 spot의 원문 링크로 바로 이동하고, 로드뷰 버튼은 저장된 시점이 있는 spot에만 붙인다.
 */
function MentionMediaRow({
  item,
  sourceName,
}: {
  item: MentionMediaItem;
  sourceName: string;
}) {
  const t = useTranslations('detail');
  const roadview = useTranslations('streetView');
  const selected = useUiStore((state) => state.activeSpotId);
  const opened = useUiStore((state) => state.streetViewOpen);
  const isMobile = useUiStore((state) => state.layoutMode === 'mobile');
  const selectSpot = useUiStore((state) => state.selectSpot);
  const closeStreetView = useUiStore((state) => state.closeStreetView);

  const roadviewSpot = item.roadviewSpot;
  const roadviewActive = !!roadviewSpot && opened && selected === roadviewSpot.id;
  const metaText = item.link
    ? [t(LINK_LABEL_KEY[item.link.kind]), item.link.timestampLabel]
        .filter(Boolean)
        .join(' · ')
    : null;

  const mainContent = (
    <>
      {item.thumbnail && (
        <MediaRowThumb
          key={item.thumbnail.url ?? item.thumbnail.shape}
          thumbnail={item.thumbnail}
        />
      )}
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 text-[12.5px] font-bold leading-snug text-foreground group-hover:text-accent-ink">
          {item.title}
        </div>
        {metaText && (
          <div className="mt-0.5 truncate text-[11px] font-medium text-ink2">
            {metaText}
            {roadviewSpot && (
              <span aria-hidden="true" className="ml-1 text-accent-ink">
                ↗
              </span>
            )}
          </div>
        )}
      </div>
      {item.link && !roadviewSpot && (
        <span
          aria-hidden="true"
          className="shrink-0 pl-1 text-[13px] font-bold text-accent-ink"
        >
          ↗
        </span>
      )}
    </>
  );

  return (
    <div
      className={cn(
        'transition-colors',
        roadviewActive ? 'bg-accent-soft' : 'bg-card',
      )}
    >
      <div className="flex items-center gap-2 px-2.5 py-2">
        {item.link ? (
          <a
            href={item.link.href}
            target="_blank"
            rel="noreferrer"
            className="group flex min-h-11 min-w-0 flex-1 items-center gap-2.5 text-left"
          >
            {mainContent}
          </a>
        ) : (
          <div className="flex min-h-11 min-w-0 flex-1 items-center gap-2.5">
            {mainContent}
          </div>
        )}
        {roadviewSpot && (
          <button
            type="button"
            aria-pressed={roadviewActive}
            onClick={() =>
              roadviewActive
                ? closeStreetView()
                : selectSpot(roadviewSpot.place.id, roadviewSpot.id, true)
            }
            className={cn(
              'inline-flex min-h-11 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-[11.5px] font-extrabold transition-colors',
              roadviewActive
                ? 'border-primary bg-primary text-primary-foreground'
                : 'border-line2 bg-card text-foreground hover:border-ink3',
            )}
          >
            <Camera className="h-3.5 w-3.5" />
            {roadview('open')}
          </button>
        )}
      </div>

      {item.galleryImages.length > 0 && (
        <div className="flex gap-1.5 overflow-hidden px-2.5 pb-2.5">
          {item.galleryImages.map((image, i) => {
            const src = fittedImageUrl(image, 64);
            if (!src) return null;
            const img = (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={src}
                alt=""
                className="h-16 w-16 shrink-0 rounded-lg border border-line object-cover"
              />
            );
            return item.link ? (
              <a
                key={i}
                href={item.link.href}
                target="_blank"
                rel="noreferrer"
                className="shrink-0"
              >
                {img}
              </a>
            ) : (
              <span key={i} className="shrink-0">
                {img}
              </span>
            );
          })}
        </div>
      )}

      {isMobile && roadviewActive && roadviewSpot && (
        <div className="px-2.5 pb-2.5">
          <StreetViewWindow spot={roadviewSpot} sourceName={sourceName} mobile />
        </div>
      )}
    </div>
  );
}

function MediaRowThumb({ thumbnail }: { thumbnail: MentionMediaThumbnail }) {
  const [failed, setFailed] = useState(false);
  const src = failed ? null : thumbnail.url;

  if (thumbnail.shape === 'wide') {
    return (
      <span
        className="relative shrink-0 overflow-hidden rounded-md border border-line bg-bg2"
        style={{ width: 56, height: 34 }}
      >
        {src ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={src}
              alt=""
              onError={() => setFailed(true)}
              className="h-full w-full object-cover"
            />
            <span className="absolute inset-0 grid place-items-center">
              <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-black/55">
                <Play className="h-2 w-2 text-white" fill="currentColor" strokeWidth={0} />
              </span>
            </span>
          </>
        ) : (
          <span className="grid h-full w-full place-items-center text-ink3">
            <Play className="h-3.5 w-3.5" fill="currentColor" strokeWidth={0} />
          </span>
        )}
      </span>
    );
  }

  return (
    <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-md border border-line bg-bg2 text-ink3">
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt=""
          onError={() => setFailed(true)}
          className="h-full w-full object-cover"
        />
      ) : (
        <ExternalLink className="h-3.5 w-3.5" />
      )}
    </span>
  );
}

function GoogleInfoCard({ info }: { info: GooglePlaceInfo }) {
  const t = useTranslations('detail');
  const hasHead =
    info.rating != null || info.reviews != null || info.priceLevel != null || info.openNow != null;
  if (!hasHead && info.photos.length === 0) return null;
  const dot = <span className="h-[3px] w-[3px] shrink-0 rounded-full bg-line2" />;
  return (
    <div className="rounded-xl border border-line bg-background p-3">
      <div className="mb-2.5 flex items-center gap-1.5">
        <GoogleGlyph />
        <span className="text-[11.5px] font-extrabold text-ink2">
          {t('googleInfo')}
        </span>
      </div>
      {hasHead && (
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {info.rating != null && (
            <span className="inline-flex items-center gap-1 text-[13px] font-extrabold text-foreground">
              {info.rating.toFixed(1)}
              <span className="inline-flex gap-px">
                {[0, 1, 2, 3, 4].map((i) => (
                  <Star
                    key={i}
                    className="h-[11px] w-[11px]"
                    style={{ color: 'var(--star)' }}
                    fill={i < Math.round(info.rating!) ? 'var(--star)' : 'none'}
                    strokeWidth={1}
                  />
                ))}
              </span>
            </span>
          )}
          {info.reviews != null && (
            <span className="text-[11.5px] font-semibold text-ink3">
              {t('reviews', { count: info.reviews })}
            </span>
          )}
          {info.priceLevel ? (
            <>
              {dot}
              <span className="text-[11.5px] font-bold text-ink2">{'₩'.repeat(info.priceLevel)}</span>
            </>
          ) : null}
          {info.openNow != null && (
            <>
              {dot}
              <span
                className="inline-flex items-center gap-1 text-[11.5px] font-bold"
                style={{ color: info.openNow ? 'var(--success)' : 'var(--ink3)' }}
              >
                <span
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ background: info.openNow ? 'var(--success)' : 'var(--ink3)' }}
                />
                {info.openNow ? t('openNow') : t('closedNow')}
              </span>
            </>
          )}
        </div>
      )}
      {info.photos.length > 0 && (
        <div className="mt-2.5 flex gap-1.5 overflow-hidden">
          {info.photos.map((src, i) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              key={i}
              src={src}
              alt=""
              className="shrink-0 rounded-lg border border-line object-cover"
              style={{ width: i === 0 ? 96 : 64, height: 62 }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function GoogleGlyph() {
  return (
    <svg width="13" height="13" viewBox="0 0 48 48" className="shrink-0">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

/**
 * Sunrei 미리보기 패널이며, 채널 화면에서 Sunrei를 고르거나 검색에서 영상을 고르면 열린다.
 * 목록은 홈과 같은 PlaceCard를 이 Sunrei의 장소로만 채우고, 지도는 MapView의 previewSpots로 같은 장소를 보여 준다.
 */
export function VideoPreviewPanel() {
  const t = useTranslations('detail');
  const listT = useTranslations('list');
  const sourceT = useTranslations('source');
  const searchT = useTranslations('search');
  const nav = useTranslations('nav');
  const videoPreview = useUiStore((s) => s.videoPreview);
  const exit = useUiStore((s) => s.exitVideoPreview);
  const setActivePlace = useUiStore((s) => s.setActivePlace);
  const isSheetLayout = useUiStore((s) => s.layoutMode !== 'desktop');
  const { data, isLoading, isFetching, error, refetch } = useSunreiDetail(videoPreview?.sunreiId ?? null);
  if (!videoPreview) return null;
  const sunrei = data?.sunrei;
  const cards = sunrei ? groupSpotsByPlace(sunrei) : [];
  const backLabel = videoPreview.fromSearch
    ? searchT('back')
    : sunrei?.source.name
      ? sourceT('allSeries', { name: sunrei.source.name })
      : nav('back');

  if (isLoading || !sunrei) {
    const notFound = isAxiosError(error) && error.response?.status === 404;
    return (
      <div className="flex flex-1 flex-col overflow-hidden">
        <div
          data-sheet-header
          className={cn(
            'border-b border-line px-4 pb-3.5 pt-2 lg:pt-[15px]',
            isSheetLayout && 'cursor-grab touch-none select-none active:cursor-grabbing',
          )}
        >
          <BackPill onClick={exit}>{backLabel}</BackPill>
        </div>
        <div className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-8 text-center">
          {isLoading ? (
            <Loader2 className="h-5 w-5 animate-spin text-ink3" />
          ) : (
            <>
              <p role="alert" className="text-sm font-semibold text-ink2">
                {notFound ? t('seriesNotFound') : t('seriesLoadFailed')}
              </p>
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="rounded-full border border-line2 px-4 py-2 text-sm font-bold hover:bg-bg2 disabled:opacity-50"
              >
                {t('retry')}
              </button>
            </>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div
        data-sheet-header
        className={cn(
          'border-b border-line px-4 pb-3.5 pt-2 lg:pt-[15px]',
          isSheetLayout && 'cursor-grab touch-none select-none active:cursor-grabbing',
        )}
      >
        <BackPill onClick={exit}>{backLabel}</BackPill>
        <div className="flex items-center gap-2.5 rounded-xl border border-primary bg-accent-soft px-3 py-2.5">
          <Avatar label={sunrei.source.name} src={sourceAvatarUrl(sunrei.source, 26)} size={26} />
          <div className="min-w-0 flex-1">
            <div className="truncate text-[12.5px] font-extrabold text-foreground">{sunrei.title}</div>
            <div className="text-[11.5px] font-bold text-accent-ink">{t('spotCount', { count: cards.length })}</div>
          </div>
          <button
            onClick={() => navigateBack(exit)}
            aria-label={nav('clear')}
            className="grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full border border-line2 bg-card text-ink2"
          >
            <X className="h-3 w-3" strokeWidth={2.5} />
          </button>
        </div>
      </div>

      <div data-navigation-scroll={`video-places:${encodeURIComponent(videoPreview.sunreiId)}`} className="flex-1 overflow-auto px-4 pb-2 pt-4">
        <div className="mb-3 flex items-baseline gap-2">
          <span className="text-[12px] font-extrabold text-foreground">{listT('places')}</span>
          <span className="text-[11.5px] font-extrabold text-accent-ink">{cards.length}</span>
          <span className="ml-auto text-[11px] font-semibold text-ink3">{sourceT('seriesPlacesSub')}</span>
        </div>
        <div className="space-y-2.5">
          {cards.map(({ card, takes }) => (
            <PlaceCard
              key={card.place.id}
              card={card}
              seriesTakes={takes}
              onClick={() => setActivePlace(card.place.id)}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
