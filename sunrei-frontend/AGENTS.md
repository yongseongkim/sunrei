# Sunrei Frontend

Sunrei의 Next.js 앱 두 개를 담은 pnpm workspace다.

## 구성

- `packages/sunrei-app`: 지도에서 성지순례 장소를 찾는 public 앱이다.
- `packages/sunrei-admin`: Source와 Sunrei를 등록하고 공개하는 admin 앱이다.
  데스크톱 화면만 지원한다.
- 두 앱은 별개의 제품으로 보고 코드를 공유하지 않는다.
  비슷한 컴포넌트도 패키지마다 따로 둔다.
- 공통 스택은 Next.js 15 App Router, React 19, TypeScript, Tailwind CSS 3, shadcn/ui, TanStack Query, Google Maps JavaScript API다.
- public 앱의 화면 상태는 Zustand store에 두고, admin 폼은 react-hook-form과 zod 스키마(`src/lib/schemas.ts`)로 검증한다.

## API client

- API 계약은 repo 루트의 `sunrei-api/`에 있다.
  sunrei-app은 `app-api-spec.yaml`, sunrei-admin은 `admin-api-spec.yaml`을 쓴다.
- `pnpm codegen`이 OpenAPI Generator의 typescript-axios로 client와 DTO를 만든다.
  출력 디렉터리는 sunrei-app `src/dto/`, sunrei-admin `src/api/admin/`이며 git에 커밋한다.
- codegen은 출력 디렉터리를 지우고 다시 만들므로 생성 코드는 손으로 고치지 않는다.
  스펙을 고치고 codegen을 다시 돌린다.
- openapi-generator-cli는 generator jar를 실행하므로 codegen에는 Java가 필요하다.
- sunrei-server도 같은 스펙에서 DTO를 생성하므로 스펙을 바꾸면 양쪽을 함께 다시 생성한다.
- `POST /api/auth/google`과 `GET /api/auth/me`도 `app-api-spec.yaml`에 정의되어 있으며, 생성된 DTO(`GoogleAuthRequest`, `AuthResponse`, `UserDTO`)를 사용한다.

## 실행과 검증

pnpm 10을 쓴다.

```bash
pnpm install
pnpm dev:app
pnpm dev:admin
pnpm typecheck
pnpm lint
pnpm test
pnpm build
pnpm codegen
```

- 개발 서버는 sunrei-app이 3000번, sunrei-admin이 3001번 포트를 쓴다.
  `pnpm dev`는 둘을 함께 띄운다.
- `pnpm typecheck`, `pnpm lint`(`--max-warnings 0`), `pnpm test`, `pnpm build`, `pnpm codegen`은 CI(`.github/workflows/ci.yml`)에서도 모두 실행한다.
  두 앱 모두 `strict: true`이며 `next build` 중 ESLint와 타입 검사를 그대로 수행한다.
- 환경 변수는 각 패키지의 `.env.local`에 두며 이 파일은 git에 올리지 않는다.
- 두 앱 모두 `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY`, `NEXT_PUBLIC_GOOGLE_CLIENT_ID`를 읽는다.
  `NEXT_PUBLIC_API_URL`이 없으면 `http://localhost:3030`으로 요청한다.
- sunrei-admin은 `NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID`도 읽는다.
  AdvancedMarkerElement는 map ID가 있어야 그려지므로 값이 없으면 `DEMO_MAP_ID`를 쓴다.
- `NEXT_PUBLIC_*` 값은 빌드할 때 번들에 들어가므로 운영 이미지는 CI가 build arg로 값을 넣어 빌드한다.
- Google Maps API key에는 Maps JavaScript API, Places API, Geocoding API가 모두 켜져 있어야 한다.
  public 앱의 검색 자동완성, 위치 이동, 지도 영역 이름이 Places와 Geocoding을 쓴다.

## 로그인

