'use client';

import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { qk } from '@/lib/query-keys';
import { useMapStore } from '@/stores/map-store';
import type { LatLng } from './use-map';

export interface GooglePrediction {
  placeId: string;
  primary: string;
  secondary: string;
}

function placesReady(): boolean {
  return (
    typeof window !== 'undefined' &&
    Boolean((window as unknown as { google?: { maps?: { places?: unknown } } }).google?.maps?.places)
  );
}

/** MapCanvas가 Google Maps places 라이브러리를 불러와 map 인스턴스를 등록하면 반응형으로 재평가한다. */
function useGooglePlacesReady(): boolean {
  const mapMounted = useMapStore((s) => Boolean(s.map));
  return mapMounted && placesReady();
}

/** Sunrei에 없는 지역도 찾을 수 있도록 검색의 "지역 및 장소" 그룹에 Google Places 자동완성 결과를 섞는다. */
export function useGooglePlaceAutocomplete(query: string): GooglePrediction[] {
  const [predictions, setPredictions] = useState<GooglePrediction[]>([]);
  const ready = useGooglePlacesReady();

  useEffect(() => {
    if (!ready || query.trim().length < 2) {
      setPredictions([]);
      return;
    }
    const service = new google.maps.places.AutocompleteService();
    let cancelled = false;
    service.getPlacePredictions({ input: query }, (results) => {
      if (cancelled) return;
      setPredictions(
        (results ?? []).slice(0, 5).map((r) => ({
          placeId: r.place_id,
          primary: r.structured_formatting?.main_text ?? r.description,
          secondary: r.structured_formatting?.secondary_text ?? '',
        })),
      );
    });
    return () => {
      cancelled = true;
    };
  }, [query, ready]);

  return predictions;
}

/** 지도 영역 칩에 보여 줄 "구, 시" 형태의 짧은 지역 이름을 좌표로 찾는다. */
export async function reverseGeocode(loc: LatLng): Promise<string | null> {
  if (!placesReady()) return null;
  const geocoder = new google.maps.Geocoder();
  return new Promise((resolve) => {
    geocoder.geocode({ location: loc }, (results, status) => {
      if (status !== 'OK' || !results?.length) return resolve(null);
      const comps = results[0].address_components ?? [];
      const pick = (types: string[]) => {
        for (const type of types) {
          const c = comps.find((cc) => cc.types.includes(type));
          if (c) return c.long_name;
        }
        return null;
      };
      const primary = pick(['sublocality_level_1', 'sublocality', 'neighborhood', 'locality']);
      const secondary = pick(['locality', 'administrative_area_level_1']);
      const parts = [primary, secondary].filter((v, i, a) => v && a.indexOf(v) === i) as string[];
      resolve(parts.length ? parts.join(', ') : results[0].formatted_address ?? null);
    });
  });
}

export interface GooglePlaceInfo {
  rating?: number;
  reviews?: number;
  priceLevel?: number; // Google price_level 값이며 0부터 4까지다.
  openNow: boolean | null;
  photos: string[];
}

function fetchGooglePlaceDetails(placeId: string): Promise<GooglePlaceInfo | null> {
  if (!placesReady()) return Promise.resolve(null);
  return new Promise((resolve) => {
    // PlacesService는 지도나 DOM 노드를 요구하지만 문서에 붙이지 않은 div로도 동작한다.
    const service = new google.maps.places.PlacesService(document.createElement('div'));
    service.getDetails(
      {
        placeId,
        fields: ['rating', 'user_ratings_total', 'price_level', 'opening_hours', 'utc_offset_minutes', 'photos'],
      },
      (res, status) => {
        if (status !== google.maps.places.PlacesServiceStatus.OK || !res) {
          resolve(null);
          return;
        }
        let openNow: boolean | null = null;
        try {
          openNow = res.opening_hours?.isOpen?.() ?? null;
        } catch {
          openNow = null;
        }
        resolve({
          rating: res.rating ?? undefined,
          reviews: res.user_ratings_total ?? undefined,
          priceLevel: res.price_level ?? undefined,
          openNow,
          photos: (res.photos ?? []).slice(0, 4).map((p) => p.getUrl({ maxWidth: 240, maxHeight: 160 })),
        });
      },
    );
  });
}

/**
 * 장소 상세의 "Google 정보" 카드에 쓸 평점, 리뷰 수, 가격대, 영업 여부, 사진을 google_maps_id로 가져온다.
 * Places Details는 유료 API이므로 TanStack Query 캐시에 보관해 재마운트 시 중복 과금을 막는다.
 */
export function useGooglePlaceDetails(placeId?: string | null): GooglePlaceInfo | null {
  const ready = useGooglePlacesReady();
  const { data } = useQuery({
    queryKey: qk.googlePlaceDetails(placeId ?? ''),
    queryFn: () => fetchGooglePlaceDetails(placeId!),
    enabled: Boolean(placeId) && ready,
    staleTime: Infinity,
    gcTime: 30 * 60 * 1000,
    retry: false,
  });
  return data ?? null;
}

export async function resolveGooglePlace(placeId: string): Promise<LatLng | null> {
  if (!placesReady()) return null;
  const geocoder = new google.maps.Geocoder();
  return new Promise((resolve) => {
    geocoder.geocode({ placeId }, (results, status) => {
      if (status === 'OK' && results?.[0]) {
        const loc = results[0].geometry.location;
        resolve({ lat: loc.lat(), lng: loc.lng() });
      } else {
        resolve(null);
      }
    });
  });
}
