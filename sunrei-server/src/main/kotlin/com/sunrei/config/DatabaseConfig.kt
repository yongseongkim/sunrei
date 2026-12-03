package com.sunrei.config

import com.zaxxer.hikari.HikariConfig
import com.zaxxer.hikari.HikariDataSource
import io.ktor.server.config.ApplicationConfig
import org.jetbrains.exposed.sql.Database

object DatabaseConfig {
    fun init(config: ApplicationConfig): HikariDataSource {
        val dataSource = hikari(config)
        Database.connect(dataSource)
        return dataSource
    }

    private fun hikari(appConfig: ApplicationConfig): HikariDataSource {
        val config = HikariConfig()
        config.driverClassName = "org.postgresql.Driver"

        val host = appConfig.property("database.host").getString()
        val port = appConfig.property("database.port").getString()
        val name = appConfig.property("database.name").getString()
        val user = appConfig.property("database.user").getString()
        val password = appConfig.property("database.password").getString()

        config.jdbcUrl = "jdbc:postgresql://$host:$port/$name"
        config.username = user
        config.password = password
        config.maximumPoolSize = appConfig.property("database.poolSize").getString().toInt()
        config.connectionTimeout = appConfig.property("database.connectionTimeout").getString().toLong()
        config.isAutoCommit = false
        config.transactionIsolation = "TRANSACTION_REPEATABLE_READ"
        config.validate()
        return HikariDataSource(config)
    }
}