- 두 앱 모두 Google Identity Services의 token client로 받은 access token을 `POST /api/auth/google`의 `accessToken` 필드에 담아 보낸다.
  서버는 이 값으로 Google userinfo를 조회한 뒤 JWT와 사용자 정보를 돌려준다.
- sunrei-app은 JWT와 사용자 정보를 localStorage에 둔다.
  로그인해야 쓸 수 있는 기능은 없다.
- sunrei-admin은 role이 admin인 사용자의 JWT만 `adminToken` cookie에 저장하고, 그 밖의 사용자는 `/forbidden`으로 보낸다.
- admin 화면 접근은 클라이언트(`AuthGuard`)가 cookie와 `/api/auth/me` 검증으로 확인하며, `/admin/*` API 권한은 서버가 JWT의 role로 확인한다. 401 응답 시 공유 `axiosInstance` 인터셉터가 쿠키를 비우고 `/login`으로 보낸다.

## sunrei-app

모든 화면을 지도 페이지 하나(`src/app/page.tsx`)에서 처리한다.
장소 상세, 채널 화면, Sunrei 미리보기는 route가 아니라 데스크톱 사이드바와 모바일·Fold 바텀시트 안에서 바뀌는 패널이다.
화면 폭은 `src/domain/layout.ts`에서 세 단계로 나눈다.
720px 미만(`mobile`)은 1줄(44px) 유동 상단 바와 전체 폭 드래그 하단 시트(`peek 64px` 시작, 상세·채널 미니 접기 `98px`)를 쓰고, 지도를 드래그하거나 상단 바를 위로 밀면 상단 32px 풀탭으로 접힌다.
720px 이상 1024px 미만(`fold`, Galaxy Z Fold·iPhone Duo 펼침 및 소형 태블릿 대응)은 중앙 힌지(50%)를 피해 좌측 상단 플로팅 검색 필(320px)과 좌측 도킹 드래그 하단 시트(`left 12px, width 320px`, `peek ↔ half ↔ full`을 `mobile`과 공유)를 쓰고, 우측 유효 지도 영역(`Focus Area`)을 기준으로 핀 포커싱(`fitBounds` 여백)과 지도 액션을 배치한다.
바텀시트의 드래그와 탭 접기·펼치기 영역(`isSheetHeaderDragTarget`)은 상단 핸들뿐 아니라 가게 이름·주소, 채널·시리즈 헤더, 미니 요약 바, 주변 목록 헤더(`[data-sheet-header]`)까지 포함하며 내부 버튼·링크 클릭은 그대로 유지한다.
1024px 이상(`desktop`)은 고정 408px 좌측 사이드바를 유지한다.
태그 필터와 로그인 모달(`SheetModal`, 상단 핸들 탭·하향 드래그·Escape 닫기 지원), 위치 권한 안내(`Onboarding`)는 `mobile`에서는 전체 폭 하단 시트·중앙 카드로, `fold`에서는 중앙 힌지를 피해 좌측 320px 축으로, `desktop`에서는 가운데 모달로 연다.
통합 검색(`UnifiedSearch`)도 `fold`에서는 좌상단 검색 필 자리의 좌측 320px 플로팅 패널로 열어 우측 지도 `Focus Area`를 가리지 않는다.
앱은 라이트 테마만 쓰며, 지도 핀, 별점, 영업 중 표시 색도 `globals.css` 토큰(`--pin`, `--pin-selected`, `--star`, `--success`)에서 가져온다.

Google Analytics 4는 `src/components/google-analytics.tsx`에서 측정 ID `G-P1ZJG3T51B`로 불러온다.
production 빌드에서만 활성화하며, 개발 서버와 admin에는 적용하지 않는다.
페이지 조회와 URL로 구분되는 패널 이동은 GA4 웹 스트림의 Enhanced measurement → Page views → Page changes based on browser history events를 켜서 집계한다.
중복 집계를 막기 위해 앱에서 `page_view`를 수동으로 보내지 않는다.

