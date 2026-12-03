package com.sunrei.routes.admin

import com.sunrei.service.ConflictException
import com.sunrei.service.NotFoundException
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.plugins.BadRequestException
import io.ktor.server.plugins.ContentTransformationException
import io.ktor.server.response.respond
import kotlinx.serialization.SerializationException

/** 수집·어드민 라우트의 도메인 오류를 404/409/400으로 매핑하고, 예기치 않은 오류는 StatusPages(500)로 넘긴다. */
internal suspend fun ApplicationCall.handleErrors(block: suspend () -> Unit) {
    try {
        block()
    } catch (e: NotFoundException) {
        respond(HttpStatusCode.NotFound, mapOf("error" to (e.message ?: "Not found")))
    } catch (e: ConflictException) {
        respond(HttpStatusCode.Conflict, mapOf("error" to (e.message ?: "Conflict"), "existingId" to e.existingId))
    } catch (e: IllegalArgumentException) {
        respond(HttpStatusCode.BadRequest, mapOf("error" to (e.message ?: "Invalid request")))
    } catch (e: BadRequestException) {
        respond(HttpStatusCode.BadRequest, mapOf("error" to (e.message ?: "Bad request")))
    } catch (e: ContentTransformationException) {
        respond(HttpStatusCode.BadRequest, mapOf("error" to (e.message ?: "Invalid request body")))
    } catch (e: SerializationException) {
        respond(HttpStatusCode.BadRequest, mapOf("error" to (e.message ?: "Invalid JSON")))
    }
}
