'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslations } from 'next-intl';
import { Minus, Plus, MapPin, LocateFixed } from 'lucide-react';
import { useMarkerStore } from '@/stores/marker-store';
import { useMapStore } from '@/stores/map-store';
import { reverseGeocode } from '@/hooks/use-google-places';
import { qk } from '@/lib/query-keys';
import { cn } from '@/lib/utils';

/** 지도를 옮길 때마다 Geocoding API를 부르지 않도록 지도 중심이 500ms 동안 그대로일 때만 조회하고, TanStack Query로 캐시한다. */
export function useAreaLabel(): string | null {
  const center = useMapStore((s) => s.mapCenter);
  const [debounced, setDebounced] = useState(center);

  useEffect(() => {
    if (!center) return;
    const id = setTimeout(() => setDebounced(center), 500);
    return () => clearTimeout(id);
  }, [center]);

  const coordKey = debounced ? `${debounced.lat.toFixed(3)},${debounced.lng.toFixed(3)}` : '';
  const { data } = useQuery({
    queryKey: qk.areaLabel(coordKey),
    queryFn: () => reverseGeocode(debounced!),
    enabled: Boolean(debounced),
    staleTime: Infinity,
    gcTime: 30 * 60 * 1000,
    retry: false,
  });

  return data ?? null;
}

export function AreaChip({ className }: { className?: string }) {
  const label = useAreaLabel();
  if (!label) return null;
  return (
    <div
      className={cn(
        'inline-flex max-w-[220px] items-center gap-1.5 rounded-full border border-line2 bg-card px-[13px] py-[7px]',
        'text-[12.5px] font-bold text-foreground shadow-[0_2px_8px_rgba(0,0,0,0.08)]',
        className,
      )}
    >
      <MapPin className="h-3.5 w-3.5 shrink-0 text-ink2" strokeWidth={1.6} />
      <span className="truncate">{label}</span>
    </div>
  );
}

function MapBtn({
  children,
  onClick,
  label,
  accent,
}: {
  children: ReactNode;
  onClick: () => void;
  label: string;
  accent?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className={cn(
        'grid h-[34px] w-[34px] place-items-center rounded-[9px] border border-line2 bg-card',
        'shadow-[0_2px_8px_rgba(0,0,0,0.10)] transition-colors hover:bg-bg2',
        accent ? 'text-accent-ink' : 'text-ink2',
      )}
    >
      {children}
    </button>
  );
}

/** 모바일은 지도 영역이 좁아서 `zoom={false}`로 내 위치 버튼만 보여 준다. */
export function MapControls({ zoom = true }: { zoom?: boolean }) {
  const t = useTranslations('map');
  const map = useMapStore((s) => s.map);
  const panTo = useMapStore((s) => s.panTo);
  const clearSuppressedIdle = useMapStore((s) => s.clearSuppressedIdle);
  const initialSeed = useMapStore((s) => s.initialSeed);

  const zoomBy = (d: number) => {
    clearSuppressedIdle();
    if (map) map.setZoom((map.getZoom() ?? 12) + d);
  };
  const recenter = () => {
    if (typeof navigator !== 'undefined' && navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          panTo({ lat: pos.coords.latitude, lng: pos.coords.longitude }, 14),
        () => panTo(initialSeed, 13),
        { maximumAge: 60_000, timeout: 5000 },
      );
    } else {
      panTo(initialSeed, 13);
    }
  };

  return (
    <div className="flex flex-col gap-2">
      {zoom && (
        <>
          <MapBtn onClick={() => zoomBy(1)} label={t('zoomIn')}>
            <Plus className="h-[18px] w-[18px]" strokeWidth={2} />
          </MapBtn>
          <MapBtn onClick={() => zoomBy(-1)} label={t('zoomOut')}>
            <Minus className="h-[18px] w-[18px]" strokeWidth={2} />
          </MapBtn>
          <div className="h-1" />
        </>
      )}
      <MapBtn onClick={recenter} label={t('myLocation')} accent>
        <LocateFixed className="h-[17px] w-[17px]" strokeWidth={1.8} />
      </MapBtn>
    </div>
  );
}

/** Marker presentation is a local preference and never changes the map query or history. */
export function MarkerIconSwitch({ compact = false }: { compact?: boolean }) {
  const t = useTranslations('map');
  const mode = useMarkerStore((state) => state.mode);
  const setMode = useMarkerStore((state) => state.setMode);
  useEffect(() => useMarkerStore.getState().hydrate(), []);
  return (
    <div
      role="group"
      aria-label={t('markerMode')}
      className={cn(
        'flex shrink-0 border border-line2 bg-card shadow-[0_2px_8px_rgba(0,0,0,0.10)]',
        compact ? 'h-11 items-center overflow-hidden rounded-[14px]' : 'rounded-xl p-1 shadow-md',
      )}
    >
      {(['source', 'category'] as const).map((value) => {
        const active = mode === value;
        const labelKey = compact
          ? value === 'source'
            ? 'sourcesShort'
            : 'categoriesShort'
          : value === 'source'
            ? 'sources'
            : 'categories';
        if (compact) {
          return (
            <button
              type="button"
              key={value}
              aria-pressed={active}
              onClick={() => setMode(value)}
              className="flex min-h-11 items-center justify-center px-[3px] first:pl-1 last:pr-1"
            >
              <span
                className={cn(
                  'flex h-[34px] items-center justify-center whitespace-nowrap rounded-[10px] px-2.5 text-[11.5px] font-bold transition-colors',
                  active
                    ? 'bg-primary text-primary-foreground'
                    : 'text-ink2 hover:bg-bg2',
                )}
              >
                {t(labelKey)}
              </span>
            </button>
          );
        }
        return (
          <button
            type="button"
            key={value}
            aria-pressed={active}
            onClick={() => setMode(value)}
            className={cn(
              'min-h-11 whitespace-nowrap rounded-lg px-3 text-xs font-bold transition-colors',
              active
                ? 'bg-primary text-primary-foreground'
                : 'text-ink2 hover:bg-bg2',
            )}
          >
            {t(labelKey)}
          </button>
        );
      })}
    </div>
  );
}
