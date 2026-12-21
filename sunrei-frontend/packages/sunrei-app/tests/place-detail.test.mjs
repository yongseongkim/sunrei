import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const SRC_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src');
const moduleCache = new Map();

function loadTsModule(absPath) {
  if (moduleCache.has(absPath)) return moduleCache.get(absPath).exports;
  const source = readFileSync(absPath, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  });
  const cjsModule = { exports: {} };
  moduleCache.set(absPath, cjsModule);
  const localRequire = (specifier) => {
    if (specifier.startsWith('@/') || specifier.startsWith('./') || specifier.startsWith('../')) {
      const base = specifier.startsWith('@/')
        ? path.join(SRC_ROOT, specifier.slice(2))
        : path.resolve(path.dirname(absPath), specifier);
      for (const candidate of [base, `${base}.ts`, `${base}.tsx`, path.join(base, 'index.ts')]) {
        if (existsSync(candidate)) return loadTsModule(candidate);
      }
    }
    return require(specifier);
  };
  new Function('require', 'module', 'exports', outputText)(localRequire, cjsModule, cjsModule.exports);
  return cjsModule.exports;
}

const {
  parseYoutubeUrl,
  formatVideoTimestamp,
  safeExternalHref,
  buildMentionMediaList,
} = loadTsModule(path.join(SRC_ROOT, 'lib/place-detail.ts'));

const basePlace = {
  id: 'P1',
  name: 'Hirokiya Roppongi',
  latitude: 35.662,
  longitude: 139.734,
  isClosed: false,
};

const baseSource = {
  id: 'SRC1',
  type: 'YOUTUBE',
  name: '공간 탐닉 Space Tamnik',
};

const baseMention = {
  source: baseSource,
  sunreiId: 'SR1',
  sunreiTitle: '도쿄 탐닉',
  spotId: 'SS1',
  context: '도쿄 롯폰기 야키니쿠 전문점 요약',
  sunreiLink: 'https://www.youtube.com/playlist?list=PL0rnkkyLiIH-dt8Af3Fixb5gUCk0g3c58',
  sourceLink: 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0',
  images: [
    {
      images: [
        { url: 'https://cdn.example/playlist_800.jpg', width: 800, height: 450 },
        { url: 'https://cdn.example/playlist_200.jpg', width: 200, height: 113 },
      ],
    },
  ],
  tags: [],
};

test('parseYoutubeUrl extracts video ID, 16:9 thumbnail, and start seconds across URL formats', () => {
  assert.deepEqual(parseYoutubeUrl('https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0'), {
    videoId: 'W1Ncg2XQJKE',
    thumbnailUrl: 'https://img.youtube.com/vi/W1Ncg2XQJKE/mqdefault.jpg',
    startSeconds: 0,
  });
  assert.deepEqual(parseYoutubeUrl('https://www.youtube.com/watch?v=8lNtuntDK68&t=2'), {
    videoId: '8lNtuntDK68',
    thumbnailUrl: 'https://img.youtube.com/vi/8lNtuntDK68/mqdefault.jpg',
    startSeconds: 2,
  });
  assert.deepEqual(parseYoutubeUrl('https://youtu.be/b14i1a8Pd_8?t=1h2m3s'), {
    videoId: 'b14i1a8Pd_8',
    thumbnailUrl: 'https://img.youtube.com/vi/b14i1a8Pd_8/mqdefault.jpg',
    startSeconds: 3723,
  });
  assert.deepEqual(parseYoutubeUrl('https://m.youtube.com/shorts/Z-WNK7oHeOs?start=95'), {
    videoId: 'Z-WNK7oHeOs',
    thumbnailUrl: 'https://img.youtube.com/vi/Z-WNK7oHeOs/mqdefault.jpg',
    startSeconds: 95,
  });
  assert.equal(parseYoutubeUrl('https://www.youtube.com/playlist?list=PL0rnkkyLiIH-dt8Af3Fixb5gUCk0g3c58'), null);
  assert.equal(parseYoutubeUrl('https://www.youtube.com/@space_tamnik'), null);
  assert.equal(parseYoutubeUrl('https://evil-youtube.com/watch?v=W1Ncg2XQJKE'), null);
  assert.equal(parseYoutubeUrl('javascript:alert(1)'), null);
});

