# Linux amd64, official NGINX 1.30.9 with the matching njs module.
FROM docker.io/library/nginx@sha256:e34b30a4e3653605a212b827a52133b54fb40b187547e5899ecd5f0cbe5f9e90 AS runtime
RUN apk add --no-cache --upgrade \
    apk-tools=3.0.13-r0 libapk=3.0.13-r0 zlib=1.4-r0 \
    busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35

FROM runtime AS build
RUN apk add --no-cache build-base brotli-dev cmake linux-headers openssl-dev pcre2-dev python3 zlib-dev
ADD --checksum=sha256:ac9d2bdee6da1f98e12eedf25775048dab2ca2253a4979f54f0402eaaf414039 https://nginx.org/download/nginx-1.30.9.tar.gz /tmp/nginx.tgz
ADD --checksum=sha256:a46c95de2535bd91ce7120714dfcffba0c18f369d2807d8ec99cb67e01e025eb https://codeload.github.com/openappsec/attachment/tar.gz/4c88f6389e301fd1958b0448f0e0ce01888a20c5 /tmp/attachment.tgz
COPY build-attachment.sh /tmp/
RUN --network=none sh /tmp/build-attachment.sh

FROM runtime
LABEL org.opencontainers.image.source="https://github.com/ZarinLab/shieldwarden" \
      org.opencontainers.image.base.name="docker.io/library/nginx" \
      org.opencontainers.image.base.digest="sha256:e34b30a4e3653605a212b827a52133b54fb40b187547e5899ecd5f0cbe5f9e90"
COPY LICENSE.open-appsec NOTICE NOTICE.attachment /usr/share/doc/waf-hop/
COPY --from=build /out/ /usr/lib/
RUN --network=none printf '%s\n' 'load_module /usr/lib/nginx/modules/ngx_http_js_module.so;' \
    'load_module /usr/lib/nginx/modules/ngx_cp_attachment_module.so;' \
    'events {}' 'http {}' >/tmp/check.conf && nginx -t -c /tmp/check.conf && rm /tmp/check.conf
