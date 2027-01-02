# Project Sunrei

Sunrei는 영화, 드라마, 애니메이션, YouTube 영상, Instagram 게시물 등의 촬영지나 배경이 된 장소를 찾아가는 '성지순례' 여행을 위한 지도 기반 웹 애플리케이션이다.

도메인 관련 코드를 변경할 때, 해당 내용을 설명하는 AGENTS.md가 있다면 함께 업데이트한다.

## 구성

- `sunrei-server/`: Ktor, Exposed, PostgreSQL + PostGIS로 만든 API 서버다.
  공개 API `/api/*`, 어드민 API `/admin/*`, 로그인 API `/api/auth/*`를 제공한다.
  실행 방법과 서버 규칙은 `sunrei-server/README.md`에 있다.
- `sunrei-frontend/`: Next.js pnpm workspace다.
  `packages/sunrei-app`은 공개 지도 앱이고, `packages/sunrei-admin`은 콘텐츠를 관리하는 어드민이다.
  두 앱은 코드를 공유하지 않으며, 상세 규칙은 `sunrei-frontend/AGENTS.md`에 있다.
- `sunrei-api/`: OpenAPI 3.0 명세다.
  `app-api-spec.yaml`은 공개 API, `admin-api-spec.yaml`은 어드민 API이며, 서버와 프론트엔드 DTO는 모두 이 명세에서 생성한다.
- `deploy/`: Dockerfile, Helm chart, SOPS로 암호화한 Secret이 있다.
  배포 절차는 `deploy/README.md`에 있다.
- `scripts/release.sh`, `scripts/check-helm-versions.sh`, `.github/workflows/ci.yml`: 릴리스 태그 생성, Helm 버전 일치 검사, PR/push CI 워크플로다.
- `.claude/scripts/common/`, `.claude/scripts/youtube/`, `.claude/scripts/instagram/`, `.agents/skills/`: YouTube 영상과 Instagram 게시물에서 장소를 수집하는 공통 패키지·스크립트와 스킬이다.

## API 명세와 코드 생성

API를 바꿀 때는 `sunrei-api/`의 명세를 먼저 고치고 DTO를 다시 생성한다.

- 서버: `cd sunrei-server && ./gradlew generateProtocols`가 `build/generated-app`, `build/generated-admin`에 Kotlin DTO를 만든다.
  `compileKotlin` 전에 자동으로 실행되며, 생성 코드는 커밋하지 않는다.
- 프론트엔드: `pnpm codegen`이 typescript-axios client를 sunrei-app은 `src/dto`, sunrei-admin은 `src/api/admin`에 만든다.
  생성 코드는 커밋하고 손으로 고치지 않으며, openapi-generator-cli를 쓰므로 Java가 필요하다.

## Core Domain

`Source -> Sunrei -> SunreiSpot -> Place` 순서로 묶인다.

### Source

콘텐츠의 출처 또는 작품 단위다.
YouTube/Instagram/TV/Anime/Other 타입을 가지며, 타입에 따라 public 앱 동작이 달라진다.
YouTube와 Instagram Source는 외부 링크로 이동하고, Anime/TV/Other Source는 Sunrei가 관리하는 정보 페이지로 표시한다.
`external_url`은 YouTube와 Instagram Source에서는 이동할 채널이나 프로필 주소이고, 나머지 Source에서는 작품을 볼 수 있는 곳의 주소다.

### Sunrei

성지순례에서 파생된 용어로, 하나의 Source에 속한 개별 영상/에피소드/작품 항목.
요약(summary)과 여러 SunreiSpot을 가지며, `link`는 그 영상이나 작품 항목의 주소다.
공개 상태는 `published_at`으로 관리한다.
`NULL`이면 draft이고, 값이 있으면 published다.
Public 엔드포인트는 `published_at IS NOT NULL`인 Sunrei와 그 spot만 노출하며, Admin은 모두 본다.
Admin 목록은 최근 등록순이 기본이고 최근 수정순·제목순도 지원한다. 타입 필터와 정렬은 페이지를 나누기 전에 적용하며, 동률은 ID 내림차순이다. 새 Sunrei의 생성·수정 시각은 생성 요청을 처리한 시각으로 저장한다.

