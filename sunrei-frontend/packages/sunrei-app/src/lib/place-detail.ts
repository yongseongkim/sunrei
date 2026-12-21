import type { MultiSizeImageDTO, PlaceMentionDTO, SunreiSpotDTO } from '@/dto';
import { fittedImageUrl } from '@/components/wf/source-meta';
import { linkKind, type LinkKind } from '@/lib/utils';

export interface YoutubeUrlInfo {
  videoId: string;
  thumbnailUrl: string;
  startSeconds: number | null;
}

export interface MentionMediaLink {
  href: string;
  kind: LinkKind;
  timestampLabel: string | null;
}

export interface MentionMediaThumbnail {
  shape: 'wide' | 'square';
  url: string | null;
}

export interface MentionMediaItem {
  id: string;
  title: string;
  link: MentionMediaLink | null;
  thumbnail: MentionMediaThumbnail | null;
  /** 단일 비-YouTube 소개에 사진이 2장 이상이면 정사각형 갤러리(최대 4장)로 표시하며, 첫 사진 중복을 막기 위해 thumbnail은 비운다. */
  galleryImages: MultiSizeImageDTO[];
  /** 저장된 로드뷰(`streetView`)가 있는 spot일 때만 값을 가진다. */
  roadviewSpot: SunreiSpotDTO | null;
}

export type MentionListKind = 'youtube' | 'instagram' | 'mixed';

export type MentionListLabelKey = 'relatedVideos' | 'relatedPosts' | 'relatedItems';

export type MentionListHintKey =
  | 'openOnYoutubeHint'
  | 'openOnInstagramHint'
  | 'openLinkHint'
  | 'openYoutubeWithRoadviewHint'
  | 'openWithRoadviewHint';

export interface MentionListHeader {
  labelKey: MentionListLabelKey;
  hintKey: MentionListHintKey | null;
}

export interface MentionListPresentation {
  items: MentionMediaItem[];
  header: MentionListHeader | null;
}

export const LINK_LABEL_KEY: Record<LinkKind, 'linkYoutube' | 'linkInstagram' | 'linkWeb'> = {
  youtube: 'linkYoutube',
  instagram: 'linkInstagram',
  web: 'linkWeb',
};

const LIST_LABEL_KEY: Record<MentionListKind, MentionListLabelKey> = {
  youtube: 'relatedVideos',
  instagram: 'relatedPosts',
  mixed: 'relatedItems',
};

const LIST_HINT_KEY: Record<MentionListKind, { plain: MentionListHintKey; roadview: MentionListHintKey }> = {
  youtube: { plain: 'openOnYoutubeHint', roadview: 'openYoutubeWithRoadviewHint' },
  instagram: { plain: 'openOnInstagramHint', roadview: 'openWithRoadviewHint' },
  mixed: { plain: 'openLinkHint', roadview: 'openWithRoadviewHint' },
};

const YOUTUBE_VIDEO_HOSTS = new Set([
  'youtube.com',
  'www.youtube.com',
  'm.youtube.com',
  'music.youtube.com',
  'youtube-nocookie.com',
  'www.youtube-nocookie.com',
]);

const YOUTUBE_SHORT_HOSTS = new Set(['youtu.be', 'www.youtu.be']);

/** 외부 링크로 열 수 있는 http/https 주소만 통과시킨다. */
export function safeExternalHref(url?: string | null): string | null {
  const trimmed = url?.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? trimmed : null;
  } catch {
    return null;
  }
}

function parseYoutubeTimestamp(raw?: string | null): number | null {
  if (!raw) return null;
  const trimmed = raw.trim().toLowerCase();
  if (/^\d+s?$/.test(trimmed)) {
    const value = Number.parseInt(trimmed, 10);
    return Number.isFinite(value) && value >= 0 ? value : null;
  }
  const match = /^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/.exec(trimmed);
  if (!match || (!match[1] && !match[2] && !match[3])) return null;
  const hours = match[1] ? Number.parseInt(match[1], 10) : 0;
  const minutes = match[2] ? Number.parseInt(match[2], 10) : 0;
  const seconds = match[3] ? Number.parseInt(match[3], 10) : 0;
  return hours * 3600 + minutes * 60 + seconds;
}

/**
 * 재생목록·채널 주소는 제외하고 실제 YouTube 영상 ID가 있는 주소만 파싱한다.
 * 썸네일은 검은 여백이 없는 16:9 mqdefault를 사용한다.
 */
export function parseYoutubeUrl(url?: string | null): YoutubeUrlInfo | null {
  const safe = safeExternalHref(url);
  if (!safe) return null;
  const parsed = new URL(safe);
  const host = parsed.hostname.toLowerCase();
  const parts = parsed.pathname.split('/').filter(Boolean);

  let videoId: string | null = null;
  if (YOUTUBE_SHORT_HOSTS.has(host)) {
    videoId = parts[0] ?? null;
  } else if (YOUTUBE_VIDEO_HOSTS.has(host)) {
    if (parsed.pathname === '/watch') {
      videoId = parsed.searchParams.get('v');
    } else if (parts[0] && ['embed', 'shorts', 'live'].includes(parts[0])) {
      videoId = parts[1] ?? null;
    }
  }

  if (!videoId || !/^[\w-]{11}$/.test(videoId)) return null;
  const startSeconds = parseYoutubeTimestamp(
    parsed.searchParams.get('t') ?? parsed.searchParams.get('start'),
  );
  return {
    videoId,
    thumbnailUrl: `https://img.youtube.com/vi/${videoId}/mqdefault.jpg`,
    startSeconds,
  };
}