지도 상태는 두 기본 모드와 그 위에 겹치는 패널로 나뉜다.

- nearby 모드는 기본 모드다.
  지도 화면 영역(`swLat,swLng,neLat,neLng`) 안의 장소를 `GET /api/map`으로 가져온다.
  지도를 옮기면 "이 주변 검색" 버튼을 눌러야 새 영역을 불러오고, 지금 영역에 장소가 없으면 버튼 없이 바로 불러온다.
  버튼은 데스크톱에서는 가시 지도 아래 가운데, Fold에서는 우측 Focus Area 아래 가운데(로드뷰 창이 열려 있으면 상단 크롬 아래), 모바일에서는 유동 상단 바 바로 아래에 두고 시트를 끝까지 펼치면 숨긴다.
- source 모드는 검색이나 "주변 소스" 레일에서 Source를 고르면 들어간다.
  화면 영역과 관계없이 그 Source의 모든 장소를 `sourceIds`로 가져와 지도를 거기에 맞추고, 지도를 옮겨도 다시 불러오지 않는다.
  목록 자리에는 채널 화면이 보인다.
- Sunrei 미리보기(`ui-store`의 `videoPreview`)는 채널 화면에서 Sunrei를 고르거나 검색에서 영상을 고르면 열린다.
  그 Sunrei의 장소만 지도와 목록에 보여 준다.
- 장소 상세(`activePlaceId`)는 핀이나 카드를 누르면 열리고, 미리보기보다 우선해서 보인다.
  장소를 선택하면 목록을 다시 불러오지 않으면서(`mapCenter`·`pendingArea` 유지) 해당 핀을 유효 지도 영역(Focus Area) 중앙으로 최소 줌 15(이미 더 가까우면 현재 줌 유지)로 맞추고, 선택 핀에 강조 테두리와 이름 라벨을 표시한다.

동작 규칙은 다음과 같다.

- 거리 계산과 정렬 기준은 GPS가 아니라 지도 중심(`mapCenter`)이다.
  위치 권한은 처음 보여 줄 지도 위치만 정하고, 권한이 없으면 서울에서 시작한다.
- nearby와 source 모드의 PlaceCard는 서버가 언급을 묶고 정렬해서 내려준다.
  미리보기 목록만 Sunrei의 spot을 브라우저에서 장소별 카드로 묶는다.
  배너가 이미 Source와 시리즈를 보여 주므로, 미리보기 카드는 언급 대신 spot마다 회차 제목과 맥락 한 줄씩을 보여 주고 "이 시리즈에서 N번"으로 센다.
- 장소 상세의 각 시리즈(Sunrei) 블록은 대표 요약 한 문단을 위에 두고, 아래에 이 장소를 다룬 모든 spot의 관련 영상·게시물 리스트를 보여 준다(`src/lib/place-detail.ts`).
  각 행은 해당 spot의 `sourceLink`(없으면 Sunrei 링크)로 바로 이동하며, 같은 YouTube 영상 ID를 가리키는 중복 spot은 첫 항목만 남긴다.
  YouTube 영상 링크는 16:9 썸네일과 1초 이상 시작 시각을 함께 표시하고 비-YouTube 단일 소개의 다중 이미지는 정사각형 최대 4장으로 보여 준다.
  저장된 `streetView`가 있는 spot에만 행 우측에 로드뷰 버튼을 두며, 로드뷰가 없는 spot에는 별도 선택 버튼을 두지 않는다.
- 태그 필터는 서버에 다시 묻지 않고 이미 받은 장소를 브라우저에서 거른다.
  선택한 태그를 모두 가진 장소만 목록에 남기고, 지도에서는 나머지 핀을 흐리게 표시한다.
- 장소의 `isClosed`가 참이면 PlaceCard와 장소 상세의 이름 옆에 "폐업" 칩을 보여 준다.
- Sunrei는 화면에서 "시리즈"라고 부른다. YouTube 재생목록, Instagram 계정, 기사 시즌이 모두 Sunrei라 "영상"이 맞지 않기 때문이다.
  카드 눈썹은 Source가 하나면 "{n}번 소개됨", 둘 이상이면 "소스 {n}개가 소개"다.
