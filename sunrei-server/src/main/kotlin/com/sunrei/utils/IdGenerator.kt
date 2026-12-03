package com.sunrei.utils

import com.github.f4b6a3.ulid.UlidCreator

private const val MAX_PREFIX_LENGTH = 6

/**
 * id 컬럼이 VARCHAR(32)이고 ULID가 26자이므로 prefix는 1..6자여야 한다.
 */
enum class IdPrefix(val value: String) {
    USER("U"),
    OAUTH_PROVIDER("OAUTH"),
    PLACE("P"),
    TAG("T"),
    SOURCE("SRC"),
    SUNREI("SR"),
    SUNREI_SPOT("SS"),
    YOUTUBE_TEXT("YT"),
    YOUTUBE_RUN("YR"),
    YOUTUBE_PLACE("YP"),
    YOUTUBE_ATTEMPT("YA"),
    INSTAGRAM_TEXT("IT"),
    INSTAGRAM_RUN("IR"),
    INSTAGRAM_PLACE("IP"),
    INSTAGRAM_ATTEMPT("IA");

    init {
        require(value.length in 1..MAX_PREFIX_LENGTH) {
            "ID prefix '$value' exceeds max length $MAX_PREFIX_LENGTH for VARCHAR(32) ULID column"
        }
    }
}

object IdGenerator {
    fun generate(prefix: IdPrefix): String {
        val ulid = UlidCreator.getUlid()
        return "${prefix.value}${ulid.toString().lowercase()}"
    }
}
