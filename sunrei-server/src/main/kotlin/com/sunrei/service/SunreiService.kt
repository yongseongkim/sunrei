package com.sunrei.service

import com.sunrei.database.Places
import com.sunrei.database.Sources
import com.sunrei.database.SunreiSpots
import com.sunrei.database.SunreiSpotTags
import com.sunrei.database.Sunreis
import com.sunrei.database.Tags
import com.sunrei.database.insertAndGetId
import com.sunrei.generated.dto.admin.CreateSunreiRequest
import com.sunrei.generated.dto.admin.CreateSunreiSpotInline
import com.sunrei.generated.dto.admin.ListSunreisResult
import com.sunrei.generated.dto.admin.MultiSizeImageDTO
import com.sunrei.generated.dto.admin.PlaceInput
import com.sunrei.generated.dto.admin.SunreiSort
import com.sunrei.generated.dto.admin.UpdateSunreiRequest
import com.sunrei.generated.dto.admin.UpdateSunreiSpotInline
import com.sunrei.model.Place
import com.sunrei.model.Source
import com.sunrei.model.SourceType
import com.sunrei.model.Sunrei
import com.sunrei.model.SunreiSpot
import com.sunrei.model.Tag
import com.sunrei.routes.admin.converter.toDTO
import com.sunrei.routes.admin.converter.toModel
import com.sunrei.utils.PaginationToken
import kotlinx.datetime.Clock
import org.jetbrains.exposed.sql.Expression
import org.jetbrains.exposed.sql.ResultRow
import org.jetbrains.exposed.sql.SortOrder
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.alias
import org.jetbrains.exposed.sql.and
import org.jetbrains.exposed.sql.andWhere
import org.jetbrains.exposed.sql.lowerCase
import org.jetbrains.exposed.sql.deleteWhere
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.max
import org.jetbrains.exposed.sql.or
import org.jetbrains.exposed.sql.select
import org.jetbrains.exposed.sql.transactions.transaction
import org.jetbrains.exposed.sql.update

