package com.sunrei.service

import com.sunrei.TestDatabase
import com.sunrei.generated.dto.admin.CreateInstagramExtractionRunRequest
import com.sunrei.generated.dto.admin.CreateSourceRequest
import com.sunrei.generated.dto.admin.CreateSunreiRequest
import com.sunrei.generated.dto.admin.ImageDTO
import com.sunrei.generated.dto.admin.InstagramEvidenceDTO
import com.sunrei.generated.dto.admin.InstagramExtractedPlaceInput
import com.sunrei.generated.dto.admin.InstagramExtractionRunStatus
import com.sunrei.generated.dto.admin.InstagramGeocodeStatus
import com.sunrei.generated.dto.admin.InstagramMediaType
import com.sunrei.generated.dto.admin.InstagramPostInput
import com.sunrei.generated.dto.admin.InstagramPostStatus
import com.sunrei.generated.dto.admin.InstagramPromotion
import com.sunrei.generated.dto.admin.InstagramReviewStatus
import com.sunrei.generated.dto.admin.MultiSizeImageDTO
import com.sunrei.generated.dto.admin.PlaceInput
import com.sunrei.generated.dto.admin.ReviewInstagramExtractedPlaceRequest
import com.sunrei.generated.dto.admin.SetInstagramPostImagesRequest
import com.sunrei.generated.dto.admin.SourceType
import com.sunrei.generated.dto.admin.UpsertInstagramAccountRequest
import com.sunrei.generated.dto.admin.UpsertInstagramPostsRequest
import kotlinx.datetime.Instant
import org.jetbrains.exposed.sql.transactions.transaction
import org.junit.Before
import org.junit.BeforeClass
import org.junit.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class InstagramServiceTest {
    companion object {
        @JvmStatic
        @BeforeClass
        fun startDb() {
            TestDatabase.connect()
        }
    }

    private val placeService = PlaceService("test-secret")
    private val tagService = TagService("test-secret")
    private val sourceService = SourceService("test-secret")
    private val sunreiService = SunreiService(placeService, tagService, "test-secret")
    private val instagramService = InstagramService(sunreiService, "test-secret")

    @Before
    fun cleanTables() {
        transaction {
            exec("TRUNCATE instagram_account, source, place, tag CASCADE")
        }
    }

    private fun seedAccountAndPost(postId: String = "post_1"): Pair<String, String> {
        val source = sourceService.create(
            CreateSourceRequest(type = SourceType.INSTAGRAM, name = "Choiza", externalUrl = "https://www.instagram.com/choiza11/")
        )
        val sunrei = sunreiService.create(
            CreateSunreiRequest(
                sourceId = source.id,
                published = true,
                title = "최자 인스타그램",
                link = "https://www.instagram.com/choiza11/",
                images = emptyList(),
                spots = emptyList()
            )
        )
        instagramService.upsertAccount(
            "1784140001",
            UpsertInstagramAccountRequest(username = "@choiza11", name = "최자", sunreiId = sunrei.id)
        )
        instagramService.upsertPosts(
            "1784140001",
            UpsertInstagramPostsRequest(
                posts = listOf(
                    InstagramPostInput(
                        id = postId,
                        permalink = "https://www.instagram.com/reel/DdfnSrZT9zZ/",
                        mediaType = InstagramMediaType.VIDEO,
                        productType = "REELS",
                        caption = "필동전자방 볶음밥 맛집",
                        postedAt = Instant.parse("2026-01-01T00:00:00Z")
                    )
                )
            )
        )
        return sunrei.id to postId
    }

    @Test
    fun `disclosed ads and self promotion create zero extracted place candidates`() {
        val (_, postId) = seedAccountAndPost()
        val samplePlace = InstagramExtractedPlaceInput(
            name = "광고 식당",
            nameFound = true,
            geocodeStatus = InstagramGeocodeStatus.MATCHED,
            place = PlaceInput(name = "광고 식당", address = "서울 중구", latitude = 37.56f, longitude = 126.99f, googleMapsId = "gmid_ad")
        )

        for (promotion in listOf(InstagramPromotion.DISCLOSED_AD, InstagramPromotion.SELF_PROMOTION)) {
            val run = instagramService.createRun(
                postId,
                CreateInstagramExtractionRunRequest(
                    agent = "codex",
                    status = InstagramExtractionRunStatus.SUCCEEDED,
                    promotion = promotion,
                    promotionEvidence = "#광고",
                    places = listOf(samplePlace)
                )
            )
            assertTrue(run.places.isEmpty(), "Promotion $promotion must not create extracted place candidates")
        }
    }

    @Test
    fun `nameFound false strips supplied place and re-extraction supersedes prior pending candidates`() {
        val (_, postId) = seedAccountAndPost()

        val firstRun = instagramService.createRun(
            postId,
            CreateInstagramExtractionRunRequest(
                agent = "codex",
                status = InstagramExtractionRunStatus.SUCCEEDED,
                promotion = InstagramPromotion.NONE,
                places = listOf(
                    InstagramExtractedPlaceInput(
                        name = "상호 미상 식당",
                        nameFound = false,
                        evidence = listOf(InstagramEvidenceDTO(source = "caption", quote = "작은 식당", startSeconds = null)),
                        geocodeStatus = InstagramGeocodeStatus.MATCHED,
                        place = PlaceInput(name = "Wrong Guess", address = "Seoul", latitude = 37.5f, longitude = 127.0f, googleMapsId = "gmid_wrong")
                    )
                )
            )
        )
        val firstCandidate = firstRun.places.single()
        assertEquals(InstagramGeocodeStatus.NOT_SEARCHED, firstCandidate.geocodeStatus)
        assertNull(firstCandidate.place, "nameFound=false must drop any supplied geocoded place")
        assertNull(firstCandidate.evidence.single().startSeconds, "Nullable startSeconds must round-trip as null")

        val secondRun = instagramService.createRun(
            postId,
            CreateInstagramExtractionRunRequest(
                agent = "claude",
                status = InstagramExtractionRunStatus.SUCCEEDED,
                promotion = InstagramPromotion.NONE,
                places = listOf(
                    InstagramExtractedPlaceInput(
                        name = "필동전자방",
                        nameFound = true,
                        geocodeStatus = InstagramGeocodeStatus.MATCHED,
                        place = PlaceInput(name = "전자방 필동점", address = "서울 중구", latitude = 37.56f, longitude = 126.99f, googleMapsId = "gmid_ok")
                    )
                )
            )
        )
        assertEquals(1, secondRun.places.size)

        val superseded = instagramService.listPlaces(
            reviewStatus = InstagramReviewStatus.SUPERSEDED,
            geocodeStatus = null,
            accountId = null,
            postId = postId,
            nextToken = null,
            size = 20
        )
        assertEquals(listOf(firstCandidate.id), superseded.data.map { it.id })
    }

    @Test
    fun `approving candidate creates spot with post images and rejects duplicate approval with ConflictException`() {
        val (sunreiId, postId) = seedAccountAndPost()
        val run = instagramService.createRun(
            postId,
            CreateInstagramExtractionRunRequest(
                agent = "codex",
                status = InstagramExtractionRunStatus.SUCCEEDED,
                promotion = InstagramPromotion.NONE,
                places = listOf(
                    InstagramExtractedPlaceInput(
                        name = "필동전자방",
                        nameFound = true,
                        description = "메뉴에도 없는 볶음밥",
                        geocodeStatus = InstagramGeocodeStatus.MATCHED,
                        place = PlaceInput(name = "전자방 필동점", address = "서울 중구", latitude = 37.56f, longitude = 126.99f, googleMapsId = "gmid_1")
                    )
                )
            )
        )
        val candidate = run.places.single()

        val approved = instagramService.reviewPlace(
            candidate.id,
            ReviewInstagramExtractedPlaceRequest(reviewStatus = InstagramReviewStatus.APPROVED)
        )
        assertNotNull(approved)
        assertEquals(InstagramReviewStatus.APPROVED, approved.reviewStatus)
        val spotId = assertNotNull(approved.sunreiSpotId)

        // Duplicate approval must fail with ConflictException (HTTP 409)
        assertFailsWith<ConflictException> {
            instagramService.reviewPlace(
                candidate.id,
                ReviewInstagramExtractedPlaceRequest(reviewStatus = InstagramReviewStatus.APPROVED)
            )
        }

        // Backfilling post images later populates approved spots that had no images yet
        val img = MultiSizeImageDTO(images = listOf(ImageDTO(url = "https://cdn.example.com/p1.jpg", width = 800, height = 800)))
        instagramService.setImages(postId, SetInstagramPostImagesRequest(images = listOf(img)))

        val updatedSunrei = sunreiService.getById(sunreiId)!!
        val spot = updatedSunrei.spots.single { it.id == spotId }
        assertEquals("https://www.instagram.com/reel/DdfnSrZT9zZ/", spot.sourceLink)
        assertEquals(1, spot.images.size)
        assertEquals("https://cdn.example.com/p1.jpg", spot.images.single().images.single().url)
    }

    @Test
    fun `upsertPosts is idempotent and respects initialStatus SKIPPED`() {
        seedAccountAndPost("post_existing")
        val result = instagramService.upsertPosts(
            "1784140001",
            UpsertInstagramPostsRequest(
                initialStatus = InstagramPostStatus.SKIPPED,
                posts = listOf(
                    InstagramPostInput(
                        id = "post_existing",
                        permalink = "https://www.instagram.com/reel/DdfnSrZT9zZ/",
                        mediaType = InstagramMediaType.VIDEO,
                        caption = "업데이트된 캡션",
                        postedAt = Instant.parse("2026-01-01T00:00:00Z")
                    ),
                    InstagramPostInput(
                        id = "post_baseline",
                        permalink = "https://www.instagram.com/p/BASE12345/",
                        mediaType = InstagramMediaType.IMAGE,
                        caption = "기준선 게시물",
                        postedAt = Instant.parse("2025-12-01T00:00:00Z")
                    )
                )
            )
        )
        assertEquals(listOf("post_baseline"), result.addedPostIds)
        assertEquals(listOf("post_existing"), result.updatedPostIds)
        assertEquals(InstagramPostStatus.PENDING, instagramService.getPostDetail("post_existing")!!.post.status)
        assertEquals(InstagramPostStatus.SKIPPED, instagramService.getPostDetail("post_baseline")!!.post.status)
    }
}
