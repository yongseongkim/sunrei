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

test('buildMentionMediaList preserves every YouTube spot link, thumbnail, and timestamp in multi-video places', () => {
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
  assert.equal(list.showHeader, true);
  assert.equal(list.listKind, 'youtube');
  assert.equal(list.hasAnyRoadview, true);
  assert.equal(list.hasAnyLink, true);
  assert.equal(list.items.length, 3);

  assert.deepEqual(
    list.items.map((item) => [item.id, item.href, item.thumbnailUrl, item.timestampLabel, !!item.spot?.streetView]),
    [
      ['SS1', 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0', 'https://img.youtube.com/vi/W1Ncg2XQJKE/mqdefault.jpg', null, false],
      ['SS2', 'https://www.youtube.com/watch?v=Z-WNK7oHeOs', 'https://img.youtube.com/vi/Z-WNK7oHeOs/mqdefault.jpg', null, false],
      ['SS3', 'https://www.youtube.com/watch?v=Zyc8BukvOdQ&t=3', 'https://img.youtube.com/vi/Zyc8BukvOdQ/mqdefault.jpg', '0:03', true],
    ],
  );
  assert.ok(list.items.every((item) => item.isWideThumbnail));
  assert.ok(list.items.every((item) => item.galleryImages.length === 0));
});

test('buildMentionMediaList omits list header for a single spot and keeps Instagram carousel gallery', () => {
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
  const igSpot = {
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

  const list = buildMentionMediaList(igMention, [igSpot]);
  assert.equal(list.showHeader, false);
  assert.equal(list.listKind, 'instagram');
  assert.equal(list.hasAnyRoadview, false);
  assert.equal(list.items.length, 1);
  assert.equal(list.items[0].isWideThumbnail, false);
  assert.equal(list.items[0].thumbnailUrl, 'https://cdn.example/ig_1.jpg');
  assert.equal(list.items[0].galleryImages.length, 4);
});

test('buildMentionMediaList handles playlist-only fallback links, missing links, and empty spots', () => {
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
  const noLinkList = buildMentionMediaList(animeMention, [spotNoLink]);
  assert.equal(noLinkList.items[0].title, '1기');
  assert.equal(noLinkList.items[0].href, null);
  assert.equal(noLinkList.hasAnyLink, false);

  const playlistFallback = buildMentionMediaList(baseMention, []);
  assert.equal(playlistFallback.items.length, 1);
  assert.equal(playlistFallback.items[0].href, 'https://www.youtube.com/watch?v=W1Ncg2XQJKE&t=0');
  assert.equal(playlistFallback.items[0].thumbnailUrl, 'https://img.youtube.com/vi/W1Ncg2XQJKE/mqdefault.jpg');
});
