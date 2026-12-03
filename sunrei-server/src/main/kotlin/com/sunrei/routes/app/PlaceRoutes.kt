package com.sunrei.routes.app

import com.sunrei.generated.dto.app.GetPlaceResult
import com.sunrei.routes.app.converter.toDTO
import com.sunrei.service.PlaceService
import com.sunrei.service.SunreiSpotService
import io.ktor.http.HttpStatusCode
import io.ktor.server.response.respond
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.route

fun Route.placeRoutes(placeService: PlaceService, spotService: SunreiSpotService) {
    route("/places") {
        get("/{id}") {
            val id = call.parameters["id"]
                ?: return@get call.respond(HttpStatusCode.BadRequest, mapOf("error" to "Missing id"))

            val place = placeService.getById(id)
            if (place == null) {
                call.respond(HttpStatusCode.NotFound, mapOf("error" to "Place not found"))
                return@get
            }

            val feed = spotService.feedByPlaces(listOf(place to null)).firstOrNull()
            if (feed == null) {
                call.respond(HttpStatusCode.NotFound, mapOf("error" to "Place not found"))
                return@get
            }
            val mentions = feed.mentions.map { it.toDTO() }
            val spots = spotService.listPublishedSpotsByPlace(id).map { it.toDTO() }

            call.respond(
                GetPlaceResult(
                    place = place.toDTO(),
                    mentions = mentions,
                    spots = spots
                )
            )
        }
    }
}
