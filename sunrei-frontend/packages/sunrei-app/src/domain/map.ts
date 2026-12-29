import type { PlaceCardDTO, PlaceMentionDTO, SunreiDTO, TagDTO } from '@/dto';

export type MapMode = 'nearby' | 'source';
export type Bounds = { swLat: number; swLng: number; neLat: number; neLng: number };
export type LatLng = { lat: number; lng: number };
export type Snap = 'peek' | 'half' | 'full';
export type UiOverlay = 'filters' | 'login' | null;

export interface VideoPreview {
  sunreiId: string;
  /** 검색 결과에서 열었으면 뒤로 가기가 검색 화면을 다시 연다. */
  fromSearch?: boolean;
}

export interface SeriesTake {
  spotId: string;
  title: string;
  context?: string | null;
  hasStreetView?: boolean;
}

export type ActivePanel =
  | { kind: 'place-detail'; placeId: string }
  | { kind: 'video-preview'; sunreiId: string }
  | { kind: 'source-channel'; sourceId: string }
  | { kind: 'nearby-list' };

/**
 * 패널 우선순위의 단일 기준:
 * 장소 상세 > Sunrei 미리보기 > Source 채널 > 주변 목록.
 */
export function resolveActivePanel(input: {
  activePlaceId: string | null;
  videoPreview: VideoPreview | null;
  mode: MapMode;
  selectedSourceIds: string[];
}): ActivePanel {
  if (input.activePlaceId) {
    return { kind: 'place-detail', placeId: input.activePlaceId };
  }
  if (input.videoPreview) {
    return { kind: 'video-preview', sunreiId: input.videoPreview.sunreiId };
  }
  if (input.mode === 'source' && input.selectedSourceIds.length > 0) {
    return { kind: 'source-channel', sourceId: input.selectedSourceIds[0] };
  }
  return { kind: 'nearby-list' };
}

/**
 * 선택한 태그를 모두 가진 장소만 일치로 보고, 나머지의 place.id를 반환한다.
 */
export function dimmedPlaceIds(
  cards: ReadonlyArray<Pick<PlaceCardDTO, 'place' | 'tags'>>,
  activeTagIds: ReadonlyArray<string>,
): Set<string> {
  const dimmed = new Set<string>();
  if (activeTagIds.length === 0) return dimmed;
  for (const card of cards) {
    const tagIds = new Set((card.tags ?? []).map((t) => t.id));
    if (!activeTagIds.every((id) => tagIds.has(id))) {
      dimmed.add(card.place.id);
    }
  }
  return dimmed;
}

export function distanceMeters(a: LatLng, b: LatLng): number {
  const R = 6371000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

/** 거리를 사람이 읽기 쉬운 m / km 문자열로 바꾼다. */
export function formatDistance(meters?: number | null): string {
  if (meters == null || !Number.isFinite(meters)) return '';
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(1)} km`;
}

export interface PlaceMapLinkTarget {
  name: string;
  latitude: number;
  longitude: number;
  googleMapsId?: string | null;
}

export function googleMapsDirectionsUrl(
  place: Pick<PlaceMapLinkTarget, 'latitude' | 'longitude' | 'googleMapsId'>,
): string {
  const params = new URLSearchParams({
    api: '1',
    destination: `${place.latitude},${place.longitude}`,
  });
  if (place.googleMapsId) {
    params.set('destination_place_id', place.googleMapsId);
  }
  return `https://www.google.com/maps/dir/?${params.toString()}`;
}

export function googleMapsSearchUrl(place: PlaceMapLinkTarget): string {
  const params = new URLSearchParams({
    api: '1',
    query: place.googleMapsId ? place.name : `${place.latitude},${place.longitude}`,
  });
  if (place.googleMapsId) {
    params.set('query_place_id', place.googleMapsId);
  }
  return `https://www.google.com/maps/search/?${params.toString()}`;
}

/**
 * 미리보기 목록에도 PlaceCard를 쓰도록 Sunrei의 spot을 장소별 카드로 묶는다.
 * 한 장소에 spot이 여럿이면 카드 하나에 회차 줄로 넣어, 같은 Source·시리즈 줄이 반복되지 않게 한다.
 */
export function groupSpotsByPlace(sunrei: SunreiDTO): { card: PlaceCardDTO; takes: SeriesTake[] }[] {
  const byPlace = new Map<string, SunreiDTO['spots']>();
  for (const spot of sunrei.spots) {
    const group = byPlace.get(spot.place.id) ?? [];
    group.push(spot);
    byPlace.set(spot.place.id, group);
  }
  return Array.from(byPlace.values()).map((group) => {
    const tagMap = new Map<string, TagDTO>();
    group.forEach((spot) => spot.tags.forEach((tag) => tagMap.set(tag.id, tag)));
    const mentions: PlaceMentionDTO[] = group.map((spot) => ({
      source: sunrei.source,
      sunreiId: sunrei.id,
      sunreiTitle: sunrei.title,
      spotId: spot.id,
      context: spot.context,
      sunreiLink: sunrei.link,
      sourceLink: spot.sourceLink,
      images: spot.images,
      tags: spot.tags,
    }));
    const card: PlaceCardDTO = {
      place: group[0].place,
      distanceMeters: group[0].distanceMeters ?? null,
      mentions,
      tags: Array.from(tagMap.values()),
      sourceCount: 1,
      sunreiCount: 1,
      spotCount: group.length,
    };
    const takes: SeriesTake[] = group.map((spot) => ({
      spotId: spot.id,
      title: spot.title,
      context: spot.context,
      hasStreetView: !!spot.streetView,
    }));
    return { card, takes };
  });
}
