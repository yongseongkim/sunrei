package com.sunrei.service

import com.sunrei.TestDatabase
import com.sunrei.generated.dto.admin.CreateSunreiRequest
import com.sunrei.generated.dto.admin.CreateSunreiSpotInline
import com.sunrei.generated.dto.admin.CreateTagRequest
import com.sunrei.generated.dto.admin.PlaceInput
import com.sunrei.generated.dto.admin.StreetViewInput
import com.sunrei.generated.dto.admin.UpdateSunreiSpotStreetViewRequest
import com.sunrei.utils.YoutubeUrl
import org.jetbrains.exposed.sql.transactions.transaction
import org.junit.Before
import org.junit.BeforeClass
import org.junit.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull

class PlaceYoutubeDeduplicationTest {
    private val placeService = PlaceService("test-secret")
    private val tagService = TagService("test-secret")
    private val sunreiService = SunreiService(placeService, tagService, "test-secret")
    private val spotService = SunreiSpotService()
    private val searchService = SearchService()
    private val streetViewService = StreetViewService()

    companion object {
        @BeforeClass
        @JvmStatic
        fun startDatabase() {
            TestDatabase.connect()
        }
    }

    @Before
    fun clearContent() {
        transaction {
            exec("TRUNCATE source, place, tag CASCADE")
            exec("INSERT INTO source(id,type,name) VALUES ('src-ahnstar','YOUTUBE','안스타')")
            exec("INSERT INTO source(id,type,name) VALUES ('src-other','YOUTUBE','다른 채널')")
            exec("INSERT INTO source(id,type,name) VALUES ('src-ig','INSTAGRAM','coffee_ig')")
        }
    }

    @Test
    fun `YoutubeUrl extracts 11-char video IDs and rejects playlists or spoofed hosts`() {
        assertEquals("xKlYTIp33qc", YoutubeUrl.extractVideoId("https://www.youtube.com/watch?v=xKlYTIp33qc&t=489"))
        assertEquals("xKlYTIp33qc", YoutubeUrl.extractVideoId("https://youtu.be/xKlYTIp33qc?t=10"))
        assertEquals("Z-WNK7oHeOs", YoutubeUrl.extractVideoId("https://m.youtube.com/shorts/Z-WNK7oHeOs?start=5"))
        assertEquals("b14i1a8Pd_8", YoutubeUrl.extractVideoId("https://www.youtube-nocookie.com/embed/b14i1a8Pd_8"))
        assertEquals("XXQ_aMRvupM", YoutubeUrl.extractVideoId("https://youtube.com/live/XXQ_aMRvupM"))
        assertNull(YoutubeUrl.extractVideoId("https://www.youtube.com/playlist?list=PLx6XyrAlXV0R86mJ3pgGn7pQVfgy5sKgA"))
        assertNull(YoutubeUrl.extractVideoId("https://www.youtube.com/@ahnstar_"))
        assertNull(YoutubeUrl.extractVideoId("https://evil-youtube.com/watch?v=xKlYTIp33qc"))
        assertNull(YoutubeUrl.extractVideoId("javascript:alert(1)"))
        assertNull(YoutubeUrl.extractVideoId("https://www.youtube.com/watch?v=too_short"))
        assertNull(YoutubeUrl.extractVideoId(null))
    }