### SunreiSpot

Sunrei에 속한 개별 장소로, 작품 내 특정 장면이나 에피소드와 연결된 실제 장소다.
예를 들어, "7화에서 주인공이 울면서 식사한 식당" 같이 하나의 Place 와 연결된다.
Source가 해당 장소를 언급한 맥락(context)과 spot 단위 태그를 가진다.
`source_link`는 그 장소를 언급한 콘텐츠로 바로 가는 링크이며 없어도 된다.
YouTube 영상의 그 장면 시각이나 Instagram 게시물 주소다.
V3에서 `youtube_link`를 대신했고, V4에서 `youtube_link`를 지웠다.
spot 이미지가 있으면 공개 지도의 언급에 그 이미지를 보여 주고, 없으면 Sunrei 이미지를 보여 준다.
Sunrei 안의 표시 순서는 `sort_order`에 저장하며, 생성·수정 요청의 `spots` 배열 순서를 따른다.
`spots`를 보내지 않는 수정은 순서를 유지하고, 수집 승인으로 추가한 spot은 마지막에 붙인다.
좌표를 지정한 공개 조회는 거리순을 우선하고, 같은 거리와 장소 상세(`GET /api/places/{id}`) 조회는 저장된 순서(`sort_order`)와 ID를 따른다.

Spot별 로드뷰는 `sunrei_spot.street_view` JSONB에 파노라마 ID·시점·검토 시각과 서버가 만든 연결 기준값을 함께 저장한다.
`GET/PATCH /admin/sunreis/{sunreiId}/spots/{spotId}/street-view`로만 편집하며 PATCH는 `expectedRevision`과 `streetView`(명시적 null이면 삭제)가 필수다.
서버는 부모 Sunrei → Spot → Place 순서로 잠그고 revision을 비교해 저장한다. 일반 Sunrei PUT은 기존 시점 설정을 보존한다.
Place ID·좌표·Google place ID 또는 Spot의 sourceLink가 달라지면 공개 `streetView`는 null이며, admin은 원래 설정과 재검토 사유를 반환한다.
공개 앱은 Place 핀·카드 선택으로 Spot을 임의로 고르지 않으며, 유효한 저장 설정이 있는 개별 Spot만 로드뷰로 연다. 공개 주변 파노라마 자동 조회는 하지 않는다.

### Place

실제 위치 정보로 현재는 GoogleMaps 정보를 이용한다.
여러 작품에 "도쿄역" 이 등장하듯이, 여러 SunreiSpot 이 한 Place 를 가리킬 수 있다.
같은 장소인지는 Google place ID인 `google_maps_id`로 판정한다.
Public 지도에서는 Place 하나가 마커 하나와 카드 하나로 표시되며, 같은 Place의 여러 Source/SunreiSpot 언급은 카드 안에 집계된다.
카드에는 Sunrei마다 한 줄씩 보이므로, 같은 채널이라도 영상이 다르면 따로 보인다.
같은 Source의 여러 Sunrei(플레이리스트)에 동일한 YouTube 영상이 중복 포함된 경우, 공개 장소 조회(`/api/map`, `/api/places/{id}`, `/api/search`)는 영상 ID 기준으로 한 번만 집계하고 해당 장소를 더 많은 고유 영상으로 다룬 대표 Sunrei에 흡수한다.
개별 플레이리스트 미리보기(`GET /api/sunreis/{id}`)는 각 플레이리스트에 속한 spot을 그대로 유지한다.
`PATCH /admin/places/{id}`는 보낸 필드만 바꾸며, 이름, 주소, 좌표, `google_maps_id`, 폐업 여부, 메모를 고칠 수 있다.
다른 Place가 이미 가진 `google_maps_id`로 바꾸면 409다.
폐업은 Place 단위로 `is_closed`에 기록하며, 어드민 Places 화면에서도 바꿀 수 있다.
폐업한 곳도 방송에 나온 기록이라 지도에 남기고, 앱은 카드와 상세에 "폐업"을 표시한다.

