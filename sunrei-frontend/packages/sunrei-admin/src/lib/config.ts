export const config = {
  api: {
    baseUrl: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:3030',
  },
  auth: {
    tokenCookie: 'adminToken',
    googleClientId: process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || '',
  },
  googleMaps: {
    apiKey: process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY || '',
    mapId: process.env.NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID || 'DEMO_MAP_ID',
  },
} as const;

if (typeof window !== 'undefined' && !config.googleMaps.apiKey) {
  console.warn('Google Maps API key is not configured. Map features will not work.');
}
