# build.gradle.kts의 jvmToolchain(21)에 맞춰 JDK 21 이미지를 쓴다.
FROM amazoncorretto:21-alpine AS builder

WORKDIR /build

COPY sunrei-server/gradlew \
     sunrei-server/build.gradle.kts \
     sunrei-server/settings.gradle.kts \
     sunrei-server/gradle.properties ./

COPY sunrei-server/gradle ./gradle

COPY sunrei-server/src ./src

# build.gradle.kts가 ../sunrei-api의 OpenAPI 명세로 DTO를 생성한다.
COPY sunrei-api ../sunrei-api

RUN ./gradlew buildFatJar --no-daemon

FROM amazoncorretto:21-alpine

WORKDIR /app

COPY --from=builder /build/build/libs/sunrei-server-all.jar ./sunrei-server.jar

RUN addgroup -g 1001 -S appuser && \
    adduser -S appuser -u 1001 && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 3100

ENV PORT=3100

ENV KTOR_ENV=prod

CMD ["java", "-jar", "sunrei-server.jar"]
