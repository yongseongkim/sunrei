package com.sunrei.routes.admin

import com.sunrei.service.YoutubeService
import io.ktor.http.HttpStatusCode
import io.ktor.server.response.respond
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.route

fun Route.resourceRoutes(youtubeService: YoutubeService) {
    route("/resources/youtube/{channelId}") {
        get {
            val channelId = call.parameters["channelId"]
                ?: return@get call.respond(HttpStatusCode.BadRequest, mapOf("error" to "channelId is required"))

            val resource = youtubeService.getChannelResource(channelId)
            if (resource != null) {
                call.respond(resource)
            } else {
                call.respond(HttpStatusCode.NotFound, mapOf("error" to "Channel not found"))
            }
        }
    }
}
