package com.sunrei.auth.service

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import com.sunrei.auth.models.OAuthUserInfo
import com.sunrei.auth.provider.GoogleOAuthProvider
import com.sunrei.model.User
import com.sunrei.model.UserRole
import com.sunrei.service.UserService
import org.jetbrains.exposed.sql.transactions.transaction
import java.util.Date
import java.util.concurrent.TimeUnit

data class AuthConfig(
    val jwtSecret: String,
    val jwtIssuer: String,
    val jwtExpirationDays: Long
)

class AuthService(
    private val authConfig: AuthConfig,
    private val userService: UserService,
    private val googleOAuthProvider: GoogleOAuthProvider
) {
    suspend fun authenticateWithGoogle(accessToken: String): Pair<User, Boolean> {
        require(accessToken.isNotBlank()) { "Google access token is required" }
        val userInfo = googleOAuthProvider.verifyAccessToken(accessToken)
        return findOrCreateOAuthUser(userInfo)
    }

    fun findOrCreateOAuthUser(userInfo: OAuthUserInfo): Pair<User, Boolean> =
        transaction {
            val providerName = userInfo.provider.name.lowercase()
            val existingUser = userService.findByOAuthProvider(
                provider = providerName,
                providerUserId = userInfo.providerId
            )

            if (existingUser != null) {
                val updated = userService.update(
                    id = existingUser.id,
                    email = userInfo.email,
                    name = userInfo.name
                ) ?: existingUser
                return@transaction Pair(updated, false)
            }

            val existingUserByEmail = userService.findByEmail(userInfo.email)
            if (existingUserByEmail != null) {
                userService.linkOAuthProvider(
                    userId = existingUserByEmail.id,
                    provider = providerName,
                    providerUserId = userInfo.providerId,
                    providerData = userInfo.additionalInfo
                )
                return@transaction Pair(existingUserByEmail, false)
            }

            val newUser = userService.create(
                email = userInfo.email,
                name = userInfo.name,
                role = UserRole.USER
            )
            userService.linkOAuthProvider(
                userId = newUser.id,
                provider = providerName,
                providerUserId = userInfo.providerId,
                providerData = userInfo.additionalInfo
            )
            Pair(newUser, true)
        }

    fun generateJWT(user: User): String {
        val algorithm = Algorithm.HMAC256(authConfig.jwtSecret)
        val expirationDate = Date(System.currentTimeMillis() + TimeUnit.DAYS.toMillis(authConfig.jwtExpirationDays))

        return JWT.create()
            .withIssuer(authConfig.jwtIssuer)
            .withSubject(user.id)
            .withClaim("userId", user.id)
            .withClaim("email", user.email)
            .withClaim("role", user.role.name.lowercase())
            .withExpiresAt(expirationDate)
            .sign(algorithm)
    }

    fun getUserById(userId: String): User? = userService.findById(userId)
}
