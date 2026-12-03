package com.sunrei.auth.models

import com.sunrei.model.User
import kotlinx.serialization.Serializable

@Serializable
enum class OAuthProvider {
    GOOGLE
}

@Serializable
data class OAuthUserInfo(
    val providerId: String,
    val provider: OAuthProvider,
    val email: String,
    val name: String?,
    val avatarUrl: String?,
    val additionalInfo: Map<String, String?> = emptyMap()
)

@Serializable
data class OAuthTokenInfo(
    val accessToken: String?,
    val idToken: String?,
    val refreshToken: String?,
    val expiresIn: Long?,
    val provider: OAuthProvider
)

@Serializable
data class GoogleAuthRequest(
    val idToken: String
)

@Serializable
data class GoogleAuthResponse(
    val token: String,
    val user: User
)

@Serializable
data class AuthErrorResponse(
    val error: String,
    val message: String? = null
)
