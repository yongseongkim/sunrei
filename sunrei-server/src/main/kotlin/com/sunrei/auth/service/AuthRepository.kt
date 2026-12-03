package com.sunrei.auth.service

import com.sunrei.model.User
import com.sunrei.model.UserRole
import com.sunrei.service.UserService

interface IAuthRepository {
    fun findByOAuthProvider(
        provider: String,
        providerUserId: String
    ): User?

    fun findByEmail(email: String): User?

    fun createUserWithOAuth(
        provider: String,
        providerUserId: String,
        email: String,
        name: String?,
        role: UserRole = UserRole.USER,
        providerData: Map<String, String?> = emptyMap()
    ): Pair<User, Boolean>

    fun linkOAuthProvider(
        userId: String,
        provider: String,
        providerUserId: String,
        providerData: Map<String, String?> = emptyMap()
    ): Boolean

    fun updateUser(
        userId: String,
        email: String,
        name: String?
    ): User

    fun findById(id: String): User?

    fun isAdmin(id: String): Boolean
}

class AuthRepository(
    private val userService: UserService
) : IAuthRepository {
    override fun findByOAuthProvider(
        provider: String,
        providerUserId: String
    ): User? {
        return userService.findByOAuthProvider(provider, providerUserId)
    }

    override fun findByEmail(email: String): User? {
        return userService.findByEmail(email)
    }

    override fun createUserWithOAuth(
        provider: String,
        providerUserId: String,
        email: String,
        name: String?,
        role: UserRole,
        providerData: Map<String, String?>
    ): Pair<User, Boolean> {
        val existingUser = findByEmail(email)

        return if (existingUser != null) {
            userService.linkOAuthProvider(
                userId = existingUser.id,
                provider = provider,
                providerUserId = providerUserId,
                providerData = providerData
            )
            Pair(existingUser, false)
        } else {
            val newUser = userService.create(
                email = email,
                name = name,
                role = role
            )

            userService.linkOAuthProvider(
                userId = newUser.id,
                provider = provider,
                providerUserId = providerUserId,
                providerData = providerData
            )

            Pair(newUser, true)
        }
    }

    override fun linkOAuthProvider(
        userId: String,
        provider: String,
        providerUserId: String,
        providerData: Map<String, String?>
    ): Boolean {
        userService.linkOAuthProvider(userId, provider, providerUserId, providerData)
        return true
    }

    override fun updateUser(
        userId: String,
        email: String,
        name: String?
    ): User {
        return userService.update(userId, email, name)!!
    }

    override fun findById(id: String): User? {
        return userService.findById(id)
    }

    override fun isAdmin(id: String): Boolean {
        return userService.isAdmin(id)
    }
}
