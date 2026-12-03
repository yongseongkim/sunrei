package com.sunrei.auth.service

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import com.sunrei.auth.models.OAuthProvider
import com.sunrei.auth.models.OAuthTokenInfo
import com.sunrei.auth.models.OAuthUserInfo
import com.sunrei.auth.provider.OAuthProviderFactory
import com.sunrei.model.UserRole
import io.ktor.server.config.ApplicationConfig
import org.jetbrains.exposed.sql.transactions.transaction
import java.util.*
import java.util.concurrent.TimeUnit

interface IAuthService {
    suspend fun verifyOAuthToken(tokenInfo: OAuthTokenInfo): OAuthUserInfo

    suspend fun authenticateWithOAuth(
        provider: OAuthProvider,
        idToken: String? = null,
        accessToken: String? = null
    ): Pair<com.sunrei.model.User, Boolean>

    suspend fun findOrCreateOAuthUser(userInfo: OAuthUserInfo): Pair<com.sunrei.model.User, Boolean>

    fun generateJWT(user: com.sunrei.model.User): String

    suspend fun getUserById(userId: String): com.sunrei.model.User?
}

class AuthService(
    private val config: ApplicationConfig,
    private val authRepository: IAuthRepository,
    private val oAuthProviderFactory: OAuthProviderFactory
) : IAuthService {
    private val jwtSecret = config.property("auth.jwt.secret").getString()
    private val jwtIssuer = config.property("auth.jwt.issuer").getString()
    private val jwtExpiration = config.property("auth.jwt.expiration").getString().toLong()

    override suspend fun verifyOAuthToken(tokenInfo: OAuthTokenInfo): OAuthUserInfo {
        val provider = oAuthProviderFactory.getProvider(tokenInfo.provider)
            ?: throw IllegalArgumentException("Unsupported OAuth provider: ${tokenInfo.provider}")

        return provider.verifyToken(tokenInfo)
    }

    override suspend fun authenticateWithOAuth(
        provider: OAuthProvider,
        idToken: String?,
        accessToken: String?
    ): Pair<com.sunrei.model.User, Boolean> {
        if (accessToken != null && provider == OAuthProvider.GOOGLE) {
            val tokenInfo = OAuthTokenInfo(
                accessToken = accessToken,
                idToken = null,
                refreshToken = null,
                expiresIn = null,
                provider = provider
            )
            val userInfo = verifyOAuthToken(tokenInfo)
            return findOrCreateOAuthUser(userInfo)
        }

        if (idToken != null && provider == OAuthProvider.GOOGLE) {
            val tokenInfo = OAuthTokenInfo(
                accessToken = null,
                idToken = idToken,
                refreshToken = null,
                expiresIn = null,
                provider = provider
            )
            val userInfo = verifyOAuthToken(tokenInfo)
            return findOrCreateOAuthUser(userInfo)
        }

        throw IllegalArgumentException("Invalid OAuth authentication parameters")
    }

    override suspend fun findOrCreateOAuthUser(userInfo: OAuthUserInfo): Pair<com.sunrei.model.User, Boolean> =
        transaction {
            val providerName = userInfo.provider.name.lowercase()
            val existingUser = authRepository.findByOAuthProvider(
                provider = providerName,
                providerUserId = userInfo.providerId
            )

            if (existingUser != null) {
                val updated = authRepository.updateUser(
                    userId = existingUser.id,
                    email = userInfo.email,
                    name = userInfo.name
                )
                return@transaction Pair(updated, false)
            }

            val existingUserByEmail = authRepository.findByEmail(userInfo.email)
            if (existingUserByEmail != null) {
                authRepository.linkOAuthProvider(
                    userId = existingUserByEmail.id,
                    provider = providerName,
                    providerUserId = userInfo.providerId,
                    providerData = userInfo.additionalInfo
                )
                return@transaction Pair(existingUserByEmail, false)
            }

            authRepository.createUserWithOAuth(
                provider = providerName,
                providerUserId = userInfo.providerId,
                email = userInfo.email,
                name = userInfo.name,
                role = UserRole.USER,
                providerData = userInfo.additionalInfo
            )
        }

    override fun generateJWT(user: com.sunrei.model.User): String {
        val algorithm = Algorithm.HMAC256(jwtSecret)
        val expirationDate = Date(System.currentTimeMillis() + TimeUnit.DAYS.toMillis(jwtExpiration))

        return JWT.create()
            .withIssuer(jwtIssuer)
            .withSubject(user.id)
            .withClaim("userId", user.id)
            .withClaim("email", user.email)
            .withClaim("role", user.role.name.lowercase())
            .withExpiresAt(expirationDate)
            .sign(algorithm)
    }

    override suspend fun getUserById(userId: String): com.sunrei.model.User? {
        return authRepository.findById(userId)
    }
}
