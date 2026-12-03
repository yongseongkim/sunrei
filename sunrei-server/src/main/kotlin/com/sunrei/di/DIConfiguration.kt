package com.sunrei.di

import com.sunrei.auth.provider.GoogleOAuthProvider
import com.sunrei.auth.service.AuthConfig
import com.sunrei.auth.service.AuthService
import com.sunrei.service.InstagramService
import com.sunrei.service.PlaceService
import com.sunrei.service.S3Config
import com.sunrei.service.S3Service
import com.sunrei.service.SearchService
import com.sunrei.service.SourceService
import com.sunrei.service.StreetViewService
import com.sunrei.service.SunreiService
import com.sunrei.service.SunreiSpotService
import com.sunrei.service.TagService
import com.sunrei.service.UserService
import com.sunrei.service.YoutubeService
import io.ktor.client.HttpClient
import io.ktor.client.engine.cio.CIO
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.serialization.kotlinx.json.json
import io.ktor.server.config.ApplicationConfig

class AppServices(
    val httpClient: HttpClient,
    val s3Service: S3Service,
    val userService: UserService,
    val placeService: PlaceService,
    val tagService: TagService,
    val sourceService: SourceService,
    val sunreiService: SunreiService,
    val sunreiSpotService: SunreiSpotService,
    val streetViewService: StreetViewService,
    val searchService: SearchService,
    val youtubeService: YoutubeService,
    val instagramService: InstagramService,
    val authService: AuthService
) {
    fun close() {
        runCatching { s3Service.close() }
        runCatching { httpClient.close() }
    }
}

fun buildAppServices(config: ApplicationConfig): AppServices {
    val awsRegion = config.property("aws.region").getString()
    val awsBucket = config.property("aws.s3.bucket").getString()
    val s3Config = S3Config(
        region = awsRegion,
        bucketName = awsBucket,
        accessKeyId = config.property("aws.accessKeyId").getString(),
        secretAccessKey = config.property("aws.secretAccessKey").getString(),
        publicUrl = config.propertyOrNull("aws.s3.publicUrl")?.getString()
            ?: "https://$awsBucket.s3.$awsRegion.amazonaws.com"
    )

    val httpClient = HttpClient(CIO) {
        install(HttpTimeout)
        install(ContentNegotiation) {
            json()
        }
    }

    val pageTokenSecret = config.property("jwt.pageToken.secret").getString()
    require(pageTokenSecret.isNotBlank()) { "jwt.pageToken.secret must not be blank" }

    val authConfig = AuthConfig(
        jwtSecret = config.property("auth.jwt.secret").getString(),
        jwtIssuer = config.property("auth.jwt.issuer").getString(),
        jwtExpirationDays = config.property("auth.jwt.expiration").getString().toLong()
    )
    val googleClientId = config.property("auth.oauth.google.clientId").getString()

    val placeService = PlaceService(pageTokenSecret)
    val userService = UserService()
    val tagService = TagService(pageTokenSecret)
    val sourceService = SourceService(pageTokenSecret)
    val s3Service = S3Service(httpClient, s3Config)
    val sunreiService = SunreiService(placeService, tagService, pageTokenSecret)
    val youtubeService = YoutubeService(sunreiService, pageTokenSecret)
    val instagramService = InstagramService(sunreiService, pageTokenSecret)
    val sunreiSpotService = SunreiSpotService()
    val streetViewService = StreetViewService()
    val searchService = SearchService()
    val googleOAuthProvider = GoogleOAuthProvider(googleClientId, httpClient)
    val authService = AuthService(authConfig, userService, googleOAuthProvider)

    return AppServices(
        httpClient = httpClient,
        s3Service = s3Service,
        userService = userService,
        placeService = placeService,
        tagService = tagService,
        sourceService = sourceService,
        sunreiService = sunreiService,
        sunreiSpotService = sunreiSpotService,
        streetViewService = streetViewService,
        searchService = searchService,
        youtubeService = youtubeService,
        instagramService = instagramService,
        authService = authService
    )
}
