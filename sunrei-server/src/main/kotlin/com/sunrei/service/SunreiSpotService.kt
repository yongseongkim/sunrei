package com.sunrei.service

import com.sunrei.database.Places
import com.sunrei.database.Sources
import com.sunrei.database.SunreiSpots
import com.sunrei.database.SunreiSpotTags
import com.sunrei.database.Sunreis
import com.sunrei.database.Tags
import com.sunrei.model.MultiSizeImage
import com.sunrei.model.Place
import com.sunrei.model.Source
import com.sunrei.model.SourceType
import com.sunrei.model.StreetViewSettings
import com.sunrei.model.SunreiSpot
import com.sunrei.model.Tag
import com.sunrei.utils.YoutubeUrl
import kotlinx.datetime.Instant
import org.jetbrains.exposed.sql.SortOrder
import org.jetbrains.exposed.sql.and
import org.jetbrains.exposed.sql.innerJoin
import org.jetbrains.exposed.sql.select
import org.jetbrains.exposed.sql.transactions.transaction

internal data class PlaceSpotRecord(
    val spotId: String,
    val placeId: String,
    val sortOrder: Int,
    val sunreiId: String,
    val sunreiTitle: String,
    val sunreiLink: String?,
    val sunreiPublishedAt: Instant,
    val source: Source,
    val spotTitle: String,
    val context: String?,
    val sourceLink: String?,
    val sunreiImages: List<MultiSizeImage>,
    val spotImages: List<MultiSizeImage>,
    val streetView: StreetViewSettings?,
    val tags: List<Tag>
)

/**
 * 한 Place 안에서 같은 Source가 동일한 YouTube 영상 ID로 중복 언급한 spot을 하나로 합친다.
 * - 여러 플레이리스트(Sunrei)에 같은 영상이 겹치면 이 장소를 더 많은 고유 영상/spot으로 다룬 Sunrei가 흡수한다.
 * - YouTube 영상 ID가 없는 spot(Instagram, TV/Anime, 플레이리스트 링크, 링크 없음 등)은 합치지 않는다.
 * - 흡수되는 복사본에만 있는 태그·설명·이미지·로드뷰는 대표 spot에 보존한다.
 */
internal fun deduplicatePlaceSpots(placeRows: List<PlaceSpotRecord>): List<PlaceSpotRecord> {
    if (placeRows.size <= 1) return placeRows

    val videoIdBySpotId = placeRows.associate { it.spotId to YoutubeUrl.extractVideoId(it.sourceLink) }

    val distinctMediaCountBySunrei: Map<String, Int> = placeRows
        .groupBy { it.sunreiId }
        .mapValues { (_, group) ->
            group.map { videoIdBySpotId[it.spotId] ?: it.spotId }.distinct().size
        }

    val winnerComparator = compareByDescending<PlaceSpotRecord> { distinctMediaCountBySunrei[it.sunreiId] ?: 0 }
        .thenByDescending { it.streetView != null }
        .thenByDescending { !it.context.isNullOrBlank() }
        .thenByDescending { it.sunreiPublishedAt }
        .thenBy { it.sunreiId }
        .thenBy { it.sortOrder }
        .thenBy { it.spotId }

    val keyedGroups = linkedMapOf<Pair<String, String>, MutableList<PlaceSpotRecord>>()
    for (row in placeRows) {
        val videoId = videoIdBySpotId[row.spotId] ?: continue
        keyedGroups.getOrPut(row.source.id to videoId) { mutableListOf() }.add(row)
    }

    val mergedByKey = HashMap<Pair<String, String>, PlaceSpotRecord>(keyedGroups.size)
    for ((key, group) in keyedGroups) {
        if (group.size == 1) {
            mergedByKey[key] = group[0]
        } else {
            val winner = group.minWith(winnerComparator)
            mergedByKey[key] = winner.copy(
                context = winner.context?.takeIf { it.isNotBlank() }
                    ?: group.firstNotNullOfOrNull { it.context?.takeIf(String::isNotBlank) },
                spotImages = winner.spotImages.ifEmpty {
                    group.firstNotNullOfOrNull { it.spotImages.ifEmpty { null } }.orEmpty()
                },
                streetView = winner.streetView ?: group.firstNotNullOfOrNull { it.streetView },
                tags = (winner.tags + group.flatMap { it.tags }).distinctBy { it.id }
            )
        }
    }

    return placeRows.mapNotNull { row ->
        val videoId = videoIdBySpotId[row.spotId]
        if (videoId == null) {
            row
        } else {
            val winner = mergedByKey.getValue(row.source.id to videoId)
            if (winner.spotId == row.spotId) winner else null
        }
    }
}

class SunreiSpotService {

