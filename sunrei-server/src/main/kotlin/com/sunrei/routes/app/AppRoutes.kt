package com.sunrei.routes.app

import com.sunrei.di.AppServices
import io.ktor.server.routing.Route
import io.ktor.server.routing.route

fun Route.appRoutes(services: AppServices) {
    route("/api") {
        mapRoutes(services.placeService, services.sunreiSpotService)
        appSourceRoutes(services.sourceService)
        placeRoutes(services.placeService, services.sunreiSpotService)
        sunreiRoutes(services.sunreiService)
        searchRoutes(services.searchService)
        tagRoutes(services.tagService)
    }
}