- Source 타입 이름과 언급 링크 라벨도 번역 키(`sourceType.*`, `detail.link*`)로 보여 준다.
- URL query의 `sourceIds`, `tags`, `place`, `sunrei`, `search`로 deep link를 만든다.
  `search`가 있으면 검색 화면을 열며 그 값은 검색어다.
  채널·시리즈·장소 선택과 검색 열기는 `history.pushState`로 기록하고, 검색어·태그·지도 이동·시트 높이는 현재 기록만 갱신한다.
  같은 동작에서 여러 store가 바뀌어도 방문 기록은 한 번만 추가한다.
  브라우저 뒤로/앞으로와 앱의 뒤로 버튼은 같은 기록을 사용해 선택한 콘텐츠, 검색어, 필터, 지도 중심·줌·조회 영역, 목록 스크롤과 모바일 시트 높이를 복원한다.
  복원한 지도는 데이터가 늦게 도착해도 source·시리즈 자동 fit으로 다시 움직이지 않는다.
  직접 링크로 처음 들어와 이전 Sunrei 기록이 없으면 앱의 뒤로 버튼은 상위 화면으로 전환하고 현재 기록을 교체한다. 브라우저 뒤로가기는 서비스 진입 이전 페이지로 나갈 수 있다.
  Next.js의 방문 기록 데이터와 Sunrei가 관리하지 않는 query/hash는 보존한다.
  필터·로그인 팝업도 임시 방문 기록으로 열고, 뒤로·닫기·적용은 그 기록에서 돌아온다. 팝업을 닫거나 앞으로 다시 열어도 변경한 태그와 원래 화면의 위치는 유지한다.
- 지도 위 Sources/Categories 전환은 `marker-store`의 `sunrei.marker-mode.v1` localStorage 설정이다. 기본 source이며 기록·URL·태그·조회 범위를 바꾸지 않는다. 핀 DOM은 Place ID로 유지하면서 이미지·종류·좌표·선택·흐림을 갱신한다. 단일 출처는 실제 아바타, 여러 출처는 Source ID 중복을 뺀 숫자, 이미지 실패는 종류 SVG를 쓴다. 최소 44px 버튼과 소개 횟수의 접근성 이름을 제공한다.
- `activeSpotId`와 `streetViewOpen/Expanded/Camera`는 ui-store에 있다. Place 핀·카드 선택은 Spot 선택을 지우며, 개별 소개 선택만 유효한 저장 `streetView`를 연다. desktop과 fold는 지도 오른쪽 아래(fold는 280px 컴팩트 창), mobile은 선택한 소개 안에 한 뷰어를 둔다. 확대·닫기·파노라마 이동은 지도나 시트 상태를 바꾸지 않는다.
- `use-street-view`는 저장 ID를 StreetViewService로 검증한 뒤 공식 뷰어를 지연 생성한다. ID가 없거나 달라지면 닫고 안내하며, 공개 앱은 위치 기반 대체 조회를 하지 않는다. 언마운트 시 SDK listener·뷰어·ResizeObserver를 해제하고 늦은 응답을 무시한다.
- `place`·`spot`·`view=streetview`는 실제 공개 Place 상세의 spots로 검증한다. 잘못된 선택 정리는 현재 history를 교체한다. Spot 선택은 한 번 push, 보기·시점·확대·닫기는 replace이고 같은 Place의 소개 변경은 스크롤을 유지한다. 장소 상세의 앱 뒤로 버튼은 같은 Place 안의 spot 선택 이력을 건너뛰고 한 번에 상위 화면으로 돌아간다. 이전 version 1 snapshot에 새 필드가 없으면 닫힌 상태로 복원한다.
- 장소 상세·채널 화면·시리즈 미리보기는 로딩·조회 실패 중에도 뒤로 버튼을 유지하며, 404 및 조회 실패 시 한국어·영어 오류 안내와 재시도를 제공한다. Anime/TV/Other 채널 화면은 시놉시스가 있으면 함께 표시한다.
- locale은 URL 경로나 cookie 없이 `Accept-Language`로 정하고, 지원하지 않는 언어면 한국어로 보여 준다.
  문구와 페이지 메타데이터(`title`, `description`)는 `messages/ko.json`과 `messages/en.json`에서 불러온다.
