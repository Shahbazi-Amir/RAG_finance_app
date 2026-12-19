# The runtime and compile-time API are the same Keycloak release.
ARG KEYCLOAK_IMAGE=quay.io/keycloak/keycloak:26.8.2
FROM ${KEYCLOAK_IMAGE} AS keycloak
FROM eclipse-temurin:21-jdk AS compile
COPY --from=keycloak /opt/keycloak/lib/lib/main/ /keycloak-libs/
WORKDIR /build
COPY src/ src/
COPY resources/ resources/
RUN mkdir -p classes test-classes \
    && javac -encoding UTF-8 -cp '/keycloak-libs/*' -d classes src/finance/recovery/VerifiedEmailGate.java \
    && javac -encoding UTF-8 -cp 'classes:/keycloak-libs/*' -d test-classes src/finance/recovery/VerifiedEmailGateTest.java \
    && java -cp 'classes:test-classes:/keycloak-libs/*' finance.recovery.VerifiedEmailGateTest \
    && cp -R resources/. classes/ \
    && jar --create --file /build/finance-verified-reset-email.jar -C classes .
FROM keycloak
LABEL org.opencontainers.image.base.name="quay.io/keycloak/keycloak:26.8.2"
COPY --from=compile --chown=1000:0 /build/finance-verified-reset-email.jar /opt/keycloak/providers/
