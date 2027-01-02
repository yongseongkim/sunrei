package com.sunrei.routes.app

import com.sunrei.routes.app.converter.toDTO
import com.sunrei.service.TagService
import io.ktor.server.response.respond
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.route

fun Route.tagRoutes(tagService: TagService) {
    route("/tags") {
        get {
            call.respond(tagService.listPublished().map { it.toDTO() })
        }
    }
}
