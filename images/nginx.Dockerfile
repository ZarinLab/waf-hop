FROM ghcr.io/openappsec/nginx-attachment@sha256:91db83b58cc6e8bccdbb639577144a538e7a741cf559dc5faff0163a6f0fac46 AS patched
LABEL org.opencontainers.image.source="https://github.com/ZarinLab/waf-hop" \
      org.opencontainers.image.base.name="ghcr.io/openappsec/nginx-attachment" \
      org.opencontainers.image.base.digest="sha256:91db83b58cc6e8bccdbb639577144a538e7a741cf559dc5faff0163a6f0fac46"
COPY LICENSE.open-appsec NOTICE NOTICE.attachment /usr/share/doc/waf-hop/
RUN apk add --no-cache --upgrade \
    apk-tools=3.0.13-r0 libapk=3.0.13-r0 xz-libs=5.8.5-r0 \
    busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 libxml2=2.13.9-r5 \
    zstd-libs=1.6.0-r1 libexpat=2.11.0-r0
