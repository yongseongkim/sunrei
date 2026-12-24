'use client';

import { create } from 'zustand';
import type { LayoutMode } from '@/domain/layout';
import type { Snap, UiOverlay, VideoPreview } from '@/domain/map';

export type StreetViewCamera = {
  panoramaId: string;
  heading: number;
  pitch: number;
  zoom: number;
};

const closedView = {
  activeSpotId: null,
  streetViewOpen: false,
  streetViewExpanded: false,
  streetViewCamera: null,
  streetViewNotice: false,
};

interface UiState {
  activeSpotId: string | null;
  streetViewOpen: boolean;
  streetViewExpanded: boolean;
  streetViewCamera: StreetViewCamera | null;
  streetViewNotice: boolean;
  selectSpot: (placeId: string, spotId: string, open: boolean) => void;
  closeStreetView: () => void;
  unavailableStreetView: () => void;

  layoutMode: LayoutMode;
  setLayoutMode: (mode: LayoutMode) => void;
  isMobile: boolean;
  setIsMobile: (m: boolean) => void;
  mobileSnap: Snap;
  setMobileSnap: (snap: Snap) => void;
  topBarCollapsed: boolean;
  setTopBarCollapsed: (collapsed: boolean) => void;
  foldPanelOpen: boolean;
  setFoldPanelOpen: (open: boolean) => void;

  activePlaceId: string | null;
  setActivePlace: (id: string | null) => void;

  // 검색어를 검색 패널이 아니라 여기 두어야 미리보기를 보고 돌아왔을 때 검색 결과가 남아 있다.
  searchOpen: boolean;
  setSearchOpen: (v: boolean) => void;
  openSearch: () => void; // 검색어를 비우고 연다.
  searchQuery: string;
  setSearchQuery: (q: string) => void;
  // 검색 결과에서 Source를 열었으면 채널 화면의 뒤로 가기가 검색 화면을 다시 연다.
  sourceFromSearch: boolean;
  setSourceFromSearch: (v: boolean) => void;

  /** 한 번에 최대 하나의 모달 오버레이만 열릴 수 있다. */
  overlay: UiOverlay;
  setOverlay: (overlay: UiOverlay) => void;

  onboarding: 'priming' | 'locating' | 'done';
  setOnboarding: (v: 'priming' | 'locating' | 'done') => void;

  // Sunrei 하나의 장소만 지도와 목록에 보여 주는 미리보기이며 nearby와 source 모드 위에 겹쳐 열린다.
  videoPreview: VideoPreview | null;
  enterVideoPreview: (sunreiId: string, fromSearch?: boolean) => void;
  exitVideoPreview: () => void;
}

export const useUiStore = create<UiState>((set) => ({
  layoutMode: 'desktop',
  setLayoutMode: (layoutMode) => set({ layoutMode, isMobile: layoutMode === 'mobile' }),
  isMobile: false,
  setIsMobile: (m) => set((s) => ({ isMobile: m, layoutMode: m ? 'mobile' : s.layoutMode === 'mobile' ? 'desktop' : s.layoutMode })),
  mobileSnap: 'peek',
  setMobileSnap: (mobileSnap) => set({ mobileSnap }),
  topBarCollapsed: false,
  setTopBarCollapsed: (topBarCollapsed) => set({ topBarCollapsed }),
  foldPanelOpen: true,
  setFoldPanelOpen: (foldPanelOpen) => set({ foldPanelOpen }),

  ...closedView,
  selectSpot: (placeId, spotId, open) =>
    set((state) => ({
      ...closedView,
      activePlaceId: placeId,
      activeSpotId: spotId,
      streetViewOpen: open,
      streetViewCamera:
        state.activeSpotId === spotId ? state.streetViewCamera : null,
      mobileSnap: state.mobileSnap === 'peek' ? 'half' : state.mobileSnap,
      foldPanelOpen: true,
    })),
  closeStreetView: () =>
    set({ streetViewOpen: false, streetViewExpanded: false }),
  unavailableStreetView: () =>
    set({
      streetViewOpen: false,
      streetViewExpanded: false,
      streetViewNotice: true,
    }),
  activePlaceId: null,
  setActivePlace: (id) =>
    set((state) => ({
      ...closedView,
      activePlaceId: id,
      mobileSnap: id && state.mobileSnap === 'peek' ? 'half' : state.mobileSnap,
      foldPanelOpen: id ? true : state.foldPanelOpen,
    })),

  searchOpen: false,
  setSearchOpen: (v) => set({ searchOpen: v }),
  openSearch: () =>
    set({ searchOpen: true, searchQuery: '', sourceFromSearch: false }),
  searchQuery: '',
  setSearchQuery: (q) => set({ searchQuery: q }),
  sourceFromSearch: false,
  setSourceFromSearch: (v) => set({ sourceFromSearch: v }),

  overlay: null,
  setOverlay: (overlay) => set({ overlay }),

  onboarding: 'done',
  setOnboarding: (v) => set({ onboarding: v }),

  videoPreview: null,
  enterVideoPreview: (sunreiId, fromSearch = false) =>
    // 장소 상세가 미리보기보다 우선하므로 열려 있던 장소를 닫아야 미리보기가 보인다.
    set((state) => ({
      ...closedView,
      videoPreview: { sunreiId, fromSearch },
      activePlaceId: null,
      mobileSnap: state.mobileSnap === 'peek' ? 'half' : state.mobileSnap,
      foldPanelOpen: true,
    })),
  exitVideoPreview: () =>
    set((s) =>
      s.videoPreview?.fromSearch
        ? { videoPreview: null, searchOpen: true }
        : { videoPreview: null },
    ),
}));
