package com.sunrei

import com.sunrei.auth.routes.authRoutes
import com.sunrei.di.AppServices
import com.sunrei.routes.admin.adminRoutes
import com.sunrei.routes.app.appRoutes
import io.ktor.server.application.Application
import io.ktor.server.auth.authenticate
import io.ktor.server.routing.routing

fun Application.configureRouting(services: AppServices) {
    routing {
        authRoutes(services.authService)

        appRoutes(services)

        authenticate("admin-auth") {
            adminRoutes(services)
        }
    }
}
