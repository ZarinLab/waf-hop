FROM ghcr.io/openappsec/agent@sha256:e8f2ef2b33a6d96ad22a3289bceb44e5364d25691e82a8d881f682c3f015433a AS patched
COPY LICENSE.open-appsec NOTICE NOTICE.attachment /usr/share/doc/waf-hop/
RUN apk add --no-cache --upgrade \
    apk-tools=3.0.13-r0 libapk=3.0.13-r0 xz-libs=5.8.5-r0 \
    busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 libxml2=2.13.9-r5 \
    libffi=3.8.3-r0 sqlite-libs=3.54.1-r1 python3=3.14.11-r0 \
    python3-ndbm=3.14.11-r0 python3-pycache-pyc0=3.14.11-r0 \
    pyc=3.14.11-r0 python3-pyc=3.14.11-r0
COPY install.sh /opt/install.sh

FROM patched AS hybrid
RUN --network=none sh /opt/install.sh hybrid

FROM patched AS agent
RUN --network=none sh /opt/install.sh offline
COPY --from=hybrid /opt/seed/hybrid /opt/seed/hybrid
COPY --from=hybrid /etc/cp/certs/fog.pem /opt/seed/fog.pem
# Replace the installer's legacy CLI with the same major version.
ADD --checksum=sha256:6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9 --chmod=0755 https://github.com/mikefarah/yq/releases/download/v4.55.1/yq_linux_amd64 /etc/cp/bin/yq
COPY LICENSE.yq /usr/share/doc/waf-hop/

# Grant the runtime group read/execute access to the installed services.
# Binaries and seeds stay root-owned on the read-only image.
RUN --network=none chgrp -Rh 10001 /etc/cp /opt/seed /usr/lib/cpnano && \
    chmod -R g+rX /etc/cp /opt/seed /usr/lib/cpnano

# Export just the installed filesystem. Starting the image without the chart
# must never invoke the upstream registration entrypoint.
FROM scratch
COPY --from=agent / /
LABEL org.opencontainers.image.source="https://github.com/ZarinLab/shieldwarden" \
      org.opencontainers.image.base.name="ghcr.io/openappsec/agent" \
      org.opencontainers.image.base.digest="sha256:e8f2ef2b33a6d96ad22a3289bceb44e5364d25691e82a8d881f682c3f015433a"
ENV IMAGE_VERSION=1.1.38 OPENAPPSEC_NANO_AGENT=TRUE
USER 10001:10001
CMD ["/bin/false"]
