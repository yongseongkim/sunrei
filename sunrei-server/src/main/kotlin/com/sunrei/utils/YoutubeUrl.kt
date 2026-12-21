package com.sunrei.utils

import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

/**
 * YouTube 영상 URL에서 11자리 영상 ID를 추출한다.
 * 재생목록·채널·위조 호스트·비-HTTP 주소처럼 영상 식별자가 없는 링크는 null을 반환한다.
 */
object YoutubeUrl {
    private val VIDEO_HOSTS = setOf(
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com"
    )
    private val SHORT_HOSTS = setOf("youtu.be", "www.youtu.be")
    private val PATH_PREFIXES = setOf("embed", "shorts", "live")
    private val VIDEO_ID_REGEX = Regex("^[A-Za-z0-9_-]{11}$")

    fun extractVideoId(rawUrl: String?): String? {
        val trimmed = rawUrl?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val uri = runCatching { URI(trimmed) }.getOrNull() ?: return null
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http" && scheme != "https") return null

        val host = uri.host?.lowercase() ?: return null
        val segments = (uri.rawPath ?: "").split('/').filter { it.isNotEmpty() }

        val videoId = when {
            host in SHORT_HOSTS -> segments.firstOrNull()
            host in VIDEO_HOSTS -> when {
                segments.size == 1 && segments[0] == "watch" -> queryParam(uri.rawQuery, "v")
                segments.size >= 2 && segments[0] in PATH_PREFIXES -> segments[1]
                else -> null
            }
            else -> null
        }

        return videoId?.takeIf { VIDEO_ID_REGEX.matches(it) }
    }

    private fun queryParam(rawQuery: String?, name: String): String? {
        if (rawQuery.isNullOrEmpty()) return null
        for (part in rawQuery.split('&')) {
            if (part.isEmpty()) continue
            val eq = part.indexOf('=')
            if (eq < 0) continue
            val key = decodeComponent(part.substring(0, eq)) ?: continue
            if (key == name) {
                return decodeComponent(part.substring(eq + 1))
            }
        }
        return null
    }

    private fun decodeComponent(value: String): String? =
        runCatching { URLDecoder.decode(value, StandardCharsets.UTF_8) }.getOrNull()
}
