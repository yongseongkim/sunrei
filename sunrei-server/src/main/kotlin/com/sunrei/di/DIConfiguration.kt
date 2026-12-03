package com.sunrei.di

import com.sunrei.auth.provider.OAuthProviderFactory
import com.sunrei.auth.service.AuthRepository
import com.sunrei.auth.service.AuthService
import com.sunrei.auth.service.IAuthRepository
import com.sunrei.auth.service.IAuthService
import com.sunrei.service.StreetViewService
import com.sunrei.service.PlaceService
import com.sunrei.service.S3Config
import com.sunrei.service.S3Service
import com.sunrei.service.SearchService
import com.sunrei.service.SourceService
import com.sunrei.service.SunreiService
import com.sunrei.service.SunreiSpotService
import com.sunrei.service.TagService
import com.sunrei.service.UserService
import com.sunrei.service.InstagramService
import com.sunrei.service.YoutubeService
import io.ktor.client.HttpClient
import io.ktor.client.engine.cio.CIO
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.serialization.kotlinx.json.json
import io.ktor.server.application.Application
import io.ktor.server.config.ApplicationConfig
import io.ktor.server.plugins.di.DI
import io.ktor.server.plugins.di.dependencies

object ServiceLocator {
    val streetViewService = StreetViewService()
    lateinit var httpClient: Lazy<HttpClient>
    lateinit var s3Config: S3Config
    lateinit var s3Service: S3Service
    lateinit var userService: UserService
    lateinit var placeService: PlaceService
    lateinit var tagService: TagService
    lateinit var sourceService: SourceService
    lateinit var sunreiService: SunreiService
    lateinit var sunreiSpotService: SunreiSpotService
    lateinit var searchService: SearchService
    lateinit var youtubeService: YoutubeService
    lateinit var instagramService: InstagramService
    lateinit var authRepository: IAuthRepository
    lateinit var authService: IAuthService
}

fun Application.configureDI() {
    val config = environment.config

    dependencies {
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

        val httpClientLazy = lazy {
            HttpClient(CIO) {
                install(HttpTimeout)
                install(ContentNegotiation) {
                    json()
                }
            }
        }

        val pageTokenSecret = config.property("jwt.pageToken.secret").getString()
        require(pageTokenSecret.isNotBlank()) { "jwt.pageToken.secret must not be blank" }

        val placeService = PlaceService(pageTokenSecret)
        val userService = UserService()
        val tagService = TagService(pageTokenSecret)
        val sourceService = SourceService(pageTokenSecret)

        val s3Service = S3Service(httpClientLazy.value, s3Config)

        val sunreiService = SunreiService(placeService, tagService, pageTokenSecret)

        val youtubeService = YoutubeService(sunreiService, pageTokenSecret)

        val instagramService = InstagramService(sunreiService, pageTokenSecret)

        val sunreiSpotService = SunreiSpotService()
        val searchService = SearchService()

        val oAuthProviderFactory = OAuthProviderFactory(config, httpClientLazy.value)

        val authRepository = AuthRepository(userService)

        val authService = AuthService(config, authRepository, oAuthProviderFactory)

        ServiceLocator.httpClient = httpClientLazy
        ServiceLocator.s3Config = s3Config
        ServiceLocator.s3Service = s3Service
        ServiceLocator.userService = userService
        ServiceLocator.placeService = placeService
        ServiceLocator.tagService = tagService
        ServiceLocator.sourceService = sourceService
        ServiceLocator.sunreiService = sunreiService
        ServiceLocator.sunreiSpotService = sunreiSpotService
        ServiceLocator.searchService = searchService
        ServiceLocator.youtubeService = youtubeService
        ServiceLocator.instagramService = instagramService
        ServiceLocator.authRepository = authRepository
        ServiceLocator.authService = authService
    }
}
