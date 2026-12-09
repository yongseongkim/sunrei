import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'Sunrei — 성지순례 지도',
    short_name: 'Sunrei',
    description: '영화·드라마·애니메이션의 촬영지를 지도에서 탐색하세요.',
    start_url: '/',
    display: 'standalone',
    background_color: '#f8f6f0',
    theme_color: '#ffffff',
    icons: [
      {
        src: '/icon-192.png',
        sizes: '192x192',
        type: 'image/png',
      },
      {
        src: '/icon-512.png',
        sizes: '512x512',
        type: 'image/png',
      },
    ],
  };
}