test('formatVideoTimestamp hides zero/invalid values and formats mm:ss and hh:mm:ss', () => {
  assert.equal(formatVideoTimestamp(null), null);
  assert.equal(formatVideoTimestamp(undefined), null);
  assert.equal(formatVideoTimestamp(0), null);
  assert.equal(formatVideoTimestamp(-3), null);
  assert.equal(formatVideoTimestamp(2), '0:02');
  assert.equal(formatVideoTimestamp(65), '1:05');
  assert.equal(formatVideoTimestamp(3661), '1:01:01');
});

test('safeExternalHref allows only http and https URLs', () => {
  assert.equal(safeExternalHref('https://www.youtube.com/watch?v=W1Ncg2XQJKE'), 'https://www.youtube.com/watch?v=W1Ncg2XQJKE');
  assert.equal(safeExternalHref('  http://example.com/a  '), 'http://example.com/a');
  assert.equal(safeExternalHref('javascript:alert(1)'), null);
  assert.equal(safeExternalHref('data:text/html,hi'), null);
  assert.equal(safeExternalHref(''), null);
});

test('buildMentionMediaList preserves every YouTube spot link, thumbnail, timestamp, and Roadview guard', () => {
  const spots = [
    {
      id: 'SS1',
      sunreiId: 'SR1',
      title: '도쿄에서 소간을 주문하면 생기는 일',
      context: '소간 요약',
      sourceLink: 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0',
      images: [],
      place: basePlace,
      tags: [],
      streetView: null,
    },
    {
      id: 'SS2',
      sunreiId: 'SR1',
      title: '일본 스테이크의 3단계',
      context: '스테이크 요약',
      sourceLink: 'https://www.youtube.com/watch?v=Z-WNK7oHeOs',
      images: [],
      place: basePlace,
      tags: [],
      streetView: null,
    },
    {
      id: 'SS3',
      sunreiId: 'SR1',
      title: '도쿄에서 육회를 주문하면 생기는 일',
      context: '육회 요약',
      sourceLink: 'https://www.youtube.com/watch?v=Zyc8BukvOdQ&t=3',
      images: [],
      place: basePlace,
      tags: [],
      streetView: { panoramaId: 'pano-1', heading: 120, pitch: 0, zoom: 1, reviewedAt: '2026-11-01T00:00:00Z' },
    },
  ];

  const list = buildMentionMediaList(baseMention, spots);
  assert.deepEqual(list.header, {
    labelKey: 'relatedVideos',
    hintKey: 'openYoutubeWithRoadviewHint',
  });
  assert.equal(list.items.length, 3);

  assert.deepEqual(
    list.items.map((item) => [
      item.id,
      item.link,
      item.thumbnail,
      item.roadviewSpot?.id ?? null,
      item.galleryImages.length,
    ]),
    [
      [
        'SS1',
        { href: 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0', kind: 'youtube', timestampLabel: null },
        { shape: 'wide', url: 'https://img.youtube.com/vi/W1Ncg2XQJKE/mqdefault.jpg' },
        null,
        0,
      ],
      [
        'SS2',
        { href: 'https://www.youtube.com/watch?v=Z-WNK7oHeOs', kind: 'youtube', timestampLabel: null },
        { shape: 'wide', url: 'https://img.youtube.com/vi/Z-WNK7oHeOs/mqdefault.jpg' },
        null,
        0,
      ],
      [
        'SS3',
        { href: 'https://www.youtube.com/watch?v=Zyc8BukvOdQ&t=3', kind: 'youtube', timestampLabel: '0:03' },
        { shape: 'wide', url: 'https://img.youtube.com/vi/Zyc8BukvOdQ/mqdefault.jpg' },
        'SS3',
        0,
      ],
    ],
  );

  // Without Roadview on any spot, the header hint points straight to YouTube.
  const withoutRv = buildMentionMediaList(baseMention, spots.slice(0, 2));
  assert.deepEqual(withoutRv.header, {
    labelKey: 'relatedVideos',
    hintKey: 'openOnYoutubeHint',
  });
});

test('buildMentionMediaList omits row thumbnail when single Instagram carousel renders galleryImages', () => {
  const igImages = [1, 2, 3, 4, 5].map((n) => ({
    images: [{ url: `https://cdn.example/ig_${n}.jpg`, width: 400, height: 400 }],
  }));
  const igMention = {
    ...baseMention,
    source: { id: 'SRC2', type: 'INSTAGRAM', name: 'tokyo_gourmet' },
    sunreiId: 'SR2',
    sunreiTitle: '도쿄 맛집',
    sunreiLink: 'https://www.instagram.com/tokyo_gourmet/',
    sourceLink: 'https://www.instagram.com/p/abc123/',
    images: igImages,
  };
  const igSpot1 = {
    id: 'SS_IG1',
    sunreiId: 'SR2',
    title: '롯폰기 야키니쿠 추천',
    context: '매직 레바 후기',
    sourceLink: 'https://www.instagram.com/p/abc123/',
    images: igImages,
    place: basePlace,
    tags: [],
    streetView: null,
  };
  const igSpot2 = {
    ...igSpot1,
    id: 'SS_IG2',
    title: '런치 덮밥 웨이팅 정리',
    sourceLink: 'https://www.instagram.com/reel/def456/',
    images: [igImages[1]],
  };

  // Single carousel post: gallery strip carries up to 4 photos, so row thumbnail stays null to avoid duplicating photo #1.
  const singleCarousel = buildMentionMediaList(igMention, [igSpot1]);
  assert.equal(singleCarousel.header, null);
  assert.equal(singleCarousel.items[0].thumbnail, null);
  assert.equal(singleCarousel.items[0].galleryImages.length, 4);
  assert.deepEqual(singleCarousel.items[0].link, {
    href: 'https://www.instagram.com/p/abc123/',
    kind: 'instagram',
    timestampLabel: null,
  });

  // Single-photo Instagram post keeps square row thumbnail and no redundant gallery strip.
  const singlePhoto = buildMentionMediaList(igMention, [igSpot2]);
  assert.deepEqual(singlePhoto.items[0].thumbnail, { shape: 'square', url: 'https://cdn.example/ig_2.jpg' });
  assert.equal(singlePhoto.items[0].galleryImages.length, 0);

  // Multi-post Instagram list shows header and per-post square thumbnails without gallery strips.
  const multiPost = buildMentionMediaList(igMention, [igSpot1, igSpot2]);
  assert.deepEqual(multiPost.header, {
    labelKey: 'relatedPosts',
    hintKey: 'openOnInstagramHint',
  });
  assert.deepEqual(multiPost.items[0].thumbnail, { shape: 'square', url: 'https://cdn.example/ig_1.jpg' });
  assert.deepEqual(multiPost.items[1].thumbnail, { shape: 'square', url: 'https://cdn.example/ig_2.jpg' });
  assert.equal(multiPost.items[0].galleryImages.length, 0);
});

test('buildMentionMediaList handles playlist-only fallback cover, linkless spots, and empty spots', () => {
  // Single YouTube spot without sourceLink falls back to playlist sunreiLink and uses mention playlist cover.
  const playlistOnlySpot = {
    id: 'SS_PL',
    sunreiId: 'SR1',
    title: '도쿄 탐닉 하이라이트',
    context: null,
    sourceLink: null,
    images: [],
    place: basePlace,
    tags: [],
    streetView: null,
  };
  const playlistOnly = buildMentionMediaList(baseMention, [playlistOnlySpot]);
  assert.equal(playlistOnly.header, null);
  assert.deepEqual(playlistOnly.items[0].link, {
    href: baseMention.sunreiLink,
    kind: 'youtube',
    timestampLabel: null,
  });
  assert.deepEqual(playlistOnly.items[0].thumbnail, {
    shape: 'wide',
    url: 'https://cdn.example/playlist_200.jpg',
  });

  // Unsafe or absent links produce link: null and thumbnail: null (no empty placeholder box).
  const spotNoLink = {
    id: 'SS_NOLINK',
    sunreiId: 'SR3',
    title: '  ',
    context: null,
    sourceLink: 'javascript:alert(1)',
    images: [],
    place: basePlace,
    tags: [],
    streetView: null,
  };
  const animeMention = {
    ...baseMention,
    source: { id: 'SRC3', type: 'ANIME', name: 'Sample Anime' },
    sunreiId: 'SR3',
    sunreiTitle: '1기',
    sunreiLink: null,
    sourceLink: null,
    images: [],
  };
  const noLinkMulti = buildMentionMediaList(animeMention, [spotNoLink, { ...spotNoLink, id: 'SS_NOLINK2', title: '2화' }]);
  assert.deepEqual(noLinkMulti.header, { labelKey: 'relatedItems', hintKey: null });
  assert.equal(noLinkMulti.items[0].title, '1기');
  assert.equal(noLinkMulti.items[0].link, null);
  assert.equal(noLinkMulti.items[0].thumbnail, null);

  // Empty spots array falls back to mention itself and still resolves the YouTube video thumbnail.
  const emptyFallback = buildMentionMediaList(baseMention, []);
  assert.equal(emptyFallback.header, null);
  assert.equal(emptyFallback.items.length, 1);
  assert.deepEqual(emptyFallback.items[0].link, {
    href: 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0',
    kind: 'youtube',
    timestampLabel: null,
  });
  assert.deepEqual(emptyFallback.items[0].thumbnail, {
    shape: 'wide',
    url: 'https://img.youtube.com/vi/W1Ncg2XQJKE/mqdefault.jpg',
  });
});

test('buildMentionMediaList deduplicates spots sharing the same YouTube video ID while preserving Roadview and non-YouTube spots', () => {
  const dupSpot1 = {
    id: 'SS_DUP_1',
    sunreiId: 'SR1',
    title: '일본 가면 반드시 가봐야 할 카페들 총정리했습니다.',
    context: '2024 SCAJ 설명',
    sourceLink: 'https://www.youtube.com/watch?v=xKlYTIp33qc&t=489',
    images: [],
    place: basePlace,
    tags: [],
    streetView: null,
  };
  const dupSpot2 = {
    ...dupSpot1,
    id: 'SS_DUP_2',
    sourceLink: 'https://youtu.be/xKlYTIp33qc?t=500',
    streetView: { panoramaId: 'pano-dup', heading: 90, pitch: 0, zoom: 1, reviewedAt: '2026-12-01T00:00:00Z' },
  };
  const otherVideo = {
    ...dupSpot1,
    id: 'SS_OTHER',
    title: '일본 커피여행 2부',
    sourceLink: 'https://www.youtube.com/watch?v=XXQ_aMRvupM&t=14',
  };

  // Two spots pointing to the same video collapse to one item, hide the multi-video header, and retain Roadview.
  const singleCollapsed = buildMentionMediaList(baseMention, [dupSpot1, dupSpot2]);
  assert.equal(singleCollapsed.header, null);
  assert.equal(singleCollapsed.items.length, 1);
  assert.equal(singleCollapsed.items[0].id, 'SS_DUP_1');
  assert.equal(singleCollapsed.items[0].roadviewSpot?.id, 'SS_DUP_2');

  // Same video plus another distinct video keeps 2 items with Roadview hint intact.
  const multiDeduped = buildMentionMediaList(baseMention, [dupSpot1, dupSpot2, otherVideo]);
  assert.deepEqual(multiDeduped.header, {
    labelKey: 'relatedVideos',
    hintKey: 'openYoutubeWithRoadviewHint',
  });
  assert.deepEqual(
    multiDeduped.items.map((item) => item.id),
    ['SS_DUP_1', 'SS_OTHER'],
  );
  assert.equal(multiDeduped.items[0].roadviewSpot?.id, 'SS_DUP_2');
  assert.equal(multiDeduped.items[1].roadviewSpot, null);

  // Two linkless spots falling back to a single-video sunreiLink are NOT deduplicated.
  const singleVideoMention = {
    ...baseMention,
    sunreiLink: 'https://www.youtube.com/watch?v=xKlYTIp33qc',
  };
  const linklessA = { ...dupSpot1, id: 'SS_NL1', title: '장면 1', sourceLink: null };
  const linklessB = { ...dupSpot1, id: 'SS_NL2', title: '장면 2', sourceLink: null };
  const keptLinkless = buildMentionMediaList(singleVideoMention, [linklessA, linklessB]);
  assert.equal(keptLinkless.items.length, 2);
});