Place의 `category`는 `RESTAURANT/CAFE/BAR/SHOP/STAY/SIGHTSEEING/PARK/TRANSPORT/OTHER` 중 하나이며 기본은 `OTHER`다.
PATCH에서 생략하면 유지하고, null·미지원 값은 400이다. PlaceInput의 category는 새 장소에만 적용하며 기존 ID·Google place ID로 재사용한 장소는 덮어쓰지 않는다.
카테고리는 Spot 태그와 별개이며 로드뷰의 연결 기준값에 포함하지 않는다.

### Tag

SunreiSpot에 연결되는 bilingual 태그다.
`label_en`, `label_ko`를 가지며 public 필터링은 spot 태그 기준으로 동작한다.
어드민에서 없는 이름을 입력하면 두 label을 모두 그 이름으로 만들고, 영어 label은 나중에 고친다.
Place의 태그는 그 Place에 있는 공개 spot의 태그를 모두 합친 것이며, 공개 태그 목록(`GET /api/tags`)도 공개된 spot에 하나 이상 붙은 태그만 돌려준다.

## 공개 지도 규칙

- 거리는 사용자 위치가 아니라 항상 지도 중심에서 잰다.
  위치 권한은 처음 지도 중심을 정할 때만 쓰고, 거부하면 서울에서 시작한다.
- nearby 모드는 지금 보이는 지도 영역(bounds) 안의 Place를 찾는다.
- source 모드는 Source를 하나 이상 고르면 시작하며, 지도 영역과 관계없이 고른 Source의 Place를 모두 보여 준다.
- 영상 미리보기는 nearby나 source 모드 위에 잠시 겹치는 상태로, 한 Sunrei의 spot만 보여 준다.
- 태그 필터는 클라이언트에서 처리한다.
  서버는 태그가 맞지 않는 Place도 돌려주고, 앱은 그 Place를 목록에서 빼고 지도 핀은 흐리게 표시한다.
- 요청 파라미터는 `sunrei-api/app-api-spec.yaml`의 `/api/map` 설명에 있다.

지도 아이콘 모드는 기본 `source`이며 지도 위 전환으로 `category`를 고를 수 있다. localStorage에만 저장하고 URL·지도 조회·방문 기록과 독립된다.
source 모드에서는 현재 범위의 Source ID를 중복 제거해 하나면 실제 아바타, 여럿이면 숫자만 표시한다. 이미지가 없거나 실패하면 category 아이콘으로 대체한다.
nearby는 공개 카드 언급, source는 선택된 Source, 미리보기는 해당 Sunrei의 Source를 기준으로 한다. Place 하나에 핀 하나를 유지한다.

## YouTube 수집