- 장소 상세의 "Google 정보" 카드는 브라우저에서 Places Details를 직접 호출하며, 이 요청에는 Google 요금이 나간다.

코드 위치는 다음과 같다.

- `src/domain/map.ts`: 지도 모드·오버레이 타입, 패널 우선순위(`resolveActivePanel`), 태그 흐림 판정, 거리 계산·포맷, Google Maps 링크 생성, 미리보기 spot 묶기가 있다.
- `src/domain/layout.ts`: 3단계 뷰포트 배치 판정(`resolveLayoutMode`), 전역 시트 정렬(`resolveOverlayPlacement`), 유효 지도 영역 여백(`resolveMapFocusPadding`)과 카메라 보정(`offsetCenterForFocus`), 모바일·Fold 바텀시트 높이(`sheetSnapHeights`)와 수직 드래그·스냅 규칙이 있다.
- `src/stores/`: `map-store`는 모드, 불러온 영역, 지도 인스턴스를, `ui-store`는 `layoutMode`, 패널, 단일 `overlay`(필터/로그인), 미리보기를, `filter-store`는 선택한 태그를 가진다.
- `src/hooks/use-map.ts`: 지도와 상세 조회, 태그 필터 selector가 있다.
  deep link와 방문 기록 연결은 `use-deep-link.ts`, 기록·URL·뒤로가기 규칙은 `src/lib/navigation-history.ts`, Google Places와 Geocoding 호출(TanStack Query 캐시 포함)은 `use-google-places.ts`에 있다.
- `src/components/`: `map-view.tsx`는 OverlayView 핀을, `adaptive-top-bar.tsx`는 모바일 유동 상단 바와 Fold 좌측 검색 필을, `panels.tsx`는 검색, 장소 상세, 미리보기를 그린다.
  `source-channel.tsx`는 채널 화면, `desktop/`은 데스크톱 사이드바, `mobile/`은 모바일·Fold 공용 바텀시트(`PeekSheet`, `MiniPanelHeader`), `wf/`는 작은 공용 UI(`SheetModal`, `BrandMark` 포함)다.
- 브랜드 아이콘은 3단 접힌 지도 심볼을 쓰며, 웹 파비콘(`src/app/icon.svg`, `favicon.ico`)과 데스크톱 사이드바 헤더(`src/components/wf/BrandMark.tsx`)는 배경 없이 심볼만 표시한다.
  홈 화면 앱 아이콘(`src/app/apple-icon.png`, `src/app/manifest.ts`, `public/icon-192.png`, `public/icon-512.png`)은 흰 배경(`#FFFFFF`) 여백 안에 심볼을 배치한다.
- `/dev`는 개발 환경에서만 열리는 PlaceCard 시각 확인 페이지다(`NODE_ENV === 'production'`에서는 404).

## sunrei-admin

- 메뉴는 Content(`/sunreis`), Channels / Sources(`/sources`), Places(`/places`), Tags(`/tags`)이며 `/`는 `/sunreis`로 보낸다.
  사이드바는 접으면 아이콘 줄로 남고(`collapsible="icon"`), 상단 바에 "Sunrei Admin › 화면" 경로를 보여 준다.