    @Test
    fun `same YouTube video across two playlists is absorbed into the broader Sunrei while playlist previews stay intact`() {
        val allpress = PlaceInput(
            name = "올프레스 에스프레소 도쿄 로스터리 & 카페",
            address = "Tokyo",
            latitude = 35.67775f,
            longitude = 139.80518f,
            googleMapsId = "place-allpress"
        )
        val cafeTour = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "[카페 투어]",
                spots = listOf(
                    CreateSunreiSpotInline(
                        title = "일본 가면 반드시 가봐야 할 카페들 총정리했습니다.",
                        context = "2024 SCAJ 커피빌리지 부스에서 소개한 로스터리 카페다.",
                        sourceLink = "https://www.youtube.com/watch?v=xKlYTIp33qc&t=489",
                        place = allpress
                    )
                )
            )
        )
        val worldTour = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "걸어서 커피 세계속으로",
                spots = listOf(
                    CreateSunreiSpotInline(
                        title = "일본 가면 반드시 가봐야 할 카페들 총정리했습니다.",
                        context = "2024 SCAJ 커피빌리지 부스에서 소개한 로스터리 카페다.",
                        sourceLink = "https://www.youtube.com/watch?v=xKlYTIp33qc&t=489",
                        place = allpress
                    ),
                    CreateSunreiSpotInline(
                        title = "일본 커피여행 2부",
                        context = "마메야 카케루 다음 코스로 찾아간 로스터리 카페다.",
                        sourceLink = "https://www.youtube.com/watch?v=XXQ_aMRvupM&t=14",
                        place = allpress
                    )
                )
            )
        )

        val placeId = cafeTour.spots.single().place.id
        val place = assertNotNull(placeService.getById(placeId))

        // 장소 카드/상세 mention은 더 많은 고유 영상을 가진 "걸어서 커피 세계속으로" 1개로 합쳐진다.
        val feed = spotService.feedByPlaces(listOf(place to null)).single()
        assertEquals(1, feed.sourceCount)
        assertEquals(1, feed.sunreiCount)
        assertEquals(2, feed.spotCount)
        assertEquals(listOf(worldTour.id), feed.mentions.map { it.sunreiId })
        assertEquals(worldTour.spots[0].id, feed.mentions.single().spotId)

        // 장소 상세 spots도 동일한 중복 제거 결과를 반환해 mentions와 1:1로 맞는다.
        val detailSpots = spotService.listPublishedSpotsByPlace(placeId)
        assertEquals(listOf(worldTour.spots[0].id, worldTour.spots[1].id), detailSpots.map { it.id })
        assertEquals(setOf(worldTour.id), detailSpots.map { it.sunreiId }.toSet())

        // 검색 결과 mentionCount도 중복 제거된 고유 영상 수(2)와 일치한다.
        val searchHit = searchService.search(q = "올프레스", centerLat = null, centerLng = null).places.single()
        assertEquals(2, searchHit.mentionCount)
        assertEquals(1, searchHit.sourceCount)

        // 개별 플레이리스트 미리보기는 각 플레이리스트에 속한 spot을 그대로 유지한다.
        val previewCafeTour = assertNotNull(sunreiService.getPublishedWithSpots(cafeTour.id, null, null))
        assertEquals(1, previewCafeTour.spots.size)
        val previewWorldTour = assertNotNull(sunreiService.getPublishedWithSpots(worldTour.id, null, null))
        assertEquals(2, previewWorldTour.spots.size)
    }

    @Test
    fun `1-to-1 overlapping YouTube video deduplicates across URL formats and preserves tags and street view`() {
        val cafe = PlaceInput("싱글오리진", "Tokyo", 35.68f, 139.77f, googleMapsId = "place-single")
        val tagA = tagService.create(CreateTagRequest("Specialty", "스페셜티"))
        val tagB = tagService.create(CreateTagRequest("Roastery", "로스터리"))

        val first = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "[카페 투어]",
                spots = listOf(
                    CreateSunreiSpotInline(
                        title = "도쿄 카페 총정리",
                        context = null,
                        sourceLink = "https://www.youtube.com/watch?v=xKlYTIp33qc&t=120",
                        tagIds = listOf(tagA.id),
                        place = cafe
                    )
                )
            )
        )
        val second = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "걸어서 커피 세계속으로",
                spots = listOf(
                    CreateSunreiSpotInline(
                        title = "도쿄 카페 총정리",
                        context = "허니 프로세스 원두를 소개한 로스터리다.",
                        sourceLink = "https://youtu.be/xKlYTIp33qc?t=125",
                        tagIds = listOf(tagB.id),
                        place = cafe
                    )
                )
            )
        )

        // 첫 번째 복사본에만 로드뷰가 저장된 경우에도 로드뷰·설명·태그가 모두 보존된다.
        val firstSpot = first.spots.single()
        val svState = streetViewService.get(first.id, firstSpot.id)
        streetViewService.update(
            first.id,
            firstSpot.id,
            UpdateSunreiSpotStreetViewRequest(
                expectedRevision = svState.revision,
                streetView = StreetViewInput("pano-single-1", 45.0, 0.0, 1.0)
            )
        )

        val place = assertNotNull(placeService.getById(firstSpot.place.id))
        val feed = spotService.feedByPlaces(listOf(place to null)).single()
        assertEquals(1, feed.sunreiCount)
        assertEquals(1, feed.spotCount)
        assertEquals(first.id, feed.mentions.single().sunreiId)
        assertEquals("허니 프로세스 원두를 소개한 로스터리다.", feed.mentions.single().context)
        assertEquals(setOf(tagA.id, tagB.id), feed.tags.map { it.id }.toSet())
        assertEquals(setOf(tagA.id, tagB.id), feed.mentions.single().tags.map { it.id }.toSet())

        val detailSpot = spotService.listPublishedSpotsByPlace(place.id).single()
        assertEquals(firstSpot.id, detailSpot.id)
        assertEquals("pano-single-1", detailSpot.streetView?.panoramaId)
        assertEquals("허니 프로세스 원두를 소개한 로스터리다.", detailSpot.context)
        assertEquals(setOf(tagA.id, tagB.id), detailSpot.tags.map { it.id }.toSet())
        assertEquals(1, searchService.search(q = "싱글오리진", centerLat = null, centerLng = null).places.single().mentionCount)
        assertEquals(1, assertNotNull(sunreiService.getPublishedWithSpots(second.id, null, null)).spots.size)
    }

    @Test
    fun `different videos in same source, same video in different sources, and non-YouTube spots stay separate`() {
        val placeInput = PlaceInput("공용 맛집", "Seoul", 37.55f, 127.01f, googleMapsId = "place-shared")

        val season1 = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "시즌 1",
                spots = listOf(
                    CreateSunreiSpotInline("1편", "1편 설명", "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=10", place = placeInput),
                    CreateSunreiSpotInline("1편 재등장", "같은 영상 다른 타임스탬프", "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=300", place = placeInput)
                )
            )
        )
        val season2 = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ahnstar",
                published = true,
                title = "시즌 2",
                spots = listOf(
                    CreateSunreiSpotInline("2편", "2편 설명", "https://www.youtube.com/watch?v=bbbbbbbbbbb&t=20", place = placeInput)
                )
            )
        )
        val otherChannel = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-other",
                published = true,
                title = "다른 채널 시리즈",
                spots = listOf(
                    CreateSunreiSpotInline("협업 영상", "다른 채널 설명", "https://www.youtube.com/watch?v=aaaaaaaaaaa&t=10", place = placeInput)
                )
            )
        )
        val instagram = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src-ig",
                published = true,
                title = "인스타 모음",
                spots = listOf(
                    CreateSunreiSpotInline("포스트 1", "인스타 1", "https://www.instagram.com/p/abc123/", place = placeInput),
                    CreateSunreiSpotInline("포스트 2", "인스타 2", "https://www.instagram.com/p/abc123/", place = placeInput)
                )
            )
        )

        val place = assertNotNull(placeService.getById(season1.spots.first().place.id))
        val feed = spotService.feedByPlaces(listOf(place to null)).single()
        val detailSpots = spotService.listPublishedSpotsByPlace(place.id)

        // season1 내 동일 영상 2개는 1개로 합쳐지고, season2(다른 영상)·otherChannel(다른 소스)·instagram 2건은 그대로 유지된다.
        assertEquals(3, feed.sourceCount)
        assertEquals(4, feed.sunreiCount)
        assertEquals(5, feed.spotCount)
        assertEquals(setOf(season1.id, season2.id, otherChannel.id, instagram.id), feed.mentions.map { it.sunreiId }.toSet())
        assertEquals(5, detailSpots.size)
        assertEquals(5, searchService.search(q = "공용 맛집", centerLat = null, centerLng = null).places.single().mentionCount)
    }
}
