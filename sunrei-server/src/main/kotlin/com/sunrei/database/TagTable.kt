package com.sunrei.database

import com.sunrei.utils.IdPrefix

object Tags : ULIDTable("tag", IdPrefix.TAG) {
    val labelEn = varchar("label_en", 64)
    val labelKo = varchar("label_ko", 64)
    val description = text("description").nullable()
}
