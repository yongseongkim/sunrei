package com.sunrei.auth.provider

import com.google.api.client.googleapis.auth.oauth2.GoogleIdTokenVerifier
import com.google.api.client.http.javanet.NetHttpTransport
import com.google.api.client.json.gson.GsonFactory
import com.sunrei.auth.models.OAuthProvider
import com.sunrei.auth.models.OAuthUserInfo
import io.ktor.client.HttpClient
import io.ktor.client.request.get
import io.ktor.client.request.headers
import io.ktor.client.statement.bodyAsText
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive

class GoogleOAuthProvider(
    clientId: String,
    private val httpClient: HttpClient
) {
    private val json = Json { ignoreUnknownKeys = true }
    private val idTokenVerifier: GoogleIdTokenVerifier = GoogleIdTokenVerifier.Builder(
        NetHttpTransport(),
        GsonFactory.getDefaultInstance()
    )
        .setAudience(listOf(clientId))
        .build()

    fun verifyIdToken(idToken: String): OAuthUserInfo {
        try {
            val idTokenObj = idTokenVerifier.verify(idToken)
                ?: throw IllegalArgumentException("Google ID token verification returned null")
            val payload = idTokenObj.payload

            return OAuthUserInfo(
                providerId = payload.subject,
                provider = OAuthProvider.GOOGLE,
                email = payload.email ?: throw IllegalArgumentException("Email not found in token"),
                name = payload["name"] as? String,
                avatarUrl = payload["picture"] as? String,
                additionalInfo = mapOf(
                    "locale" to (payload["locale"] as? String),
                    "family_name" to (payload["family_name"] as? String),
                    "given_name" to (payload["given_name"] as? String),
                    "picture" to (payload["picture"] as? String)
                ).filterValues { !it.isNullOrEmpty() }
            )
        } catch (e: Exception) {
            throw IllegalArgumentException("Invalid Google ID token: ${e.message}", e)
        }
    }

    suspend fun verifyAccessToken(accessToken: String): OAuthUserInfo {
        try {
            val response = httpClient.get("https://www.googleapis.com/oauth2/v3/userinfo") {
                headers {
                    append("Authorization", "Bearer $accessToken")
                }
            }

            val responseBody = response.bodyAsText()
            val userData = json.decodeFromString<JsonObject>(responseBody)

            return OAuthUserInfo(
                providerId = userData["sub"]?.jsonPrimitive?.content
                    ?: throw IllegalArgumentException("sub not found in user info"),
                provider = OAuthProvider.GOOGLE,
                email = userData["email"]?.jsonPrimitive?.content
                    ?: throw IllegalArgumentException("email not found in user info"),
                name = userData["name"]?.jsonPrimitive?.content,
                avatarUrl = userData["picture"]?.jsonPrimitive?.content,
                additionalInfo = mapOf(
                    "locale" to userData["locale"]?.jsonPrimitive?.content,
                    "family_name" to userData["family_name"]?.jsonPrimitive?.content,
                    "given_name" to userData["given_name"]?.jsonPrimitive?.content,
                    "picture" to userData["picture"]?.jsonPrimitive?.content
                ).filterValues { !it.isNullOrEmpty() }
            )
        } catch (e: Exception) {
            throw IllegalArgumentException("Invalid Google access token: ${e.message}", e)
        }
    }
}
