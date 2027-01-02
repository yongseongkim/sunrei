package com.sunrei.service

import com.sunrei.TestDatabase
import com.sunrei.auth.models.OAuthProvider
import com.sunrei.auth.models.OAuthUserInfo
import com.sunrei.auth.provider.GoogleOAuthProvider
import com.sunrei.auth.routes.authRoutes
import com.sunrei.auth.service.AuthConfig
import com.sunrei.auth.service.AuthService
import com.sunrei.generated.dto.admin.CreateInstagramPostTextRequest
import com.sunrei.generated.dto.admin.CreateSourceRequest
import com.sunrei.generated.dto.admin.CreateSunreiRequest
import com.sunrei.generated.dto.admin.CreateSunreiSpotInline
import com.sunrei.generated.dto.admin.CreateYoutubeExtractionRunRequest
import com.sunrei.generated.dto.admin.CreateYoutubeVideoTextRequest
import com.sunrei.generated.dto.admin.InstagramTextKind
import com.sunrei.generated.dto.admin.PlaceInput
import com.sunrei.generated.dto.admin.SourceType as AdminSourceType
import com.sunrei.generated.dto.admin.UpdateSunreiRequest
import com.sunrei.generated.dto.admin.YoutubeExtractedPlaceInput
import com.sunrei.generated.dto.admin.YoutubeExtractionRunStatus
import com.sunrei.generated.dto.admin.YoutubeReviewStatus
import com.sunrei.generated.dto.admin.YoutubeTextKind
import com.sunrei.plugins.configureAuthentication
import com.sunrei.plugins.configureStatusPages
import com.sunrei.routes.admin.handleErrors
import com.sunrei.routes.app.mapRoutes
import com.sunrei.routes.app.placeRoutes
import com.sunrei.routes.app.searchRoutes
import com.sunrei.routes.app.sunreiRoutes
import com.sunrei.routes.app.tagRoutes
import com.sunrei.utils.PaginationToken
import io.ktor.client.HttpClient
import io.ktor.client.engine.cio.CIO
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.serialization.kotlinx.json.json
import io.ktor.server.application.install
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.plugins.contentnegotiation.ContentNegotiation
import io.ktor.server.routing.get
import io.ktor.server.routing.routing
import io.ktor.server.testing.testApplication
import kotlinx.coroutines.runBlocking
import kotlinx.datetime.Clock
import org.jetbrains.exposed.sql.transactions.transaction
import org.junit.Before
import org.junit.BeforeClass
import org.junit.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ServerBugsRegressionTest {
    private val placeService = PlaceService("test-secret")
    private val tagService = TagService("test-secret")
    private val sourceService = SourceService("test-secret")
    private val sunreiService = SunreiService(placeService, tagService, "test-secret")
    private val spotService = SunreiSpotService()
    private val searchService = SearchService()
    private val youtubeService = YoutubeService(sunreiService, "test-secret")
    private val instagramService = InstagramService(sunreiService, "test-secret")
    private val userService = UserService()

    companion object {
        @BeforeClass
        @JvmStatic
        fun startDb() {
            TestDatabase.connect()
        }
    }

    @Before
    fun resetData() {
        transaction {
            exec("TRUNCATE youtube_playlist, youtube_video, instagram_account, source, place, tag, \"user\" CASCADE")
        }
    }

    @Test
    fun `ULIDTimestampedTable records real insert time instead of JVM boot time`() {
        val before = Clock.System.now()
        Thread.sleep(5)
        val src = sourceService.create(CreateSourceRequest(AdminSourceType.YOUTUBE, "Fresh Channel"))
        val user = userService.create("fresh@example.com", "Fresh")
        assertTrue(src.createdAt >= before, "Source.createdAt (${src.createdAt}) should be >= $before")
        assertTrue(user.createdAt >= before, "User.createdAt (${user.createdAt}) should be >= $before")
    }

    @Test
    fun `search computes distanceMeters, real spotCount, and excludes unpublished or deleted spots`() {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Seoul Eats'),('src_del','YOUTUBE','Deleted Src')")
            exec("UPDATE source SET deleted_at = now() WHERE id = 'src_del'")
            exec(
                """
                INSERT INTO place(id,name,address,latitude,longitude,google_maps_id)
                VALUES ('p1','Gwangjang Market','Seoul Jongno',37.5700,126.9990,'gm_1')
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei(id,source_id,title,summary,published_at) VALUES
                ('s_pub','src1','Seoul Market Tour','Gwangjang food',now()),
                ('s_draft','src1','Draft Tour','Draft',NULL),
                ('s_from_del','src_del','Deleted Source Video','Hidden',now())
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES
                ('sp1','s_pub','p1','Spot 1',0),
                ('sp2','s_pub','p1','Spot 2',1),
                ('sp3','s_draft','p1','Draft Spot',0),
                ('sp4','s_from_del','p1','Deleted Src Spot',0)
                """.trimIndent()
            )
        }

        val result = searchService.search(q = "Gwangjang", centerLat = 37.5665, centerLng = 126.9780)
        assertEquals(1, result.places.size)
        val hit = result.places.first()
        assertNotNull(hit.distanceMeters, "Search hit must include computed distanceMeters")
        assertTrue(hit.distanceMeters!! > 100.0)
        assertEquals(2, hit.mentionCount, "Unpublished and deleted-source spots must not be counted")

        val sunreiResult = searchService.search(q = "Market Tour", centerLat = 37.5665, centerLng = 126.9780)
        assertEquals(1, sunreiResult.sunreis.size)
        assertEquals(2, sunreiResult.sunreis.first().spotCount, "Search sunrei summary must report actual spotCount")
    }

    @Test
    fun `public feed and bounds exclude spots from soft-deleted sources`() {
        transaction {
            exec("INSERT INTO source(id,type,name,deleted_at) VALUES ('src_del','YOUTUBE','Gone',now())")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','Hidden Place','Seoul',37.57,126.98)")
            exec("INSERT INTO sunrei(id,source_id,title,published_at) VALUES ('s1','src_del','Published On Deleted Source',now())")
            exec("INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES ('sp1','s1','p1','Spot',0)")
        }

        val inBounds = placeService.listInBoundsWithDistance(37.5, 126.9, 37.6, 127.1, 37.57, 126.98)
        assertEquals(0, inBounds.size, "Soft-deleted source places must not appear in public map bounds")

        val place = assertNotNull(placeService.getById("p1"))
        val feed = spotService.feedByPlaces(listOf(place to 0.0))
        assertEquals(0, feed.size, "Soft-deleted source mentions must not appear in feedByPlaces")
    }

    @Test
    fun `public source detail counts distinct places and returns null when source has no published sunreis`() {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan'),('src_draft','YOUTUBE','DraftOnly')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','Shared Place','Seoul',37.57,126.98)")
            exec(
                """
                INSERT INTO sunrei(id,source_id,title,published_at) VALUES
                ('s1','src1','Ep 1',now()),
                ('s2','src1','Ep 2',now()),
                ('s_draft','src_draft','Only Draft',NULL)
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES
                ('sp1','s1','p1','Visit 1',0),
                ('sp2','s2','p1','Visit 2',0)
                """.trimIndent()
            )
        }

        val detail = assertNotNull(sourceService.getPublicDetail("src1"))
        assertEquals(1, detail.source.placeCount, "Shared place across 2 sunreis must be counted once")
        assertNull(sourceService.getPublicDetail("src_draft"), "Draft-only source must not be exposed publicly")
    }

    @Test
    fun `findOrCreatePlace succeeds when a soft-deleted place had the same googleMapsId`() {
        transaction {
            exec(
                """
                INSERT INTO place(id,name,address,latitude,longitude,google_maps_id,deleted_at)
                VALUES ('p_old','Old Place','Seoul',37.5,127.0,'gm_reused',now())
                """.trimIndent()
            )
        }

        val newId = placeService.findOrCreatePlace("New Place", "Seoul", 37.5f, 127.0f, "gm_reused")
        assertTrue(newId != "p_old")
    }

    @Test
    fun `TagService excludes soft-deleted spots and sunreis from counts and detail`() {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','P','A',37.5,127.0)")
            exec("INSERT INTO sunrei(id,source_id,title,deleted_at) VALUES ('s_live','src1','Live',NULL),('s_del','src1','Del',now())")
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,deleted_at,sort_order) VALUES
                ('sp_live','s_live','p1','Live Spot',NULL,0),
                ('sp_del','s_live','p1','Del Spot',now(),1),
                ('sp_sunrei_del','s_del','p1','Spot On Del Sunrei',NULL,0)
                """.trimIndent()
            )
            exec("INSERT INTO tag(id,label_en,label_ko) VALUES ('t1','Ramen','라멘')")
            exec("INSERT INTO sunrei_spot_tag(sunrei_spot_id,tag_id) VALUES ('sp_live','t1'),('sp_del','t1'),('sp_sunrei_del','t1')")
        }

        val listed = tagService.list()
        assertEquals(1, listed.spotCountByTagId?.get("t1"))
        val detail = assertNotNull(tagService.getWithSpots("t1"))
        assertEquals(listOf("sp_live"), detail.spots.map { it.id })
    }

    @Test
    fun `SunreiService search is case-insensitive, delete preserves existing spot deletedAt, update enforces link uniqueness`() {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','P','A',37.5,127.0)")
        }

        val s1 = sunreiService.create(
            CreateSunreiRequest(
                sourceId = "src1",
                published = false,
                title = "Tokyo Ramen Tour",
                link = "https://youtube.com/watch?v=dup1",
                spots = listOf(
                    CreateSunreiSpotInline(
                        title = "Spot 1",
                        place = PlaceInput("P", "A", 37.5f, 127.0f)
                    )
                )
            )
        )
        val s2 = sunreiService.create(
            CreateSunreiRequest(sourceId = "src1", published = false, title = "Second", link = "https://youtube.com/watch?v=dup2")
        )

        assertEquals(listOf(s1.id), sunreiService.list(q = "tokyo ramen").data.map { it.id })

        assertFailsWith<ConflictException> {
            sunreiService.update(s2.id, UpdateSunreiRequest(link = "https://youtube.com/watch?v=dup1"))
        }

        val oldDeletedAt = "2020-01-01T00:00:00Z"
        transaction {
            exec("INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,deleted_at,sort_order) VALUES ('sp_old','${s1.id}','p1','Already Deleted','$oldDeletedAt',9)")
        }
        sunreiService.delete(s1.id)
        val preserved = transaction {
            exec("SELECT deleted_at FROM sunrei_spot WHERE id = 'sp_old'") { rs ->
                rs.next(); rs.getTimestamp(1).toInstant().toString()
            }
        }
        assertEquals(oldDeletedAt, preserved, "Deleting a Sunrei must not overwrite already soft-deleted spots' deletedAt")
    }

    @Test
    fun `YoutubeService createRun supersedes prior PENDING candidates`() {
        transaction {
            exec("INSERT INTO youtube_video(id,title,status) VALUES ('vid1','Video 1','PROCESSING')")
        }
        val now = Clock.System.now()
        val req = CreateYoutubeExtractionRunRequest(
            agent = "codex",
            status = YoutubeExtractionRunStatus.SUCCEEDED,
            startedAt = now,
            finishedAt = now,
            places = listOf(YoutubeExtractedPlaceInput(name = "Cafe One"))
        )
        youtubeService.createRun("vid1", req)
        youtubeService.createRun("vid1", req)

        val pending = youtubeService.listPlaces(YoutubeReviewStatus.PENDING, null, "vid1", null, 50)
        assertEquals(1, pending.totalElements, "Re-running extraction must supersede prior PENDING candidates")
    }

    @Test
    fun `PaginationToken rejects malformed token instead of silently returning null`() {
        val pt = PaginationToken("secret")
        assertNull(pt.decodeToken(null))
        assertFailsWith<IllegalArgumentException> {
            pt.decodeToken("not-a-valid-jwt")
        }
    }

    @Test
    fun `AuthService findOrCreateOAuthUser returns updated user profile`() = runBlocking {
        val authConfig = AuthConfig(jwtSecret = "test-jwt-secret", jwtIssuer = "sunrei", jwtExpirationDays = 7)
        val client = HttpClient(CIO)
        try {
            val authService = AuthService(authConfig, userService, GoogleOAuthProvider("cid", client))
            val (created, isNew1) = authService.findOrCreateOAuthUser(
                OAuthUserInfo("g1", OAuthProvider.GOOGLE, "a@example.com", "Old Name", null)
            )
            assertTrue(isNew1)
            assertEquals("Old Name", created.name)

            val (updated, isNew2) = authService.findOrCreateOAuthUser(
                OAuthUserInfo("g1", OAuthProvider.GOOGLE, "a@example.com", "New Name", null)
            )
            assertEquals(false, isNew2)
            assertEquals("New Name", updated.name, "findOrCreateOAuthUser must return the updated user, not stale pre-update copy")
        } finally {
            client.close()
        }
    }

    @Test
    fun `GET api auth me authenticates valid JWT and GET api places returns 404 for draft-only place`() = testApplication {
        val config = MapApplicationConfig(
            "auth.jwt.secret" to "test-jwt-secret",
            "auth.jwt.issuer" to "sunrei",
            "auth.jwt.expiration" to "7"
        )
        val authConfig = AuthConfig(jwtSecret = "test-jwt-secret", jwtIssuer = "sunrei", jwtExpirationDays = 7)
        val httpClient = HttpClient(CIO)
        val authService = AuthService(authConfig, userService, GoogleOAuthProvider("cid", httpClient))

        val user = userService.create("me@example.com", "Me")
        val jwt = authService.generateJWT(user)
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p_draft','Draft Place','Seoul',37.5,127.0)")
            exec("INSERT INTO sunrei(id,source_id,title,published_at) VALUES ('s_draft','src1','Draft',NULL)")
            exec("INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES ('sp1','s_draft','p_draft','Spot',0)")
        }

        application {
            install(ContentNegotiation) { json() }
            configureAuthentication(config)
            routing {
                authRoutes(authService)
                placeRoutes(placeService, spotService)
            }
        }

        try {
            val unauth = client.get("/api/auth/me")
            assertEquals(HttpStatusCode.Unauthorized, unauth.status)

            val authed = client.get("/api/auth/me") {
                header(HttpHeaders.Authorization, "Bearer $jwt")
            }
            assertEquals(HttpStatusCode.OK, authed.status, "GET /api/auth/me must accept valid JWT")

            val draftPlace = client.get("/places/p_draft")
            assertEquals(HttpStatusCode.NotFound, draftPlace.status, "Draft-only place must return 404 on public API")
        } finally {
            httpClient.close()
        }
    }

    @Test
    fun `StatusPages maps domain errors properly and hides unexpected exceptions as 500`() = testApplication {
        application {
            install(ContentNegotiation) { json() }
            configureStatusPages()
            routing {
                get("/boom") {
                    call.handleErrors { error("secret db details") }
                }
                get("/bad") {
                    call.handleErrors { throw IllegalArgumentException("bad input") }
                }
                get("/conflict") {
                    call.handleErrors { throw ConflictException("duplicate", "id-1") }
                }
                get("/missing") {
                    call.handleErrors { throw NotFoundException("nope") }
                }
            }
        }

        val boom = client.get("/boom")
        assertEquals(HttpStatusCode.InternalServerError, boom.status)
        assertTrue(!boom.bodyAsText().contains("secret db details"))

        assertEquals(HttpStatusCode.BadRequest, client.get("/bad").status)
        assertEquals(HttpStatusCode.Conflict, client.get("/conflict").status)
        assertEquals(HttpStatusCode.NotFound, client.get("/missing").status)
    }

    @Test
    fun `place and source admin list paginate deterministically with ID tie-breaker when createdAt ties`() {
        transaction {
            val ts = "2026-12-01T00:00:00Z"
            listOf("p1", "p2", "p3", "p4", "p5", "p6").forEachIndexed { idx, id ->
                exec(
                    """
                    INSERT INTO place(id, name, address, latitude, longitude, created_at, updated_at)
                    VALUES ('$id', 'Place $idx', 'Seoul', 37.5, 127.0, '$ts', '$ts')
                    """.trimIndent()
                )
            }
            listOf("s1", "s2", "s3", "s4", "s5", "s6").forEachIndexed { idx, id ->
                exec(
                    """
                    INSERT INTO source(id, type, name, created_at, updated_at)
                    VALUES ('$id', 'YOUTUBE', 'Source $idx', '$ts', '$ts')
                    """.trimIndent()
                )
            }
        }

        val placeIds = mutableListOf<String>()
        var placeToken: String? = null
        do {
            val page = placeService.list(nextToken = placeToken, size = 2)
            placeIds += page.data.map { it.id }
            placeToken = page.nextToken
        } while (placeToken != null)
        assertEquals(listOf("p6", "p5", "p4", "p3", "p2", "p1"), placeIds)

        val sourceIds = mutableListOf<String>()
        var sourceToken: String? = null
        do {
            val page = sourceService.list(nextToken = sourceToken, size = 2)
            sourceIds += page.data.map { it.id }
            sourceToken = page.nextToken
        } while (sourceToken != null)
        assertEquals(listOf("s6", "s5", "s4", "s3", "s2", "s1"), sourceIds)
    }

    @Test
    fun `youtube and instagram text storage preserves multi-language BCP-47 OCR tags longer than 16 chars`() {
        transaction {
            exec("INSERT INTO youtube_video(id, title, channel_id, channel_title, status) VALUES ('vid_ocr_lang', 'OCR Video', 'ch1', 'Chan', 'PROCESSING')")
            exec("INSERT INTO instagram_account(id, username, name) VALUES ('ig_acc_1', 'demo_ig', 'Demo IG')")
            exec("INSERT INTO instagram_post(id, account_id, shortcode, permalink, media_type, title, posted_at, status) VALUES ('ig_post_1', 'ig_acc_1', 'sc1', 'https://instagram.com/p/sc1/', 'VIDEO', 'Reel Title', now(), 'PROCESSING')")
        }

        val bcp47 = "ko-KR,ja-JP,en-US"
        val ytText = youtubeService.createText(
            "vid_ocr_lang",
            CreateYoutubeVideoTextRequest(kind = YoutubeTextKind.OCR, language = bcp47, fullText = "sample")
        )
        assertEquals(bcp47, ytText.language)

        val veryLongLang = "ko-KR,ja-JP,en-US,zh-Hans,zh-Hant,fr-FR,de-DE,es-ES,it-IT,pt-BR,vi-VN"
        val ytCapped = youtubeService.createText(
            "vid_ocr_lang",
            CreateYoutubeVideoTextRequest(kind = YoutubeTextKind.OCR, language = veryLongLang, fullText = "long")
        )
        assertEquals(veryLongLang.take(64), ytCapped.language)

        val igText = instagramService.createText(
            "ig_post_1",
            CreateInstagramPostTextRequest(kind = InstagramTextKind.OCR, language = bcp47, fullText = "sample")
        )
        assertEquals(bcp47, igText.language)
    }

    @Test
    fun `map bounds query handles antimeridian crossing and rejects non-finite or invalid coordinates`() = testApplication {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','World Tour')")
            exec(
                """
                INSERT INTO place(id,name,address,latitude,longitude) VALUES
                ('p_seoul','Seoul Spot','Seoul',37.5665,126.9780),
                ('p_honolulu','Honolulu Spot','Honolulu',21.3069,-157.8583),
                ('p_paris','Paris Spot','Paris',48.8566,2.3522)
                """.trimIndent()
            )
            exec("INSERT INTO sunrei(id,source_id,title,published_at) VALUES ('s1','src1','Pacific Trip',now())")
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES
                ('sp1','s1','p_seoul','Seoul',0),
                ('sp2','s1','p_honolulu','Honolulu',1),
                ('sp3','s1','p_paris','Paris',2)
                """.trimIndent()
            )
        }

        val pacificPlaces = placeService.listInBoundsWithDistance(
            swLat = 15.0,
            swLng = 120.0,
            neLat = 50.0,
            neLng = -150.0,
            centerLat = 37.5665,
            centerLng = 126.9780
        ).map { it.first.id }
        assertEquals(listOf("p_seoul", "p_honolulu"), pacificPlaces)

        application {
            install(ContentNegotiation) { json() }
            configureStatusPages()
            routing {
                mapRoutes(placeService, spotService)
                searchRoutes(searchService)
                sunreiRoutes(sunreiService)
            }
        }

        for (badUrl in listOf(
            "/map?swLat=NaN&swLng=126.8&neLat=37.6&neLng=127.1",
            "/map?swLat=37.4&swLng=126.8&neLat=37.6&neLng=127.1&centerLat=NaN&centerLng=126.9",
            "/map?swLat=37.4&swLng=Infinity&neLat=37.6&neLng=127.1",
            "/map?swLat=200&swLng=126.8&neLat=300&neLng=127.1",
            "/map?swLat=38.0&swLng=126.8&neLat=37.0&neLng=127.1",
            "/search?q=Seoul&centerLat=NaN&centerLng=126.9",
            "/search?q=Seoul&centerLat=95&centerLng=126.9",
            "/sunreis/s1?centerLat=NaN&centerLng=126.9"
        )) {
            val res = client.get(badUrl)
            val text = res.bodyAsText()
            assertEquals(HttpStatusCode.BadRequest, res.status, "Expected 400 for $badUrl, got ${res.status}: $text")
            assertTrue(!text.contains("JsonBuilder"), "Must not leak internal serialization details for $badUrl: $text")
        }
    }

    @Test
    fun `POST api auth google returns 400 instead of 500 on malformed JSON`() = testApplication {
        val config = MapApplicationConfig(
            "auth.jwt.secret" to "test-jwt-secret",
            "auth.jwt.issuer" to "sunrei",
            "auth.jwt.expiration" to "7"
        )
        val authConfig = AuthConfig(jwtSecret = "test-jwt-secret", jwtIssuer = "sunrei", jwtExpirationDays = 7)
        val httpClient = HttpClient(CIO)
        val authService = AuthService(authConfig, userService, GoogleOAuthProvider("cid", httpClient))

        application {
            install(ContentNegotiation) { json() }
            configureStatusPages()
            configureAuthentication(config)
            routing {
                authRoutes(authService)
            }
        }

        try {
            val res = client.post("/api/auth/google") {
                contentType(ContentType.Application.Json)
                setBody("{malformed-json")
            }
            assertEquals(HttpStatusCode.BadRequest, res.status)
        } finally {
            httpClient.close()
        }
    }

    @Test
    fun `LIKE queries escape wildcard characters while matching literal percent and underscore`() {
        transaction {
            exec(
                """
                INSERT INTO source(id,type,name) VALUES
                ('src_plain','YOUTUBE','Normal Channel'),
                ('src_under','INSTAGRAM','seoul_eats')
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO place(id,name,address,latitude,longitude) VALUES
                ('p_plain','Plain Cafe','Seoul',37.56,126.98),
                ('p_pct','100% Juice Bar','Seoul',37.57,126.99)
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei(id,source_id,title,summary,published_at) VALUES
                ('s_plain','src_plain','Normal Title','Plain summary',now()),
                ('s_pct','src_under','100% Real Seoul','seoul_eats pick',now())
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES
                ('sp1','s_plain','p_plain','Spot 1',0),
                ('sp2','s_pct','p_pct','Spot 2',0)
                """.trimIndent()
            )
            exec("INSERT INTO tag(id,label_en,label_ko) VALUES ('t_plain','Coffee','커피'),('t_pct','100%','100%')")
        }

        val searchPct = searchService.search("%", null, null)
        assertEquals(listOf("p_pct"), searchPct.places.map { it.place.id })
        assertEquals(emptyList(), searchPct.sources.map { it.id })
        assertEquals(listOf("s_pct"), searchPct.sunreis.map { it.id })

        val searchUnder = searchService.search("_", null, null)
        assertEquals(emptyList(), searchUnder.places.map { it.place.id })
        assertEquals(listOf("src_under"), searchUnder.sources.map { it.id })
        assertEquals(listOf("s_pct"), searchUnder.sunreis.map { it.id })

        assertEquals(listOf("p_pct"), placeService.list(q = "%").data.map { it.id })
        assertEquals(listOf("src_under"), sourceService.list(q = "_").data.map { it.id })
        assertEquals(listOf("src_under"), sourceService.listPublic(q = "_").map { it.id })
        assertEquals(listOf("s_pct"), sunreiService.list(q = "%").data.map { it.id })
        assertEquals(listOf("t_pct"), tagService.search("%").map { it.id })
    }

    @Test
    fun `SearchService fallback thumbnail follows spot sortOrder instead of ULID order`() {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','Cafe','Seoul',37.56,126.98)")
            exec("INSERT INTO sunrei(id,source_id,title,published_at) VALUES ('s1','src1','Ordered Series',now())")
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,source_link,sort_order) VALUES
                ('sp_01_older','s1','p1','Second','https://www.youtube.com/watch?v=dQw4w9WgXcQ',1),
                ('sp_02_newer','s1','p1','First','https://www.youtube.com/watch?v=M7lc1UVf-VE',0)
                """.trimIndent()
            )
        }

        val hit = searchService.search("Ordered Series", null, null).sunreis.single()
        val thumbUrl = hit.images.firstOrNull()?.images?.firstOrNull()?.url
        assertEquals("https://i.ytimg.com/vi/M7lc1UVf-VE/hqdefault.jpg", thumbUrl)
    }

    @Test
    fun `public tags endpoint returns only tags attached to published spots`() = testApplication {
        transaction {
            exec("INSERT INTO source(id,type,name) VALUES ('src1','YOUTUBE','Chan')")
            exec("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p1','Cafe','Seoul',37.56,126.98)")
            exec(
                """
                INSERT INTO sunrei(id,source_id,title,published_at) VALUES
                ('s_pub','src1','Published',now()),
                ('s_draft','src1','Draft',NULL)
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO sunrei_spot(id,sunrei_id,place_id,title,sort_order) VALUES
                ('sp_pub','s_pub','p1','Pub Spot',0),
                ('sp_draft','s_draft','p1','Draft Spot',0)
                """.trimIndent()
            )
            exec(
                """
                INSERT INTO tag(id,label_en,label_ko) VALUES
                ('t_pub','Coffee','커피'),
                ('t_draft','Draft Only','드래프트전용'),
                ('t_unused','Unused','미사용')
                """.trimIndent()
            )
            exec("INSERT INTO sunrei_spot_tag(sunrei_spot_id,tag_id) VALUES ('sp_pub','t_pub'),('sp_draft','t_draft')")
        }

        application {
            install(ContentNegotiation) { json() }
            routing {
                tagRoutes(tagService)
            }
        }

        val res = client.get("/tags")
        assertEquals(HttpStatusCode.OK, res.status)
        val body = res.bodyAsText()
        assertTrue(body.contains("t_pub"), "Published tag must be exposed: $body")
        assertTrue(!body.contains("t_draft"), "Draft-only tag must not be exposed: $body")
        assertTrue(!body.contains("t_unused"), "Unused tag must not be exposed: $body")
    }
}