/** 0초(영상 처음)는 생략하고 1초 이상인 시작 시각만 `m:ss` 또는 `h:mm:ss`로 바꾼다. */
export function formatVideoTimestamp(seconds?: number | null): string | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) return null;
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function buildItem(
  input: {
    id: string;
    title: string;
    sourceLink?: string | null;
    images: ReadonlyArray<MultiSizeImageDTO>;
    roadviewSpot: SunreiSpotDTO | null;
  },
  mention: PlaceMentionDTO,
  singleItem: boolean,
): MentionMediaItem {
  const href = safeExternalHref(input.sourceLink) ?? safeExternalHref(mention.sunreiLink);
  const kind = href ? linkKind(href) : null;
  const yt = kind === 'youtube' ? parseYoutubeUrl(href) : null;
  const link: MentionMediaLink | null =
    href && kind
      ? {
          href,
          kind,
          timestampLabel: yt ? formatVideoTimestamp(yt.startSeconds) : null,
        }
      : null;

  const candidateGallery =
    singleItem && kind !== 'youtube'
      ? (input.images.length > 0 ? input.images : mention.images).slice(0, 4)
      : [];
  const galleryImages = candidateGallery.length > 1 ? [...candidateGallery] : [];

  const spotImageUrl = fittedImageUrl(input.images[0], 56) ?? null;
  const fallbackMentionImageUrl = singleItem
    ? (fittedImageUrl(mention.images[0], 56) ?? null)
    : null;

  let thumbnail: MentionMediaThumbnail | null = null;
  if (galleryImages.length === 0) {
    if (kind === 'youtube') {
      thumbnail = {
        shape: 'wide',
        url: spotImageUrl ?? yt?.thumbnailUrl ?? fallbackMentionImageUrl,
      };
    } else {
      const squareUrl = spotImageUrl ?? fallbackMentionImageUrl;
      if (squareUrl || link) {
        thumbnail = { shape: 'square', url: squareUrl };
      }
    }
  }

  return {
    id: input.id,
    title: input.title.trim() || mention.sunreiTitle,
    link,
    thumbnail,
    galleryImages,
    roadviewSpot: input.roadviewSpot,
  };
}

function resolveListKind(
  items: ReadonlyArray<MentionMediaItem>,
  sourceType: PlaceMentionDTO['source']['type'],
): MentionListKind {
  const linkedKinds = items.map((item) => item.link?.kind).filter((k): k is LinkKind => k != null);
  if (linkedKinds.length > 0) {
    if (linkedKinds.every((k) => k === 'youtube')) return 'youtube';
    if (linkedKinds.every((k) => k === 'instagram')) return 'instagram';
    return 'mixed';
  }
  if (sourceType === 'YOUTUBE') return 'youtube';
  if (sourceType === 'INSTAGRAM') return 'instagram';
  return 'mixed';
}

/**
 * 같은 YouTube 영상 ID를 가리키는 spot이 중복되면 첫 항목만 남기고,
 * 중복된 spot에만 저장된 로드뷰(`streetView`)가 있으면 대표 항목에 연결한다.
 */
function deduplicateMentionSpots(
  spots: ReadonlyArray<SunreiSpotDTO>,
): Array<{ spot: SunreiSpotDTO; roadviewSpot: SunreiSpotDTO | null }> {
  const entries: Array<{ spot: SunreiSpotDTO; roadviewSpot: SunreiSpotDTO | null }> = [];
  const indexByVideoId = new Map<string, number>();

  for (const spot of spots) {
    const videoId = parseYoutubeUrl(spot.sourceLink)?.videoId ?? null;
    if (videoId == null) {
      entries.push({ spot, roadviewSpot: spot.streetView ? spot : null });
      continue;
    }
    const existingIndex = indexByVideoId.get(videoId);
    if (existingIndex === undefined) {
      indexByVideoId.set(videoId, entries.length);
      entries.push({ spot, roadviewSpot: spot.streetView ? spot : null });
    } else if (entries[existingIndex].roadviewSpot == null && spot.streetView) {
      entries[existingIndex].roadviewSpot = spot;
    }
  }

  return entries;
}

/**
 * 장소 상세에서 한 시리즈(Sunrei)가 이 장소를 다룬 모든 영상·게시물 항목을 정리한다.
 * spot별 개별 sourceLink를 유지하되 동일한 YouTube 영상 ID는 한 번만 표시하고, 로드뷰 저장 여부를 각 항목에 남긴다.
 */
export function buildMentionMediaList(
  mention: PlaceMentionDTO,
  spots: ReadonlyArray<SunreiSpotDTO>,
): MentionListPresentation {
  const deduped = deduplicateMentionSpots(spots);
  const items: MentionMediaItem[] =
    deduped.length > 0
      ? deduped.map(({ spot, roadviewSpot }) =>
          buildItem(
            {
              id: spot.id,
              title: spot.title,
              sourceLink: spot.sourceLink,
              images: spot.images ?? [],
              roadviewSpot,
            },
            mention,
            deduped.length === 1,
          ),
        )
      : [
          buildItem(
            {
              id: mention.spotId,
              title: mention.sunreiTitle,
              sourceLink: mention.sourceLink,
              images: [],
              roadviewSpot: null,
            },
            mention,
            true,
          ),
        ];

  if (items.length <= 1) {
    return { items, header: null };
  }

  const listKind = resolveListKind(items, mention.source.type);
  const hasAnyLink = items.some((item) => item.link !== null);
  const hasAnyRoadview = items.some((item) => item.roadviewSpot !== null);
  const hintKey = hasAnyLink
    ? LIST_HINT_KEY[listKind][hasAnyRoadview ? 'roadview' : 'plain']
    : null;

  return {
    items,
    header: {
      labelKey: LIST_LABEL_KEY[listKind],
      hintKey,
    },
  };
}
