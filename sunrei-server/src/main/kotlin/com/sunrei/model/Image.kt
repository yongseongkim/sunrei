package com.sunrei.model

import kotlinx.serialization.Serializable

@Serializable
data class Image(
    val url: String,
    val width: Int? = null,
    val height: Int? = null,
)