    /**
     * 한 Sunrei가 같은 Place에 spot을 여러 개 가지면 context가 있는 첫 spot을 대표로 삼아 mention 하나로 합친다.
     * 같은 Source의 여러 Sunrei에 동일한 YouTube 영상이 겹치면 대표 Sunrei 한 곳에만 집계한다.
     * Place의 tags는 대표 spot만이 아니라 그 Place에 있는 공개 spot의 태그를 모두 합친 것이다.
     * 결과는 입력 순서를 따르고, 공개된 spot이 없는 Place는 빠진다.
     */
    fun feedByPlaces(placesWithDistance: List<Pair<Place, Double?>>): List<PlaceFeedItem> {
        if (placesWithDistance.isEmpty()) return emptyList()

        val placeById = placesWithDistance.associate { it.first.id to it.first }
        val distanceById = placesWithDistance.associate { it.first.id to it.second }

        return transaction {
            val byPlace = loadDeduplicatedRecordsByPlace(placeById)
            val orderedPlaceIds = placesWithDistance.map { it.first.id }.filter { it in byPlace }

            orderedPlaceIds.mapNotNull { placeId ->
                val placeRows = byPlace[placeId] ?: return@mapNotNull null
                val place = placeById[placeId] ?: return@mapNotNull null

                // 한 Place의 mention은 좌표가 모두 같아 거리로 정렬할 수 없으므로 Source 이름, 최근 공개순으로 정렬한다.
                val bySunrei: Map<String, List<PlaceSpotRecord>> = placeRows.groupBy { it.sunreiId }
                val mentions = bySunrei.values
                    .map { spotGroup ->
                        spotGroup.firstOrNull { !it.context.isNullOrBlank() } ?: spotGroup.first()
                    }
                    .sortedWith(
                        compareBy<PlaceSpotRecord> { it.source.name }
                            .thenByDescending { it.sunreiPublishedAt }
                            .thenBy { it.sunreiId }
                    )
                    .map { rep ->
                        PlaceMention(
                            source = rep.source,
                            sunreiId = rep.sunreiId,
                            sunreiTitle = rep.sunreiTitle,
                            spotId = rep.spotId,
                            context = rep.context,
                            sunreiLink = rep.sunreiLink,
                            sourceLink = rep.sourceLink,
                            // Instagram처럼 Sunrei 하나에 게시물이 여럿이면 spot 이미지가 그 게시물을 보여 준다.
                            images = rep.spotImages.ifEmpty { rep.sunreiImages },
                            tags = rep.tags
                        )
                    }

                val tags = placeRows.flatMap { it.tags }.distinctBy { it.id }
                PlaceFeedItem(
                    place = place,
                    distanceMeters = distanceById[placeId],
                    mentions = mentions,
                    tags = tags,
                    sourceCount = placeRows.map { it.source.id }.distinct().size,
                    sunreiCount = mentions.size,
                    spotCount = placeRows.size
                )
            }
        }
    }

    fun listPublishedSpotsByPlace(placeId: String): List<SunreiSpot> = transaction {
        val place = Places.select { Places.id eq placeId }.firstOrNull()?.toPlace() ?: return@transaction emptyList()
        val records = loadDeduplicatedRecordsByPlace(mapOf(placeId to place))[placeId].orEmpty()

        records.map { record ->
            SunreiSpot(
                id = record.spotId,
                sunreiId = record.sunreiId,
                title = record.spotTitle,
                context = record.context,
                sourceLink = record.sourceLink,
                images = record.spotImages,
                place = place,
                streetView = record.streetView,
                tags = record.tags
            )
        }
    }

    private fun loadDeduplicatedRecordsByPlace(placeById: Map<String, Place>): Map<String, List<PlaceSpotRecord>> {
        if (placeById.isEmpty()) return emptyMap()

        val spotRows = (SunreiSpots innerJoin Sunreis innerJoin Sources)
            .select {
                (SunreiSpots.placeId inList placeById.keys) and
                    (SunreiSpots.deletedAt.isNull()) and
                    (Sunreis.deletedAt.isNull()) and
                    (Sunreis.publishedAt.isNotNull()) and
                    (Sources.deletedAt.isNull())
            }
            .orderBy(SunreiSpots.sortOrder to SortOrder.ASC, SunreiSpots.id to SortOrder.ASC)
            .toList()

        if (spotRows.isEmpty()) return emptyMap()

        val spotIds = spotRows.map { it[SunreiSpots.id] }.distinct()
        val tagsBySpot: Map<String, List<Tag>> = (SunreiSpotTags innerJoin Tags)
            .select { SunreiSpotTags.sunreiSpotId inList spotIds }
            .groupBy(
                keySelector = { it[SunreiSpotTags.sunreiSpotId] },
                valueTransform = {
                    Tag(
                        id = it[Tags.id],
                        labelEn = it[Tags.labelEn],
                        labelKo = it[Tags.labelKo],
                        description = it[Tags.description]
                    )
                }
            )

        val records = spotRows.mapNotNull { row ->
            val placeId = row[SunreiSpots.placeId]
            val place = placeById[placeId] ?: return@mapNotNull null
            val spotId = row[SunreiSpots.id]
            PlaceSpotRecord(
                spotId = spotId,
                placeId = placeId,
                sortOrder = row[SunreiSpots.sortOrder],
                sunreiId = row[Sunreis.id],
                sunreiTitle = row[Sunreis.title],
                sunreiLink = row[Sunreis.link],
                sunreiPublishedAt = row[Sunreis.publishedAt] ?: Instant.fromEpochSeconds(0),
                source = Source(
                    id = row[Sources.id],
                    type = SourceType.valueOf(row[Sources.type]),
                    name = row[Sources.name],
                    nameEn = row[Sources.nameEn],
                    nameKo = row[Sources.nameKo],
                    synopsis = row[Sources.synopsis],
                    externalUrl = row[Sources.externalUrl],
                    posterImage = row[Sources.posterImage],
                    deletedAt = row[Sources.deletedAt],
                    createdAt = row[Sources.createdAt],
                    updatedAt = row[Sources.updatedAt]
                ),
                spotTitle = row[SunreiSpots.title],
                context = row[SunreiSpots.context],
                sourceLink = row[SunreiSpots.sourceLink],
                sunreiImages = row[Sunreis.images],
                spotImages = row[SunreiSpots.images],
                streetView = StreetViewService.publicView(row, place),
                tags = tagsBySpot[spotId] ?: emptyList()
            )
        }

        return records
            .groupBy { it.placeId }
            .mapValues { (_, placeRows) -> deduplicatePlaceSpots(placeRows) }
    }
}
