package com.sunrei.database

import com.sunrei.utils.IdGenerator
import com.sunrei.utils.IdPrefix
import kotlinx.datetime.Clock
import org.jetbrains.exposed.sql.Table
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.kotlin.datetime.timestamp
import org.jetbrains.exposed.sql.statements.InsertStatement

abstract class ULIDTable(name: String, private val idPrefix: IdPrefix) : Table(name) {
    val id = varchar("id", 32)

    override val primaryKey = PrimaryKey(id)

    fun generateId(): String = IdGenerator.generate(idPrefix)
}

abstract class ULIDTimestampedTable(name: String, idPrefix: IdPrefix) : ULIDTable(name, idPrefix) {
    val createdAt = timestamp("created_at").clientDefault { Clock.System.now() }
    val updatedAt = timestamp("updated_at").clientDefault { Clock.System.now() }
}

fun <T : ULIDTable> T.insertAndGetId(body: T.(InsertStatement<Number>) -> Unit): String {
    val generatedId = generateId()
    insert {
        it[id] = generatedId
        body(it)
    }
    return generatedId
}