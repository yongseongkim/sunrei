package com.sunrei.service

import com.sunrei.database.Sources
import com.sunrei.database.SunreiSpots
import com.sunrei.database.SunreiSpotTags
import com.sunrei.database.Sunreis
import com.sunrei.database.Tags
import com.sunrei.database.insertAndGetId
import com.sunrei.generated.dto.admin.ListTagsResult
import com.sunrei.model.Tag
import com.sunrei.routes.admin.converter.toDTO
import com.sunrei.utils.PaginationToken
import org.jetbrains.exposed.exceptions.ExposedSQLException
import org.jetbrains.exposed.sql.ResultRow
import org.jetbrains.exposed.sql.SortOrder
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.and
import org.jetbrains.exposed.sql.count
import org.jetbrains.exposed.sql.deleteWhere
import org.jetbrains.exposed.sql.innerJoin
import org.jetbrains.exposed.sql.insertIgnore
import org.jetbrains.exposed.sql.lowerCase
import org.jetbrains.exposed.sql.or
import org.jetbrains.exposed.sql.select
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
import org.jetbrains.exposed.sql.update

class TagService(
    pageTokenSecret: String
) {
    private val pageToken = PaginationToken(pageTokenSecret)

    fun list(nextToken: String? = null, size: Int = 20): ListTagsResult {
        val tokenData = pageToken.decodeToken(nextToken)
        val offset = tokenData?.offset ?: 0
        val effectiveSize = tokenData?.size ?: size

        return transaction {
            val query = Tags.selectAll()
            val totalElements = query.count().toInt()

            val rows = query
                .orderBy(Tags.labelKo to SortOrder.ASC)
                .limit(effectiveSize, offset.toLong())
                .toList()
            val tags = rows.map { it.toTag() }

            val spotCountByTagId = countSpotsByTag(tags.map { it.id })

            val newNextToken = pageToken.createNextPageToken(offset, effectiveSize, totalElements)

            ListTagsResult(
                data = tags.map { it.toDTO() },
                totalSize = tags.size,
                totalElements = totalElements,
                nextToken = newNextToken,
                spotCountByTagId = spotCountByTagId
            )
        }
    }

    /** 공개된 Sunrei의 살아 있는 spot에 하나 이상 붙은 태그만 공개 앱에 돌려준다. */
    fun listPublished(): List<Tag> = transaction {
        val publishedTagIds = (SunreiSpotTags innerJoin SunreiSpots innerJoin Sunreis innerJoin Sources)
            .slice(SunreiSpotTags.tagId)
            .select {
                (SunreiSpots.deletedAt.isNull()) and
                    (Sunreis.deletedAt.isNull()) and
                    (Sunreis.publishedAt.isNotNull()) and
                    (Sources.deletedAt.isNull())
            }
            .map { it[SunreiSpotTags.tagId] }
            .distinct()
        if (publishedTagIds.isEmpty()) return@transaction emptyList()
        Tags.select { Tags.id inList publishedTagIds }
            .orderBy(Tags.labelKo to SortOrder.ASC)
            .map { it.toTag() }
    }

    fun getById(id: String): Tag? = transaction {
        Tags.select { Tags.id eq id }.firstOrNull()?.toTag()
    }

    fun search(q: String): List<Tag> = transaction {
        if (q.isBlank()) return@transaction emptyList()
        val term = likeContainsPattern(q)
        Tags.select {
            (Tags.labelEn.lowerCase() like term) or (Tags.labelKo.lowerCase() like term)
        }.orderBy(Tags.labelKo to SortOrder.ASC).map { it.toTag() }
    }

    /**
     * 태그는 대소문자를 무시한 한국어 label로 구분한다.
     * 없는 이름이면 영어 label도 같은 값으로 만들고, 영어 label은 나중에 어드민에서 고친다.
     */
    fun findOrCreateByKoLabel(koLabel: String): Tag {
        val normalized = koLabel.trim()
        require(normalized.isNotEmpty()) { "Tag label must not be empty" }

        val resolved = transaction {
            Tags.select { Tags.labelKo.lowerCase() eq normalized.lowercase() }
                .firstOrNull()?.toTag() ?: run {
                val id = Tags.generateId()
                val inserted = Tags.insertIgnore { stmt ->
                    stmt[Tags.id] = id
                    stmt[Tags.labelEn] = normalized
                    stmt[Tags.labelKo] = normalized
                }
                if (inserted.insertedCount > 0) {
                    Tag(id = id, labelEn = normalized, labelKo = normalized, description = null)
                } else {
                    Tags.select { Tags.labelKo.lowerCase() eq normalized.lowercase() }.firstOrNull()?.toTag()
                }
            }
        }
        return resolved ?: transaction {
            Tags.select { Tags.labelKo.lowerCase() eq normalized.lowercase() }.first().toTag()
        }
    }

    fun create(labelEn: String, labelKo: String, description: String?): Tag = transaction {
        require(labelKo.isNotBlank()) { "Korean label must not be empty" }
        val koExists = Tags.select { Tags.labelKo.lowerCase() eq labelKo.lowercase() }.count() > 0
        if (koExists) {
            throw IllegalArgumentException("Tag with Korean label '$labelKo' already exists")
        }

        try {
            val id = Tags.insertAndGetId { stmt ->
                stmt[Tags.labelEn] = labelEn
                stmt[Tags.labelKo] = labelKo
                stmt[Tags.description] = description
            }
            Tag(id = id, labelEn = labelEn, labelKo = labelKo, description = description)
        } catch (e: ExposedSQLException) {
            if (e.sqlState == "23505") {
                throw IllegalArgumentException("Tag with Korean label '$labelKo' already exists")
            }
            throw e
        }
    }

    fun update(
        id: String,
        labelEn: String?,
        labelKo: String?,
        description: String?
    ): Tag? = transaction {
        val existing = Tags.select { Tags.id eq id }.singleOrNull() ?: return@transaction null

        if (labelKo != null && labelKo != existing[Tags.labelKo]) {
            val koExists = Tags.select {
                (Tags.labelKo.lowerCase() eq labelKo.lowercase()) and (Tags.id neq id)
            }.count() > 0
            if (koExists) {
                throw IllegalArgumentException("Tag with Korean label '$labelKo' already exists")
            }
        }

        Tags.update({ Tags.id eq id }) { stmt ->
            labelEn?.let { stmt[Tags.labelEn] = it }
            labelKo?.let { stmt[Tags.labelKo] = it }
            description?.let { stmt[Tags.description] = it }
        }

        Tags.select { Tags.id eq id }.singleOrNull()?.toTag()
    }

    data class SpotSummary(
        val id: String,
        val title: String,
        val sunreiId: String,
        val sunreiTitle: String
    )

    data class TagWithSpotsData(
        val tag: Tag,
        val spots: List<SpotSummary>
    )

    fun getWithSpots(tagId: String): TagWithSpotsData? = transaction {
        val tag = Tags.select { Tags.id eq tagId }.firstOrNull()?.toTag() ?: return@transaction null

        val spots = (SunreiSpotTags innerJoin SunreiSpots innerJoin Sunreis)
            .select {
                (SunreiSpotTags.tagId eq tagId) and
                    (SunreiSpots.deletedAt.isNull()) and
                    (Sunreis.deletedAt.isNull())
            }
            .orderBy(Sunreis.createdAt to SortOrder.DESC)
            .map { row ->
                SpotSummary(
                    id = row[SunreiSpots.id],
                    title = row[SunreiSpots.title],
                    sunreiId = row[Sunreis.id],
                    sunreiTitle = row[Sunreis.title]
                )
            }

        TagWithSpotsData(tag = tag, spots = spots)
    }

    fun detach(tagId: String, spotId: String): Boolean = transaction {
        SunreiSpotTags.deleteWhere {
            (SunreiSpotTags.tagId eq tagId) and (SunreiSpotTags.sunreiSpotId eq spotId)
        } > 0
    }

    /** 태그 행을 지우면 spot 연결은 DB의 ON DELETE CASCADE로 함께 지워진다. */
    fun delete(id: String): Boolean = transaction {
        Tags.deleteWhere { Tags.id eq id } > 0
    }

    private fun countSpotsByTag(tagIds: List<String>): Map<String, Int> {
        if (tagIds.isEmpty()) return emptyMap()
        return (SunreiSpotTags innerJoin SunreiSpots innerJoin Sunreis)
            .slice(SunreiSpotTags.tagId, SunreiSpotTags.sunreiSpotId.count())
            .select {
                (SunreiSpotTags.tagId inList tagIds) and
                    (SunreiSpots.deletedAt.isNull()) and
                    (Sunreis.deletedAt.isNull())
            }
            .groupBy(SunreiSpotTags.tagId)
            .associate { it[SunreiSpotTags.tagId] to it[SunreiSpotTags.sunreiSpotId.count()].toInt() }
    }

    private fun ResultRow.toTag(): Tag = Tag(
        id = this[Tags.id],
        labelEn = this[Tags.labelEn],
        labelKo = this[Tags.labelKo],
        description = this[Tags.description]
    )
}