공통 영상 분석은 `yongseongkim/agent-plugins`의 `video-analysis` 스킬을 `.agents/skills/video-analysis/`에 벤더링해 사용한다. 수집기는 이 저장소 안의 `video-analysis` 코드(`mlx-whisper` 전사와 전체 프레임 macOS Vision OCR)로 음성과 화면 텍스트를 수집해 타임라인을 만들고, 장소 후보를 추출하는 에이전트에는 같은 버전의 분석 지침과 Sunrei의 장소 선정 기준을 전달한다. 시각 확인이 필요한 장면은 같은 스킬의 콘택트 시트(`contact_sheet.py`)와 원본 해상도 크롭(`inspect_frames.py --crop`)으로 검토한다. 갱신과 경로 오버라이드 방법은 [수집기 실행 문서](.claude/scripts/youtube/AUTOMATION.md#video-analysis-skill)에 있다.
Sunrei는 같은 영상의 타임라인과 확인한 장면을 재사용하고, 방문 맥락·지점 식별·Google 장소 대조·승인을 담당한다. 영상 ID나 타임라인 지문이 바뀌면 기존 분석이 인용한 근거를 다시 확인한다.

등록한 플레이리스트의 새 영상에서 장소 후보를 추출하고, 어드민 검토를 거쳐 SunreiSpot으로 만든다.
플레이리스트 표지는 YouTube `playlists.snippet.thumbnails`에서 받아 `/admin/images/upload-url`로 다운로드·리사이즈해 S3에 저장하고, 반환된 크기별 URL과 실제 너비·높이를 Sunrei의 `images`에 저장한다. 신규 생성·등록·갱신에서 이 경로를 쓰며, 빈 표지와 동일한 YouTube 표지만 이전하고 이미 S3에 저장한 표지와 다른 대표 이미지는 유지한다. `playlist_covers.py`로 영상·장소 재수집 없이 기존 등록 항목의 표지를 이전할 수 있으며 기본은 dry-run이다. 영상별 표지와 채널 아바타는 기존 URL 저장 방식을 유지한다.
수집 스크립트와 스킬은 `/admin/youtube/*` admin API로 같은 DB 상태를 읽고 쓰며, `GET /admin/resources/youtube/{channelId}`도 DB의 live Sunrei·spot을 조회한다.
YouTube가 데이터센터 IP에서 오는 자막과 영상 다운로드를 막으므로, 수집은 클러스터가 아닌 개인 머신에서 실행한다.
실행 방법은 `.claude/scripts/youtube/AUTOMATION.md`에, 테이블별 설명은 `sunrei-server/src/main/resources/db/migration/V2__youtube_collection.sql`과 `V8__idempotency_and_integrity_constraints.sql`에 있다.

- `youtube_video.status`: `PENDING`과 `FAILED`가 처리 대상이고, 추출이 끝나면 `REVIEW_PENDING`, 후보 검토가 모두 끝나면 `COMPLETED`가 된다.
  기준선으로 등록한 기존 영상과, 음성·영상 다운로드가 멤버십 전용으로 거부된 영상은 `SKIPPED`이며 다시 처리하지 않는다.
- 동기화 때 플레이리스트에서 빠진 영상은 `removed_at`만 기록하고 데이터와 spot은 지우지 않는다.
- 장소 후보는 `PATCH /admin/youtube/extracted-places/{id}`로 승인될 때만 SunreiSpot이 되며, 반려한 후보도 남겨 둔다.
- 검토한 장소를 내보낼 때 `locations[].name`에는 영상에서 확인한 공개 표시명을 사용한다. 한국어로 검토한 이름을 그대로 유지하고, Google 원문 이름은 `provenance.googlePlaceName`, 장소 식별자는 `googleMapsId`에 보관하며, 여러 플레이리스트에 동시 소속된 영상은 `playlists` 목록을 모두 유지한다.
- 로컬 검토본은 장소별로 YouTube 플레이어를 열어 검토한 장면부터 재생한다. 시각 미상은 영상 전체로 연결하고, 저장된 후보 시각이 다르면 검토자에게 두 값을 보여 준다.
- 장소 추출은 음식점·유명 관광지에 한정하지 않고 영상이 개별 장소로 소개하거나 의미 있게 방문한 실제 장소를 대상으로 한다.
- 장소 추출은 근거 수집, 방문 맥락별 후보 작성, 상호·지점·지역 식별, Google 장소 대조 순서로 진행한다.
  상세 단계와 검색 전 확인 기준은 `.agents/skills/youtube-extract-locations/SKILL.md`를 따른다.
- 장소명을 식별하지 못한 후보는 지도 검색을 하지 않는다.
  지도 결과의 이름에 다른 말이 붙었거나 구가 다르면 경고를 남긴다.
  이런 후보는 웹 리서치로 실제 장소를 확인한 뒤, 그 장소를 지정해 승인한다.
- 자동 수집기는 영상 소유자의 채널 ID와 일치하는 작성자 댓글을 수집하고 원문·댓글 ID·링크·수집 범위를 추출 입력과 실행 결과에 보존한다.
  이름·지역·구체적인 지점의 원문 근거를 확인한 `ready` 후보만 Google에서 조회하며, 결과 비교를 통과한 제안만 어드민 후보의 장소로 보낸다.
  웹 리서치가 필요한 후보는 검색하지 않고 검토 대상으로 남긴다.
- 로컬 `stage-store/`는 입력·정책·코드 해시를 검증하는 재시작 캐시다. 실행 ID, 후보 ID, 단계별 시도와 실패 이력을 보존하며 DB의 플레이리스트 상태를 대신하지 않는다.
  실행 결과의 `rawOutput`에는 단계 산출물과 작성자 댓글을 함께 저장하며, 메타데이터·댓글 근거는 `startSeconds: null`로 장면 0초와 구분한다. 최종 승인은 계속 어드민이 한다.
- 공통 HTTP·SOPS·원자적 JSON I/O·Google Places 매칭 가드는 `.claude/scripts/common/`에 두며, `.claude/scripts/youtube/eval_matching.py`로 매칭 가드의 오프라인 회귀를 검증한다.

## Instagram 수집

등록한 Instagram 계정의 게시물에서 장소 후보를 추출하고, 어드민 검토를 거쳐 SunreiSpot으로 만든다.
YouTube 수집과 같은 구조이며, 수집 스크립트와 스킬은 `/admin/instagram/*` admin API로 같은 DB 상태를 읽고 쓴다.
게시물 수집, 릴스 전사, 장소 추출은 모두 개인 머신의 스킬(`instagram-to-sunrei`)이 하고, 서버는 Instagram을 호출하지 않는다.
설계와 결정 사항은 `SPEC-instagram.md`에, 테이블별 설명은 `sunrei-server/src/main/resources/db/migration/V3__instagram_collection.sql` 주석에 있다.

- 계정 하나에 Sunrei 하나이며, 승인한 후보는 게시물 링크를 `source_link`로 하는 SunreiSpot이 된다.
- 게시물 상태값은 YouTube 영상과 같다.
  캡션은 게시물에 저장하고, Instagram에서 지운 게시물은 감지하지 않는다.
- 같은 게시물을 다시 추출하면 이전 실행의 대기 후보는 `SUPERSEDED`가 된다.
- 광고 표시 글과 작성자 본인의 상품·행사를 알리는 글은 후보를 만들지 않고 실행 기록에만 남기며, 서버가 이 규칙을 지킨다.
- 상호를 찾지 못한 후보는 지도 검색을 하지 않으므로, 승인하려면 장소를 직접 지정해야 한다.
- 후보가 있는 게시물은 이미지(릴스 커버, 사진, 캐러셀 최대 5장)를 이미지 저장소에 복사해 `instagram_post.images`에 두고, 승인한 spot의 이미지로 쓴다.
  Instagram 이미지 주소는 서명이 만료되므로 원래 주소는 저장하지 않는다.

## Deployment

- 릴리스: `./scripts/release.sh`가 다음 patch 버전 태그를 push하면, GitHub Actions가 admin, app, server, migration 이미지를 linux/arm64로 빌드해 GHCR `ghcr.io/yongseongkim/sunrei/<name>`에 올리고 `deploy/helm`의 버전을 `main`에 커밋한다.
- 배포: homelab k3s의 ArgoCD가 `main`의 `deploy/helm`을 자동 동기화하고, 새 Pod보다 먼저 migration Job이 Flyway migrate를 실행한다.
- 버전 표기: git 태그와 chart `appVersion`은 `v0.12.0`처럼 `v`를 붙이고, 이미지 태그와 chart `version`은 `0.12.0`처럼 붙이지 않는다(`scripts/check-helm-versions.sh`와 CI가 검증).
- 서비스: namespace `sunrei`에서 server는 3100, app은 3101, admin은 3102 포트로 돈다.
- 공개 주소: app은 `sunrei.yongseongkimm.com`, admin은 `sunrei-admin.yongseongkimm.com`, server는 `sunrei-api.yongseongkimm.com`이다.
  Cloudflare Tunnel 연결은 homelab-infra가 관리한다.
- Secrets: 앱 소유 키는 SOPS와 GCP KMS로 암호화한 `deploy/secrets/secrets.enc.yaml`에 있고, 암호화 규칙은 `.sops.yaml`에 있다.
  `database-host`, `database-password`처럼 인프라에 묶인 키는 homelab-infra가 관리하는 `sunrei-infra-secrets`에 있다.
  ArgoCD는 Secret을 적용하지 않으므로 `sops -d ... | kubectl create/replace -f -`로 수동 적용하고, `kubectl apply`는 쓰지 않는다.

자세한 내용은 `deploy/README.md` 참고.
