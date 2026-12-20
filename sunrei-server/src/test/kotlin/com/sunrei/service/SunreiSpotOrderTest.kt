package com.sunrei.service

import com.sunrei.TestDatabase
import com.sunrei.generated.dto.admin.CreateSunreiRequest
import com.sunrei.generated.dto.admin.CreateSunreiSpotInline
import com.sunrei.generated.dto.admin.PlaceInput
import com.sunrei.generated.dto.admin.UpdateSunreiRequest
import com.sunrei.generated.dto.admin.UpdateSunreiSpotInline
import org.flywaydb.core.Flyway
import org.jetbrains.exposed.sql.transactions.transaction
import org.junit.Before
import org.junit.BeforeClass
import org.junit.Test
import java.sql.DriverManager
import kotlin.test.assertEquals
import kotlin.test.assertNotNull

class SunreiSpotOrderTest {
    private val placeService = PlaceService("test-secret")
    private val service = SunreiService(placeService, TagService("test-secret"), "test-secret")
    private val spotService = SunreiSpotService()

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
            exec("INSERT INTO source(id,type,name) VALUES ('order-source','YOUTUBE','Order test')")
        }
    }

    private fun spot(name: String, latitude: Double = 37.56) = CreateSunreiSpotInline(
        title = name,
        context = "Context for $name",
        sourceLink = "https://example.com/$name",
        place = PlaceInput(name, "Seoul", latitude.toFloat(), 126.98f, googleMapsId = "test-$name")
    )

    @Test
    fun `reordering and saving preserves spot IDs and content`() {
        val created = service.create(CreateSunreiRequest("order-source", false, "Ordered", spots = listOf(spot("first"), spot("second"))))
        val wanted = created.spots.reversed()
        service.update(created.id, UpdateSunreiRequest(spots = wanted.map { UpdateSunreiSpotInline(title = it.title, id = it.id) }))
        assertEquals(wanted, assertNotNull(service.getById(created.id)).spots)
        service.update(created.id, UpdateSunreiRequest(summary = "Top-level edit"))
        assertEquals(wanted, assertNotNull(service.getById(created.id)).spots)
    }

    @Test
    fun `new spots from both form saves and collection append in order`() {
        val created = service.create(CreateSunreiRequest("order-source", false, "Ordered", spots = listOf(spot("first"), spot("second"))))
        service.update(created.id, UpdateSunreiRequest(spots = listOf(
            UpdateSunreiSpotInline(title = "second", id = created.spots[1].id),
            UpdateSunreiSpotInline(title = "third", place = spot("third").place),
            UpdateSunreiSpotInline(title = "first", id = created.spots[0].id)
        )))
        service.addSpot(created.id, spot("fourth"))
        assertEquals(listOf("second", "third", "first", "fourth"), assertNotNull(service.getById(created.id)).spots.map { it.title })
    }

    @Test
    fun `distance takes priority over stored display order`() {
        val created = service.create(CreateSunreiRequest("order-source", true, "Distances", spots = listOf(
            spot("far", latitude = 37.66), spot("near", latitude = 37.56)
        )))
        assertEquals(listOf("far", "near"), assertNotNull(service.getById(created.id)).spots.map { it.title })
        assertEquals(listOf("near", "far"), assertNotNull(service.getPublishedWithSpots(created.id, 37.56, 126.98)).spots.map { it.title })
    }

    @Test
    fun `place detail spots and representative mention follow saved display order`() {
        val sharedPlace = PlaceInput("Hirokiya Roppongi", "Tokyo", 35.662f, 139.734f, googleMapsId = "place-hirokiya")
        val created = service.create(
            CreateSunreiRequest(
                sourceId = "order-source",
                published = true,
                title = "Tokyo Series",
                spots = listOf(
                    CreateSunreiSpotInline("first", "Context first", "https://www.youtube.com/watch?v=aaaaaaaaaaa", place = sharedPlace),
                    CreateSunreiSpotInline("second", "Context second", "https://www.youtube.com/watch?v=bbbbbbbbbbb", place = sharedPlace),
                    CreateSunreiSpotInline("third", "Context third", "https://www.youtube.com/watch?v=ccccccccccc", place = sharedPlace)
                )
            )
        )
        // 다른 Sunrei가 많아지면 플래너가 sunrei_id 인덱스가 아닌 place_id 기준 스캔을 택하므로 ORDER BY가 없으면 힙 순서로 돌아온다.
        transaction {
            repeat(30) { idx ->
                exec("INSERT INTO sunrei(id,source_id,title,published_at) VALUES ('other-sr-$idx','order-source','Other $idx',NOW())")
            }
            exec("ANALYZE sunrei; ANALYZE sunrei_spot;")
            exec("UPDATE sunrei_spot SET sort_order = 0, context = 'Context third updated' WHERE id = '${created.spots[2].id}'")
            exec("UPDATE sunrei_spot SET sort_order = 2 WHERE id = '${created.spots[0].id}'")
        }

        val placeId = created.spots[0].place.id
        val place = assertNotNull(placeService.getById(placeId))
        val detailSpots = spotService.listPublishedSpotsByPlace(placeId)
        assertEquals(listOf("third", "second", "first"), detailSpots.map { it.title })

        val mention = spotService.feedByPlaces(listOf(place to null)).single().mentions.single()
        assertEquals(created.spots[2].id, mention.spotId)
        assertEquals("Context third updated", mention.context)
    }

    @Test
    fun `migration backfills existing rows by creation time and ID`() {
        DriverManager.getConnection(TestDatabase.jdbcUrl, TestDatabase.username, TestDatabase.password).use { connection ->
            connection.createStatement().use {
                it.execute("DROP DATABASE IF EXISTS spot_order_migration_test")
                it.execute("CREATE DATABASE spot_order_migration_test")
            }
        }
        val url = TestDatabase.jdbcUrl.substringBeforeLast('/') + "/spot_order_migration_test"
        Flyway.configure().dataSource(url, TestDatabase.username, TestDatabase.password)
            .locations("classpath:db/migration").target("5").load().migrate()
        DriverManager.getConnection(url, TestDatabase.username, TestDatabase.password).use { connection ->
            connection.createStatement().use { statement ->
                statement.execute("INSERT INTO source(id,type,name) VALUES ('s','YOUTUBE','Migration')")
                statement.execute("INSERT INTO sunrei(id,source_id,title) VALUES ('sr','s','Migration')")
                statement.execute("INSERT INTO place(id,name,address,latitude,longitude) VALUES ('p','Place','Seoul',37.56,126.98)")
                statement.execute("""
                    INSERT INTO sunrei_spot(id,title,place_id,sunrei_id,created_at) VALUES
                    ('c','C','p','sr','2021-01-01T00:00:00Z'),
                    ('a','A','p','sr','2021-01-01T00:00:00Z'),
                    ('b','B','p','sr','2020-01-01T00:00:00Z')
                """.trimIndent())
            }
        }
        Flyway.configure().dataSource(url, TestDatabase.username, TestDatabase.password)
            .locations("classpath:db/migration").load().migrate()
        DriverManager.getConnection(url, TestDatabase.username, TestDatabase.password).use { connection ->
            connection.createStatement().use { statement ->
                statement.executeQuery("SELECT id, sort_order FROM sunrei_spot ORDER BY sort_order,id").use { rows ->
                    val ordered = mutableListOf<Pair<String, Int>>()
                    while (rows.next()) ordered.add(rows.getString(1) to rows.getInt(2))
                    assertEquals(listOf("b" to 0, "a" to 1, "c" to 2), ordered)
                }
            }
        }
    }
}