- 브라우저 탭에서 공개 앱과 구분하도록 어드민 아이콘(`src/app/icon.svg`, `favicon.ico`, `apple-icon.png`)과 사이드바 헤더(`src/components/app-sidebar.tsx`)는 같은 3단 지도 심볼에 슬레이트-인디고 그라데이션을 쓴다.
  웹 파비콘과 사이드바는 배경 없이 심볼만 쓰고, `apple-icon.png`만 흰 배경 여백을 둔다.
- 어드민은 Tailwind 3.4를 쓴다. `tests/tailwind-v3-syntax.test.mjs`가 Tailwind 4 전용 문법(`w-(--var)`, `size-8!`, `--spacing()` 등) 유입을 `pnpm test`에서 차단한다.
  `aria-invalid:` 변형은 3.4에 없어서 `tailwind.config.ts`의 plugin으로 정의해 두었으므로, 오류 칸은 `aria-invalid`만 붙이면 빨간 테두리가 된다.
- Source 타입 메타데이터(`SOURCE_TYPE_META`, `isLinkOutSource`)는 `src/lib/source-types.ts` 한 곳에서 관리하며, `tests/schemas.test.mjs`가 OpenAPI `SourceType` enum 및 zod 스키마 계약을 검증한다.
- 목록 화면(Content, Sources, Places)은 카드 하나에 행을 구분선으로 나눈다.
- Content는 최근 등록순이 기본이며, 최근 수정순·제목순을 `sort` query로 선택한다. 서버에서 타입 필터와 정렬을 적용한 뒤 페이지를 나누고, 화면은 `nextToken`이 있으면 Load more로 다음 페이지를 이어 받는다. 동률은 ID 내림차순으로 고정한다.
  각 행에 등록일을, 최근 수정순에서는 수정일을 표시한다. 정렬도 다른 목록 조건과 함께 새로고침·편집 후 복귀에서 복원한다.
- Content 썸네일은 Sunrei 이미지 → spot 이미지 → Sunrei·spot의 YouTube 영상 썸네일 → Source 포스터/프로필 순으로 찾는다. 재생목록·채널 URL을 영상 ID로 추정하지 않는다. 이미지 로딩에 실패하면 다음 후보를 시도하고, 모두 없으면 No image를 표시한다.
  YouTube 플레이리스트는 수집기가 해당 플레이리스트의 실제 표지를 Sunrei 이미지에 저장하므로 이 표지를 우선 표시한다.
  플레이리스트 표지는 수집기가 이미지 업로드 API로 S3에 저장하고, 반환된 크기별 URL과 실제 너비·높이를 함께 기록한다. 96×54 목록에서는 2배 해상도를 덮는 가장 작은 이미지(보통 200px)를 선택한다. 기존 YouTube URL 표지도 `playlist_covers.py`로 이전할 수 있다.
- 목록의 검색어는 `q`, Content의 공개 상태·타입은 `status`·`type`, Tags의 페이지 번호는 `page` query에 저장한다. 검색·필터는 현재 기록을 교체하고, 페이지 이동은 기록을 추가한다. 브라우저 뒤로·앞으로와 새로고침은 URL에서 조건을 복원한다.
  목록을 다시 조회하는 동안에도 검색창과 필터는 유지한다.
- 목록에서 편집·생성·태그 상세를 열면 `returnTo`에 목록 URL을 보존한다. 저장·취소·목록으로 돌아가기는 실제 목록에서 들어온 기록이면 뒤로 이동하고, 직접 링크로 진입했으면 해당 목록으로 현재 기록을 교체한다. `returnTo`는 같은 앱의 해당 목록 경로만 허용한다.
  URL·페이지 번호·복귀 규칙은 `src/lib/list-navigation.ts`, React 연결은 `src/lib/hooks/use-list-navigation.ts`에 있다.
  `pnpm --filter sunrei-admin test`가 query 갱신, 페이지 번호와 목록 복귀를 검증한다.
