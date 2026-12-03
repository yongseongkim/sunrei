'use client';

import { config } from '@/lib/config';
import { Wrapper, Status } from '@googlemaps/react-wrapper';
import React, { useEffect, useRef, useState } from 'react';

interface MapProps {
  center: { lat: number; lng: number };
  zoom: number;
  onClick?: (e: google.maps.MapMouseEvent) => void;
  onLoad?: (map: google.maps.Map) => void;
  style?: React.CSSProperties;
  markers?: Array<{
    position: { lat: number; lng: number };
    title?: string;
  }>;
}

const MapComponent: React.FC<MapProps> = ({
  center,
  zoom,
  onClick,
  onLoad,
  style,
  markers = [],
}) => {
  const ref = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<google.maps.Map>();
  const markersRef = useRef<google.maps.marker.AdvancedMarkerElement[]>([]);
  const onClickRef = useRef(onClick);
  const onLoadRef = useRef(onLoad);

  useEffect(() => {
    onClickRef.current = onClick;
  }, [onClick]);

  useEffect(() => {
    onLoadRef.current = onLoad;
  }, [onLoad]);

  useEffect(() => {
    if (!ref.current || map) return;

    const newMap = new google.maps.Map(ref.current, {
      center,
      zoom,
      disableDefaultUI: false,
      zoomControl: true,
      mapTypeControl: true,
      scaleControl: true,
      streetViewControl: true,
      rotateControl: false,
      fullscreenControl: true,
      // AdvancedMarkerElement는 map ID가 있는 지도에만 그려진다.
      mapId: config.googleMaps.mapId,
    });

    setMap(newMap);
    onLoadRef.current?.(newMap);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!map) return;
    const listener = map.addListener('click', (e: google.maps.MapMouseEvent) => {
      onClickRef.current?.(e);
    });
    return () => {
      google.maps.event.removeListener(listener);
    };
  }, [map]);

  useEffect(() => {
    if (!map) return;

    markersRef.current.forEach((marker) => {
      marker.map = null;
    });
    markersRef.current = [];

    markers.forEach(({ position, title }) => {
      const markerElement = document.createElement('div');
      markerElement.style.width = '24px';
      markerElement.style.height = '24px';
      markerElement.style.borderRadius = '50%';
      markerElement.style.backgroundColor = 'var(--pantone-cornflower-blue)';
      markerElement.style.border = '3px solid white';
      markerElement.style.boxShadow = '0 2px 6px rgba(0, 0, 0, 0.3)';
      markerElement.style.cursor = 'pointer';

      const marker = new google.maps.marker.AdvancedMarkerElement({
        position,
        map,
        title,
        content: markerElement,
      });
      markersRef.current.push(marker);
    });

    return () => {
      markersRef.current.forEach((marker) => {
        marker.map = null;
      });
      markersRef.current = [];
    };
  }, [map, markers]);

  return <div ref={ref} style={{ width: '100%', height: '100%', ...style }} />;
};

interface GoogleMapProps extends MapProps {
  apiKey: string;
}

export const GoogleMap: React.FC<GoogleMapProps> = ({
  apiKey,
  ...mapProps
}) => {
  const render = (status: Status) => {
    switch (status) {
      case Status.FAILURE:
        return (
          <div className="flex items-center justify-center h-full text-red-500">
            Error loading map
          </div>
        );
      case Status.SUCCESS:
        return <MapComponent {...mapProps} />;
      default:
        return (
          <div className="flex items-center justify-center h-full">
            Loading map...
          </div>
        );
    }
  };

  return <Wrapper apiKey={apiKey} render={render} libraries={['places', 'marker']} />;
};

export default GoogleMap;
