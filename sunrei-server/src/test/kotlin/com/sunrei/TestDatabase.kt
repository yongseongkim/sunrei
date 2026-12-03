package com.sunrei

import org.flywaydb.core.Flyway
import org.jetbrains.exposed.sql.Database
import org.testcontainers.postgresql.PostgreSQLContainer
import org.testcontainers.utility.DockerImageName

object TestDatabase {
    private val postgres = PostgreSQLContainer(
        DockerImageName.parse("postgis/postgis:16-3.4-alpine").asCompatibleSubstituteFor("postgres")
    ).withCreateContainerCmdModifier { it.withPlatform("linux/amd64") }

    @Volatile
    private var initialized = false

    @Synchronized
    fun connect() {
        if (!initialized) {
            postgres.start()
            Flyway.configure()
                .dataSource(postgres.jdbcUrl, postgres.username, postgres.password)
                .locations("classpath:db/migration")
                .load()
                .migrate()
            Database.connect(
                postgres.jdbcUrl,
                driver = "org.postgresql.Driver",
                user = postgres.username,
                password = postgres.password
            )
            Runtime.getRuntime().addShutdownHook(Thread { postgres.stop() })
            initialized = true
        }
    }

    val jdbcUrl: String get() { connect(); return postgres.jdbcUrl }
    val username: String get() { connect(); return postgres.username }
    val password: String get() { connect(); return postgres.password }
}
