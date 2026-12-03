'use client';

import { useTranslations } from 'next-intl';
import { StreetViewWindow, StreetViewNotice } from '@/components/street-view';
import { replaceNavigationSelection } from '@/lib/navigation-history';
import { cn } from '@/lib/utils';
import { MapPin } from 'lucide-react';
import { MapView } from '@/components/map-view';
import { PlaceCard, PlaceCardSkeleton } from '@/components/place-card';
import { FiltersPanel } from '@/components/filters';
import {
  PlaceDetail,
  SearchNearbyButton,
  UnifiedSearch,
  VideoPreviewPanel,
} from '@/components/panels';
import { SourceChannelPanel } from '@/components/source-channel';
import { Sidebar } from '@/components/desktop/Sidebar';
import { PeekSheet } from '@/components/mobile/PeekSheet';
import { SearchPill } from '@/components/wf';
import {
  AreaChip,
  MapControls,
  MarkerIconSwitch,
} from '@/components/map-chrome';
import { Onboarding, useOnboarding } from '@/components/onboarding';
import { AuthControl, LoginModal } from '@/components/auth';
import {
  useMapPlaces,
  usePlaceDetail,
  useSunreiDetail,
  useTagFilter,
} from '@/hooks/use-map';
import { useDeepLinkSync } from '@/hooks/use-deep-link';
import { resolveActivePanel } from '@/domain/map';
import { useMapStore } from '@/stores/map-store';
import { useUiStore } from '@/stores/ui-store';
import { useAuthStore } from '@/stores/auth-store';
import { useFilterStore } from '@/stores/filter-store';
import { useEffect } from 'react';

