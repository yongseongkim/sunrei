package com.sunrei.routes.app

import io.ktor.http.Parameters

internal fun Parameters.optionalLat(name: String): Double? {
    val raw = this[name]?.trim()
    if (raw.isNullOrEmpty()) return null
    val value = raw.toDoubleOrNull()
        ?: throw IllegalArgumentException("$name must be a valid number")
    require(value.isFinite() && value in -90.0..90.0) { "$name must be between -90 and 90" }
    return value
}

internal fun Parameters.optionalLng(name: String): Double? {
    val raw = this[name]?.trim()
    if (raw.isNullOrEmpty()) return null
    val value = raw.toDoubleOrNull()
        ?: throw IllegalArgumentException("$name must be a valid number")
    require(value.isFinite() && value in -180.0..180.0) { "$name must be between -180 and 180" }
    return value
}

internal fun Parameters.optionalCenter(): Pair<Double?, Double?> =
    optionalLat("centerLat") to optionalLng("centerLng")
