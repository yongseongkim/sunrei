package com.sunrei.routes.admin

import com.sunrei.di.AppServices
import io.ktor.server.response.respondRedirect
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.route

fun Route.adminRoutes(services: AppServices) {
    route("/admin") {
        get {
            call.respondRedirect("/admin/sunreis", permanent = false)
        }

        adminSourceRoutes(services.sourceService)
        adminSunreiRoutes(services.sunreiService, services.streetViewService)
        adminPlaceRoutes(services.placeService)
        adminTagRoutes(services.tagService)
        adminYoutubeRoutes(services.youtubeService)
        adminInstagramRoutes(services.instagramService)
        imageRoutes(services.s3Service)
        resourceRoutes(services.youtubeService)
    }
}
