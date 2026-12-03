package com.sunrei.routes.admin.converter

import com.sunrei.generated.dto.admin.ImageDTO
import com.sunrei.generated.dto.admin.MultiSizeImageDTO
import com.sunrei.generated.dto.admin.PlaceDTO
import com.sunrei.generated.dto.admin.SourceDTO
import com.sunrei.generated.dto.admin.SourceRowDTO
import com.sunrei.generated.dto.admin.SunreiDTO
import com.sunrei.generated.dto.admin.SunreiSpotDTO
import com.sunrei.generated.dto.admin.TagDTO
import com.sunrei.model.MultiSizeImage
import com.sunrei.model.Place
import com.sunrei.model.Source
import com.sunrei.model.SourceType as ModelSourceType
import com.sunrei.model.Sunrei
import com.sunrei.model.SunreiSpot
import com.sunrei.model.Tag

fun ModelSourceType.toDtoType(): com.sunrei.generated.dto.admin.SourceType = when (this) {
    ModelSourceType.YOUTUBE -> com.sunrei.generated.dto.admin.SourceType.YOUTUBE
    ModelSourceType.INSTAGRAM -> com.sunrei.generated.dto.admin.SourceType.INSTAGRAM
    ModelSourceType.TV -> com.sunrei.generated.dto.admin.SourceType.TV
    ModelSourceType.ANIME -> com.sunrei.generated.dto.admin.SourceType.ANIME
    ModelSourceType.OTHER -> com.sunrei.generated.dto.admin.SourceType.OTHER
}

fun Source.toDTO(): SourceDTO = SourceDTO(
    id = id,
    type = type.toDtoType(),
    name = name,
    nameEn = nameEn,
    nameKo = nameKo,
    synopsis = synopsis,
    externalUrl = externalUrl,
    posterImage = posterImage?.toDTO(),
    createdAt = createdAt,
    updatedAt = updatedAt
)

fun Source.toRowDTO(sunreiCount: Int, spotCount: Int): SourceRowDTO = SourceRowDTO(
    id = id,
    type = type.toDtoType(),
    name = name,
    nameEn = nameEn,
    nameKo = nameKo,
    synopsis = synopsis,
    externalUrl = externalUrl,
    posterImage = posterImage?.toDTO(),
    createdAt = createdAt,
    updatedAt = updatedAt,
    sunreiCount = sunreiCount,
    spotCount = spotCount
)

fun Tag.toDTO(): TagDTO = TagDTO(
    id = id,
    labelEn = labelEn,
    labelKo = labelKo,
    description = description
)

fun SunreiSpot.toDTO(): SunreiSpotDTO = SunreiSpotDTO(
    id = id,
    sunreiId = sunreiId,
    title = title,
    context = context,
    sourceLink = sourceLink,
    images = images.map { it.toDTO() },
    place = place.toDTO(),
    tags = tags.map { it.toDTO() }
)

fun Sunrei.toDTO(): SunreiDTO {
    val source = source ?: error("Sunrei $id has no source loaded; admin DTO requires a source")
    return SunreiDTO(
        id = id,
        sourceId = sourceId,
        source = source.toDTO(),
        publishedAt = publishedAt,
        title = title,
        description = description,
        summary = summary,
        link = link,
        images = images.map { it.toDTO() },
        spots = spots.map { it.toDTO() },
        createdAt = createdAt,
        updatedAt = updatedAt
    )
}

fun Place.toDTO(): PlaceDTO = PlaceDTO(
    id = id,
    name = name,
    address = address,
    latitude = latitude,
    longitude = longitude,
    category = com.sunrei.generated.dto.admin.PlaceCategory.valueOf(category.name),
    googleMapsId = googleMapsId,
    isClosed = isClosed,
    closedReason = closedReason,
    closedAt = closedAt,
    notes = notes
)