export default function AppShell() {
  const search = useTranslations('search');
  useOnboarding();
  useDeepLinkSync();
  useEffect(() => useAuthStore.getState().hydrate(), []);

  const mode = useMapStore((s) => s.mode);
  const committedBounds = useMapStore((s) => s.committedBounds);
  const mapCenter = useMapStore((s) => s.mapCenter);
  const selectedSourceIds = useMapStore((s) => s.selectedSourceIds);
  const pendingArea = useMapStore((s) => s.pendingArea);

  const isMobile = useUiStore((s) => s.isMobile);
  const activePlaceId = useUiStore((s) => s.activePlaceId);
  const setActivePlace = useUiStore((s) => s.setActivePlace);
  const setSearchOpen = useUiStore((s) => s.setSearchOpen);
  const openSearch = useUiStore((s) => s.openSearch);
  const searchOpen = useUiStore((s) => s.searchOpen);
  const videoPreview = useUiStore((s) => s.videoPreview);

  const activeSpotId = useUiStore((state) => state.activeSpotId);
  const streetViewOpen = useUiStore((state) => state.streetViewOpen);
  const { data: selectedDetail, error: detailError } = usePlaceDetail(activePlaceId);
  const selectedSpot = selectedDetail?.spots.find(
    (spot) => spot.id === activeSpotId && spot.place.id === activePlaceId,
  );
  const selectedSource = selectedDetail?.mentions.find(
    (mention) => mention.sunreiId === selectedSpot?.sunreiId,
  )?.source;
  useEffect(() => {
    if (!activeSpotId) return;
    if (
      selectedDetail &&
      (!selectedSpot || (!selectedSpot.streetView && streetViewOpen))
    ) {
      replaceNavigationSelection(() =>
        useUiStore.setState({
          activeSpotId: selectedSpot?.id ?? null,
          streetViewOpen: false,
          streetViewExpanded: false,
          streetViewCamera: null,
        }),
      );
    } else if (
      (detailError as { response?: { status?: number } } | null)?.response
        ?.status === 404
    ) {
      replaceNavigationSelection(() =>
        useUiStore.getState().setActivePlace(null),
      );
    }
  }, [activeSpotId, selectedDetail, selectedSpot, streetViewOpen, detailError]);
  const mobileSnap = useUiStore((s) => s.mobileSnap);

  const { data, isFetching, isLoading } = useMapPlaces({
    mode,
    bounds: committedBounds,
    center: mapCenter,
    sourceIds: selectedSourceIds,
  });

  const allCards = data?.places ?? [];
  const { dimmedIds, hasFilter } = useTagFilter(allCards);
  const visibleCards = hasFilter
    ? allCards.filter((c) => !dimmedIds.has(c.place.id))
    : allCards;
  const { data: previewData } = useSunreiDetail(videoPreview?.sunreiId ?? null);
  const previewSpots = videoPreview
    ? (previewData?.sunrei.spots ?? null)
    : null;

  const firstLoad = isLoading && allCards.length === 0;
  const showingPrevious = mode === 'nearby' && !!pendingArea;

  // committedEmpty는 태그 필터 때문에 목록만 빈 경우와 구분하도록 필터 전 결과로 정한다.
  useEffect(() => {
    if (mode === 'nearby' && !isFetching) {
      useMapStore.getState().setCommittedEmpty(allCards.length === 0);
    }
  }, [mode, isFetching, allCards.length]);

  const listBody = (
    <div
      data-navigation-scroll="nearby-list"
      className="flex-1 overflow-auto px-4 pb-2 pt-3"
    >
      {firstLoad ? (
        <div className="space-y-2.5">
          {Array.from({ length: isMobile ? 2 : 4 }).map((_, i) => (
            <PlaceCardSkeleton key={i} />
          ))}
        </div>
      ) : visibleCards.length === 0 ? (
        <EmptyState />
      ) : (
        // 지도를 옮겨 새 영역을 아직 안 불렀으면 지금 목록이 이전 영역이라는 걸 흐리게 보여 준다.
        <div
          className={cn(
            'space-y-2.5 transition-opacity',
            showingPrevious && 'opacity-[0.55]',
          )}
        >
          {visibleCards.map((c) => (
            <PlaceCard
              key={c.place.id}
              card={c}
              onClick={() => setActivePlace(c.place.id)}
            />
          ))}
        </div>
      )}
    </div>
  );

  const activePanel = resolveActivePanel({
    activePlaceId,
    videoPreview,
    mode,
    selectedSourceIds,
  });

  const detailPanel =
    activePanel.kind === 'place-detail' ? (
      <PlaceDetail key={activePanel.placeId} placeId={activePanel.placeId} />
    ) : activePanel.kind === 'video-preview' ? (
      <VideoPreviewPanel key={activePanel.sunreiId} />
    ) : null;

  const channelPanel =
    mode === 'source' && selectedSourceIds.length > 0 ? (
      <SourceChannelPanel
        key={selectedSourceIds[0]}
        sourceId={selectedSourceIds[0]}
      />
    ) : null;

  return (
    <div className="fixed inset-0 flex bg-background text-foreground overflow-hidden">
      {!isMobile && (
        <Sidebar
          detailPanel={detailPanel}
          channelPanel={channelPanel}
          listBody={listBody}
          count={visibleCards.length}
          showingPrevious={showingPrevious}
        />
      )}

      <div className="relative flex-1">
        <div className="absolute inset-0">
          <MapView
            cards={allCards}
            previewSpots={previewSpots}
            previewSource={
              videoPreview ? previewData?.sunrei.source : undefined
            }
          />
        </div>

        <div
          className={cn(
            'absolute z-20',
            isMobile ? 'left-3 top-[108px]' : 'right-[70px] top-[18px]',
          )}
        >
          <MarkerIconSwitch />
        </div>
        {!isMobile && streetViewOpen && selectedSpot?.streetView && (
          <StreetViewWindow
            key={selectedSpot.id}
            spot={selectedSpot}
            sourceName={selectedSource?.name}
          />
        )}
        {!isMobile && !videoPreview && (
          <>
            <div className="absolute left-[18px] top-[18px] z-20">
              <AreaChip />
            </div>
            <div className="absolute right-[18px] top-[18px] z-20">
              <MapControls />
            </div>
          </>
        )}

        {isMobile && !videoPreview && (
          <>
            <div className="absolute left-3 right-3 top-3 z-20 flex items-center gap-2">
              <SearchPill
                placeholder={search('placeholder')}
                onClick={openSearch}
                shadow
                className="flex-1"
              />
              <AuthControl variant="mobile" />
            </div>
            <div className="absolute left-3 top-16 z-20">
              <AreaChip />
            </div>
            <div className="absolute right-3 top-16 z-20">
              <MapControls zoom={false} />
            </div>
          </>
        )}

        {isMobile && mobileSnap === 'full' && !detailPanel && (
          <div className="absolute inset-0 z-[15] bg-black/20 pointer-events-none" />
        )}

        <SearchNearbyButton
          isFetching={isFetching}
          mobile={isMobile}
          hidden={isMobile && mobileSnap === 'full'}
        />
      </div>

      {isMobile && (
        <PeekSheet
          detailPanel={detailPanel}
          channelPanel={channelPanel}
          listBody={listBody}
          count={visibleCards.length}
          showingPrevious={showingPrevious}
        />
      )}

      {searchOpen && <UnifiedSearch onClose={() => setSearchOpen(false)} />}
      <FiltersPanel places={allCards} />
      <LoginModal />
      <Onboarding />
      <StreetViewNotice />
    </div>
  );
}

/** 주변 목록이 비었을 때다. 소스 모드에서는 채널 패널이 목록 자리를 차지하므로 여기에 오지 않는다. */
function EmptyState() {
  const t = useTranslations('list');
  const nav = useTranslations('nav');
  const clearFilters = useFilterStore((s) => s.clear);
  const hasFilter = useFilterStore((s) => s.activeTagIds.length > 0);
  return (
    <div className="flex flex-col items-center gap-3 pb-5 pt-12 text-ink2">
      <MapPin className="h-10 w-10 opacity-40" strokeWidth={1.2} />
      <p className="text-[13.5px] font-bold">{t('empty')}</p>
      {hasFilter && (
        <button
          onClick={clearFilters}
          className="h-[34px] rounded-full border border-line2 bg-card px-3.5 text-[12.5px] font-extrabold text-foreground hover:bg-bg2"
        >
          {nav('clear')}
        </button>
      )}
    </div>
  );
}