class SunreiService(
    private val placeService: PlaceService,
    private val tagService: TagService,
    pageTokenSecret: String
) {
    private val pageToken = PaginationToken(pageTokenSecret)

    fun list(
        nextToken: String? = null,
        size: Int = 20,
        q: String? = null,
        sourceId: String? = null,
        published: Boolean? = null,
        sort: SunreiSort = SunreiSort.CREATED_DESC,
        sourceType: SourceType? = null
    ): ListSunreisResult {
        val tokenData = pageToken.decodeToken(nextToken)
        val offset = tokenData?.offset ?: 0
        val effectiveSize = tokenData?.size ?: size

        return transaction {
            var query = Sunreis.select { Sunreis.deletedAt.isNull() }

            if (!q.isNullOrBlank()) {
                val term = likeContainsPattern(q)
                query = query.andWhere {
                    (Sunreis.title.lowerCase() like term) or
                        (Sunreis.summary.lowerCase() like term) or
                        (Sunreis.description.lowerCase() like term)
                }
            }
            if (sourceId != null) {
                query = query.andWhere { Sunreis.sourceId eq sourceId }
            }
            if (sourceType != null) {
                query = query.andWhere {
                    Sunreis.sourceId inSubQuery Sources.slice(Sources.id).select {
                        (Sources.type eq sourceType.name) and Sources.deletedAt.isNull()
                    }
                }
            }
            if (published != null) {
                query = query.andWhere {
                    if (published) Sunreis.publishedAt.isNotNull() else Sunreis.publishedAt.isNull()
                }
            }

            val totalElements = query.count().toInt()
            val ordering = when (sort) {
                SunreiSort.CREATED_DESC -> Sunreis.createdAt to SortOrder.DESC
                SunreiSort.UPDATED_DESC -> Sunreis.updatedAt to SortOrder.DESC
                SunreiSort.TITLE_ASC -> Sunreis.title to SortOrder.ASC
            }
            val rows = query
                .orderBy(ordering, Sunreis.id to SortOrder.DESC)
                .limit(effectiveSize, offset.toLong())
                .toList()

            val results = buildSunreiList(rows)
            val newNextToken = pageToken.createNextPageToken(offset, effectiveSize, totalElements)

            ListSunreisResult(
                data = results.map { it.toDTO() },
                totalSize = results.size,
                totalElements = totalElements,
                nextToken = newNextToken
            )
        }
    }

    fun getById(id: String): Sunrei? = transaction {
        val row = Sunreis.select { (Sunreis.id eq id) and (Sunreis.deletedAt.isNull()) }
            .firstOrNull() ?: return@transaction null

        val source = fetchSourcesByIds(listOf(row[Sunreis.sourceId]))[row[Sunreis.sourceId]]
        val spots = fetchSpotsBySunreiIds(listOf(id))[id] ?: emptyList()
        buildSunreiFromRow(row, source, spots)
    }

    fun getPublishedWithSpots(id: String, centerLat: Double? = null, centerLng: Double? = null): Sunrei? = transaction {
        val row = (Sunreis innerJoin Sources).select {
            (Sunreis.id eq id) and
                (Sunreis.deletedAt.isNull()) and
                (Sunreis.publishedAt.isNotNull()) and
                (Sources.deletedAt.isNull())
        }.firstOrNull() ?: return@transaction null

        val source = fetchSourcesByIds(listOf(row[Sunreis.sourceId]))[row[Sunreis.sourceId]]
        val spots = fetchSpotsBySunreiIds(listOf(id), centerLat, centerLng)[id] ?: emptyList()
        buildSunreiFromRow(row, source, spots)
    }

    fun create(request: CreateSunreiRequest): Sunrei = transaction {
        requireSourceExists(request.sourceId)

        if (request.link != null) {
            val existing = Sunreis.select {
                (Sunreis.link eq request.link) and (Sunreis.deletedAt.isNull())
            }.firstOrNull()
            if (existing != null) {
                throw ConflictException("Sunrei with this link already exists", existing[Sunreis.id])
            }
        }

        val now = Clock.System.now()
        val sunreiId = Sunreis.insertAndGetId { stmt ->
            stmt[Sunreis.sourceId] = request.sourceId
            stmt[Sunreis.publishedAt] = if (request.published) now else null
            stmt[Sunreis.createdAt] = now
            stmt[Sunreis.updatedAt] = now
            stmt[Sunreis.title] = request.title
            stmt[Sunreis.summary] = request.summary
            stmt[Sunreis.description] = request.description
            stmt[Sunreis.link] = request.link
            stmt[Sunreis.images] = request.images?.map { it.toModel() } ?: emptyList()
        }

        request.spots?.forEachIndexed { index, spot -> createSunreiSpot(sunreiId, spot, index) }

        getById(sunreiId) ?: error("Failed to create Sunrei")
    }

    fun update(id: String, request: UpdateSunreiRequest): Sunrei? = transaction {
        val existing = Sunreis.select { (Sunreis.id eq id) and (Sunreis.deletedAt.isNull()) }
            .forUpdate().firstOrNull() ?: return@transaction null
        val currentPublishedAt = existing[Sunreis.publishedAt]

        request.sourceId?.let { requireSourceExists(it) }
        request.link?.let { newLink ->
            Sunreis.select {
                (Sunreis.link eq newLink) and (Sunreis.id neq id) and (Sunreis.deletedAt.isNull())
            }.firstOrNull()?.let {
                throw ConflictException("Sunrei with this link already exists", it[Sunreis.id])
            }
        }

        Sunreis.update({ Sunreis.id eq id }) { stmt ->
            request.sourceId?.let { stmt[Sunreis.sourceId] = it }
            request.title?.let { stmt[Sunreis.title] = it }
            request.summary?.let { stmt[Sunreis.summary] = it }
            request.description?.let { stmt[Sunreis.description] = it }
            request.link?.let { stmt[Sunreis.link] = it }
            request.images?.let { stmt[Sunreis.images] = it.map { img -> img.toModel() } }
            request.published?.let { published ->
                when (published) {
                    // 이미 공개된 Sunrei를 다시 저장해도 처음 공개한 시각을 유지한다.
                    true -> if (currentPublishedAt == null) stmt[Sunreis.publishedAt] = Clock.System.now()
                    false -> stmt[Sunreis.publishedAt] = null
                }
            }
            stmt[Sunreis.updatedAt] = Clock.System.now()
        }

        request.spots?.let { spotRequests ->
            val existingSpotIds = SunreiSpots
                .select { (SunreiSpots.sunreiId eq id) and (SunreiSpots.deletedAt.isNull()) }
                .map { it[SunreiSpots.id] }

            spotRequests.forEachIndexed { index, spot ->
                when {
                    spot.id != null && spot.id in existingSpotIds && spot.delete == true ->
                        softDeleteSpot(spot.id)

                    spot.id != null && spot.id in existingSpotIds ->
                        updateSunreiSpot(spot.id, spot, index)

                    spot.id == null && spot.delete != true ->
                        createSunreiSpot(id, spot, index)
                    // 삭제 표시가 붙은 새 spot과 이 Sunrei에 없는 id는 무시한다.
                }
            }

            val requestSpotIds = spotRequests.mapNotNull { it.id }
            val omitted = existingSpotIds.filter { it !in requestSpotIds }
            if (omitted.isNotEmpty()) softDeleteSpots(omitted)
        }

        getById(id)
    }

    fun delete(id: String): Boolean = transaction {
        val now = Clock.System.now()
        val updated = Sunreis.update({ (Sunreis.id eq id) and (Sunreis.deletedAt.isNull()) }) { stmt ->
            stmt[Sunreis.deletedAt] = now
            stmt[Sunreis.updatedAt] = now
        }

        if (updated > 0) {
            SunreiSpots.update({ (SunreiSpots.sunreiId eq id) and (SunreiSpots.deletedAt.isNull()) }) {
                it[deletedAt] = now
            }
        }
        updated > 0
    }

    /** update와 달리 다른 spot은 건드리지 않고 spot 하나만 추가한다. */
    fun addSpot(sunreiId: String, spot: CreateSunreiSpotInline): String = transaction {
        val exists = Sunreis.select { (Sunreis.id eq sunreiId) and (Sunreis.deletedAt.isNull()) }.count() > 0
        require(exists) { "Sunrei not found: $sunreiId" }
        val spotId = createSunreiSpot(sunreiId, spot)
        Sunreis.update({ Sunreis.id eq sunreiId }) { it[Sunreis.updatedAt] = Clock.System.now() }
        spotId
    }

    private fun createSunreiSpot(sunreiId: String, spot: CreateSunreiSpotInline, sortOrder: Int? = null): String =
        doCreateSpot(
            sunreiId, spot.title, spot.context, spot.sourceLink,
            spot.place, spot.images, spot.tagIds, spot.tagLabels, sortOrder
        )

    private fun createSunreiSpot(sunreiId: String, spot: UpdateSunreiSpotInline, sortOrder: Int): String =
        doCreateSpot(
            sunreiId, spot.title, spot.context, spot.sourceLink,
            spot.place, spot.images, spot.tagIds, spot.tagLabels, sortOrder
        )

    @Suppress("UNUSED_PARAMETER")
    private fun doCreateSpot(
        sunreiId: String,
        title: String,
        context: String?,
        sourceLink: String?,
        place: PlaceInput?,
        images: List<MultiSizeImageDTO>?,
        tagIds: List<String>?,
        tagLabels: List<String>?,
        sortOrder: Int?
    ): String {
        val placeId = place?.let {
            placeService.resolvePlace(it)
        } ?: error("Place is required for SunreiSpot")

        val spotId = SunreiSpots.insertAndGetId { stmt ->
            stmt[SunreiSpots.sunreiId] = sunreiId
            stmt[SunreiSpots.sortOrder] = sortOrder ?: nextSpotOrder(sunreiId)
            stmt[SunreiSpots.title] = title
            stmt[SunreiSpots.context] = context
            stmt[SunreiSpots.placeId] = placeId
            stmt[SunreiSpots.sourceLink] = sourceLink
            stmt[SunreiSpots.images] = images?.map { it.toModel() } ?: emptyList()
        }

        resolveTagIds(tagIds, tagLabels)?.forEach { tagId ->
            SunreiSpotTags.insert {
                it[SunreiSpotTags.sunreiSpotId] = spotId
                it[SunreiSpotTags.tagId] = tagId
            }
        }
        return spotId
    }

    private fun nextSpotOrder(sunreiId: String): Int {
        val highest = SunreiSpots.sortOrder.max()
        return (SunreiSpots.slice(highest)
            .select { (SunreiSpots.sunreiId eq sunreiId) and SunreiSpots.deletedAt.isNull() }
            .firstOrNull()?.get(highest) ?: -1) + 1
    }

    private fun updateSunreiSpot(spotId: String, spot: UpdateSunreiSpotInline, sortOrder: Int) {
        SunreiSpots.update({ SunreiSpots.id eq spotId }) { stmt ->
            stmt[SunreiSpots.title] = spot.title
            stmt[SunreiSpots.sortOrder] = sortOrder
            spot.context?.let { stmt[SunreiSpots.context] = it }
            spot.sourceLink?.let { stmt[SunreiSpots.sourceLink] = it }
            spot.place?.let { placeInput ->
                stmt[SunreiSpots.placeId] = placeService.resolvePlace(placeInput)
            }
            spot.images?.let { stmt[SunreiSpots.images] = it.map { img -> img.toModel() } }
            stmt[SunreiSpots.updatedAt] = Clock.System.now()
        }

        val resolved = resolveTagIds(spot.tagIds, spot.tagLabels)
        if (resolved != null) {
            SunreiSpotTags.deleteWhere { SunreiSpotTags.sunreiSpotId eq spotId }
            resolved.forEach { tagId ->
                SunreiSpotTags.insert {
                    it[SunreiSpotTags.sunreiSpotId] = spotId
                    it[SunreiSpotTags.tagId] = tagId
                }
            }
        }
    }

    /** tagIds와 tagLabels가 둘 다 없으면 태그를 바꾸지 않는다는 뜻이므로 null을 돌려준다. */
    private fun resolveTagIds(tagIds: List<String>?, tagLabels: List<String>?): List<String>? {
        if (tagIds == null && tagLabels == null) return null
        val ids = (tagIds ?: emptyList()).toMutableList()
        tagLabels?.forEach { label -> ids.add(tagService.findOrCreateByKoLabel(label).id) }
        return ids.distinct()
    }

    private fun softDeleteSpot(spotId: String) = softDeleteSpots(listOf(spotId))

    private fun softDeleteSpots(spotIds: List<String>) {
        if (spotIds.isEmpty()) return
        SunreiSpots.update({ SunreiSpots.id inList spotIds }) { it[deletedAt] = Clock.System.now() }
    }

    private fun requireSourceExists(sourceId: String) {
        val exists = Sources.select { (Sources.id eq sourceId) and (Sources.deletedAt.isNull()) }.count() > 0
        require(exists) { "Source $sourceId not found" }
    }

    private fun buildSunreiList(rows: List<ResultRow>): List<Sunrei> {
        if (rows.isEmpty()) return emptyList()

        val sunreiIds = rows.map { it[Sunreis.id] }
        val sourceIds = rows.map { it[Sunreis.sourceId] }.distinct()

        val sourcesById = fetchSourcesByIds(sourceIds)
        val spotsBySunrei = fetchSpotsBySunreiIds(sunreiIds)

        return rows.map { row ->
            val sunreiId = row[Sunreis.id]
            buildSunreiFromRow(
                row,
                source = sourcesById[row[Sunreis.sourceId]],
                spots = spotsBySunrei[sunreiId] ?: emptyList()
            )
        }
    }

    private fun buildSunreiFromRow(row: ResultRow, source: Source?, spots: List<SunreiSpot>): Sunrei = Sunrei(
        id = row[Sunreis.id],
        sourceId = row[Sunreis.sourceId],
        source = source,
        publishedAt = row[Sunreis.publishedAt],
        title = row[Sunreis.title],
        description = row[Sunreis.description],
        summary = row[Sunreis.summary],
        link = row[Sunreis.link],
        images = row[Sunreis.images],
        spots = spots,
        createdAt = row[Sunreis.createdAt],
        updatedAt = row[Sunreis.updatedAt]
    )

    private fun fetchSourcesByIds(sourceIds: List<String>): Map<String, Source> {
        if (sourceIds.isEmpty()) return emptyMap()
        return Sources.select { Sources.id inList sourceIds }
            .associate { it[Sources.id] to it.toSource() }
    }

    private fun fetchSpotsBySunreiIds(
        sunreiIds: List<String>,
        centerLat: Double? = null,
        centerLng: Double? = null
    ): Map<String, List<SunreiSpot>> {
        if (sunreiIds.isEmpty()) return emptyMap()

        val dist =
            if (centerLat != null && centerLng != null)
                StDistanceMeters(Places.geom, centerLng, centerLat).alias("spot_dist")
            else null

        val rows = if (dist != null) {
            val cols: List<Expression<*>> = SunreiSpots.columns + Places.columns
            (SunreiSpots innerJoin Places)
                .slice(cols + dist)
                .select { (SunreiSpots.sunreiId inList sunreiIds) and (SunreiSpots.deletedAt.isNull()) }
                .orderBy(dist to SortOrder.ASC, SunreiSpots.sortOrder to SortOrder.ASC, SunreiSpots.id to SortOrder.ASC)
                .toList()
        } else {
            (SunreiSpots innerJoin Places)
                .select { (SunreiSpots.sunreiId inList sunreiIds) and (SunreiSpots.deletedAt.isNull()) }
                .orderBy(SunreiSpots.sortOrder to SortOrder.ASC, SunreiSpots.id to SortOrder.ASC)
                .toList()
        }

        val spotIds = rows.map { it[SunreiSpots.id] }.distinct()
        val tagsBySpot = fetchTagsBySpotIds(spotIds)

        return rows.groupBy(
            keySelector = { it[SunreiSpots.sunreiId] },
            valueTransform = { row ->
                val spotId = row[SunreiSpots.id]
                SunreiSpot(
                    id = spotId,
                    sunreiId = row[SunreiSpots.sunreiId],
                    title = row[SunreiSpots.title],
                    context = row[SunreiSpots.context],
                    sourceLink = row[SunreiSpots.sourceLink],
                    images = row[SunreiSpots.images],
                    place = row.toPlace(),
                    streetView = StreetViewService.publicView(row),
                    tags = tagsBySpot[spotId] ?: emptyList(),
                    distanceMeters = dist?.let { row.getOrNull(it) }
                )
            }
        )
    }

    private fun fetchTagsBySpotIds(spotIds: List<String>): Map<String, List<Tag>> {
        if (spotIds.isEmpty()) return emptyMap()
        return (SunreiSpotTags innerJoin Tags)
            .select { SunreiSpotTags.sunreiSpotId inList spotIds }
            .groupBy(
                keySelector = { it[SunreiSpotTags.sunreiSpotId] },
                valueTransform = { row ->
                    Tag(
                        id = row[Tags.id],
                        labelEn = row[Tags.labelEn],
                        labelKo = row[Tags.labelKo],
                        description = row[Tags.description]
                    )
                }
            )
    }
}

class ConflictException(message: String, val existingId: String) : RuntimeException(message)