- Sunrei 폼(`src/components/SunreiForm.tsx`, `src/components/sunrei-form/`)은 Source, 공개 상태, 요약, 이미지, spot 목록을 한 요청으로 저장한다.
  요청에서 빠진 기존 spot은 서버가 삭제한다.
  spot 배열 순서가 서버의 표시 순서로 저장되며, 조회 시에도 같은 순서로 돌아온다.
- spot의 장소는 `PlaceSearchModal`에서 Google Places 검색, 좌표 입력, 지도 클릭 중 하나로 고른다.
  검색 결과나 지도의 가게 아이콘으로 고르면 Google place ID도 저장해, 서버의 장소 중복 판정과 앱의 Google 정보 카드에 쓴다.
  빈 곳 클릭과 좌표 입력은 Google place ID 없이 저장한다.
  좌표는 지도나 좌표 탭으로만 정하고, 이름과 주소는 추가하기 전에 고칠 수 있다(브라우저가 영어면 Google 결과가 영어 이름으로 들어온다).
- 저장할 때 spot마다 제목, 장소, 링크 형식을 검사해, 오류가 있는 spot 카드에 빨간 테두리와 필드별 문구를 보이고 Save 옆에 오류 spot 수를 보인다.
  오른쪽 지도의 핀 번호는 spot 목록 번호와 같다.
- 공개 상태는 `published` 값으로 보내고 `published_at`은 서버가 정한다.
  공개된 Sunrei를 다시 저장해도 처음 공개한 시각이 유지되고, 공개를 해제하면 `published_at`을 지운다.
- 이미지는 `/admin/images/*` API로 서버에 올리며 Sunrei당 10장, spot당 5장까지다.
- 태그는 spot에 붙는다.
  폼에서 없는 태그를 입력하면 한국어와 영어 라벨을 모두 입력값으로 만들고, 영어 번역은 Tags 화면에서 고친다.
  Tags 화면의 New Tag로 두 라벨을 넣어 만들 수도 있으며, 목록은 전체를 받아 브라우저에서 번호 페이지로 나눈다.
- YouTube와 Instagram Source는 `externalUrl`(채널이나 프로필 주소)이 필수다.
  Instagram Source의 아바타는 수집 스크립트가 넣은 프로필 사진 사본이라 폼에서 올리지 않고(`instagram_accounts.py update --refresh-picture`로 갱신), 포스터 업로드는 TV/Anime/Other에만 있다.
- spot 카드의 썸네일은 링크가 YouTube면 영상 썸네일, 아니면 spot의 첫 이미지(Instagram 게시물 이미지 등)다.
- Places 화면에서 장소를 폐업으로 바꾸거나 되돌리고, Edit 시트에서 이름, 주소, 좌표, Google place ID, 폐업 사유, 메모를 고친다(`PATCH /admin/places/{id}`).
  폐업은 장소 단위라 그 장소를 가리키는 모든 spot에 함께 보이며, 오류가 아니라 기록 상태라 앱과 같은 중립 외곽선 배지로 보인다.

- Spot의 Edit Roadview는 저장된 Spot이고 Place·sourceLink의 미저장 변경이 없을 때만 연다. `StreetViewEditor`는 저장 상태·revision·재검토 사유를 조회하고, 필요하면 명시적으로 연 편집기에서만 OUTDOOR 50m 탐색을 한다. 지도 클릭·좌표로 검색 기준점을 지정하고, ready 상태의 시점만 별도 PATCH로 저장·삭제한다. 409는 최신 설정과 Spot을 다시 읽되 로컬 POV는 유지한다.
- `streetViewApi`는 생성된 SunreisApi에 admin bearer token을 전달한다. 시점 저장은 Sunrei 전체 PUT을 하지 않으며 Sunrei 폼의 미저장 내용을 초기화하지 않는다.
- PlaceSearchModal은 새 장소의 category를 받으며, Places의 PlaceEditSheet는 기존 장소 category를 명시적으로 수정한다. 기존 장소를 재사용하는 Spot 저장에서는 category를 바꾸지 않는다.
