# syntax=docker/dockerfile:1
FROM --platform=$BUILDPLATFORM golang:1.27.5-alpine3.24@sha256:73ccbb50bd7aee45389a12248d61e76f144a841429551fd6208201b535b09868 AS compiler
WORKDIR /src
ADD --checksum=sha256:be0432543a047253fb072e2bb153848ce4142bd1045b371a49038963102b8914 https://codeload.github.com/openappsec/smartsync-tuning/tar.gz/f34974545ab016222b7b791f40eec335c9796894 /tmp/source.tgz
COPY offline.patch /tmp/offline.patch
RUN apk add --no-cache patch && tar xzf /tmp/source.tgz --strip-components=1 && patch -p1 < /tmp/offline.patch
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go mod download && go mod verify
ARG TARGETARCH
RUN --network=none GOARCH=$TARGETARCH go build -mod=readonly -trimpath -ldflags="-s -w" -o /out/tuning ./cmd/server

FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
LABEL org.opencontainers.image.source="https://github.com/ZarinLab/shieldwarden"
RUN apk upgrade --no-cache && apk add --no-cache python3 postgresql17 postgresql17-client age curl ca-certificates
COPY --from=compiler /src/LICENSE /licenses/openappsec-smartsync-tuning
COPY --from=compiler /out/tuning /usr/local/bin/tuning
COPY --from=compiler /src/configs/ /configs/
COPY NOTICE /licenses/NOTICE
RUN sed -i "s/^postgres:x:70:70:/postgres:x:10070:10070:/" /etc/passwd && sed -i "s/^postgres:x:70:/postgres:x:10070:/" /etc/group && test "$(id -u postgres)" = 10070
USER 10070:10070
ENTRYPOINT ["/usr/local/bin/tuning"]
