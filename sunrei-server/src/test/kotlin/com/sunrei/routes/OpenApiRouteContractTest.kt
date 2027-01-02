package com.sunrei.routes

import com.sunrei.configureRouting
import com.sunrei.di.buildAppServices
import com.sunrei.plugins.configureAuthentication
import io.ktor.client.request.get
import io.ktor.http.HttpMethod
import io.ktor.http.HttpStatusCode
import io.ktor.serialization.kotlinx.json.json
import io.ktor.server.application.install
import io.ktor.server.application.plugin
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.plugins.contentnegotiation.ContentNegotiation
import io.ktor.server.routing.HttpMethodRouteSelector
import io.ktor.server.routing.PathSegmentConstantRouteSelector
import io.ktor.server.routing.PathSegmentParameterRouteSelector
import io.ktor.server.routing.RoutingNode
import io.ktor.server.routing.RoutingRoot
import io.ktor.server.testing.testApplication
import org.junit.Test
import java.io.File
import kotlin.test.assertEquals

/**
 * OpenAPI 명세(app-api-spec.yaml, admin-api-spec.yaml)와 실제 Ktor 라우팅 트리의
 * 메서드·경로 집합이 정확히 일치하는지 검증한다.
 */
class OpenApiRouteContractTest {
    private val pathParamPattern = Regex("\\{[^}]+\\}")
    private val pathLinePattern = Regex("^  (/[^:]+):\\s*$")
    private val methodLinePattern = Regex("^    (get|post|put|patch|delete):\\s*$")

    private fun normalizePath(path: String): String =
        path.trimEnd('/').replace(pathParamPattern, "{}")

    private fun parseOpenApiRoutes(specFile: File): Set<Pair<HttpMethod, String>> {
        val routes = mutableSetOf<Pair<HttpMethod, String>>()
        var inPaths = false
        var currentPath: String? = null
        for (line in specFile.readLines()) {
            when {
                line == "paths:" -> inPaths = true
                inPaths && line.isNotEmpty() && !line.startsWith(" ") && !line.startsWith("#") -> break
                !inPaths -> continue
                else -> {
                    val pathMatch = pathLinePattern.matchEntire(line)
                    if (pathMatch != null) {
                        currentPath = normalizePath(pathMatch.groupValues[1])
                    } else if (currentPath != null) {
                        val methodMatch = methodLinePattern.matchEntire(line)
                        if (methodMatch != null) {
                            routes += HttpMethod.parse(methodMatch.groupValues[1].uppercase()) to currentPath
                        }
                    }
                }
            }
        }
        return routes
    }

    private fun collectKtorRoutes(node: RoutingNode, segments: List<String> = emptyList()): Set<Pair<HttpMethod, String>> {
        val selector = node.selector
        val nextSegments = when (selector) {
            is PathSegmentConstantRouteSelector -> segments + selector.value
            is PathSegmentParameterRouteSelector -> segments + "{}"
            else -> segments
        }
        val collected = mutableSetOf<Pair<HttpMethod, String>>()
        if (selector is HttpMethodRouteSelector) {
            collected += selector.method to ("/" + nextSegments.joinToString("/"))
        }
        for (child in node.children) {
            collected += collectKtorRoutes(child, nextSegments)
        }
        return collected
    }

    @Test
    fun `registered Ktor routes match OpenAPI app and admin specs`() = testApplication {
        val config = MapApplicationConfig(
            "aws.region" to "ap-northeast-2",
            "aws.s3.bucket" to "test-bucket",
            "aws.accessKeyId" to "test-key",
            "aws.secretAccessKey" to "test-secret",
            "jwt.pageToken.secret" to "test-page-secret",
            "auth.jwt.secret" to "test-jwt-secret",
            "auth.jwt.issuer" to "sunrei",
            "auth.jwt.expiration" to "7",
            "auth.oauth.google.clientId" to "test-google-client-id"
        )
        val services = buildAppServices(config)
        var actualRoutes: Set<Pair<HttpMethod, String>> = emptySet()

        application {
            install(ContentNegotiation) { json() }
            configureAuthentication(config)
            configureRouting(services)
            actualRoutes = collectKtorRoutes(plugin(RoutingRoot))
        }
        startApplication()
        assertEquals(HttpStatusCode.OK, client.get("/health").status)
        services.close()

        val specRoutes = parseOpenApiRoutes(File("../sunrei-api/app-api-spec.yaml")) +
            parseOpenApiRoutes(File("../sunrei-api/admin-api-spec.yaml"))

        // GET /admin(내부 리다이렉트)과 GET /health(k8s probe)는 공개 API 계약이 아니다.
        val normalizedActual = actualRoutes - setOf(
            HttpMethod.Get to "/admin",
            HttpMethod.Get to "/health"
        )

        val phantomSpecRoutes = (specRoutes - normalizedActual).sortedBy { "${it.second} ${it.first.value}" }
        val undocumentedRoutes = (normalizedActual - specRoutes).sortedBy { "${it.second} ${it.first.value}" }

        assertEquals(emptyList(), phantomSpecRoutes, "OpenAPI declares routes that do not exist in Ktor")
        assertEquals(emptyList(), undocumentedRoutes, "Ktor exposes routes missing from OpenAPI specs")
    }
}
