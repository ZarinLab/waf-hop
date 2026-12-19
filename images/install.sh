#!/bin/sh
# Run only in a networkless build step. Never start the watchdog here.
set -eu
if [ "$1" != offline ] && [ "$1" != hybrid ]; then
    exit 2
fi
export registered_server=NGINX OPENAPPSEC_NANO_AGENT=TRUE
cd /nano-service-installers
./install-cp-nano-agent.sh --install --container_mode --skip_registration "--${1}_mode" --ignore all
./install-cp-nano-attachment-registration-manager.sh --install
./install-cp-nano-agent-cache.sh --install
./install-cp-nano-service-http-transaction-handler.sh --install
test -x /etc/cp/watchdog/cp-nano-watchdog
test -x /etc/cp/HttpTransactionHandler/cp-nano-http-transaction-handler
test "$(cat /etc/cp/conf/ignore-packages.txt)" = all
test ! -e /etc/cp/conf/agent_details.json
cd /etc/cp
mkdir -p /opt/seed
mv orchestration/cp-nano-orchestration.cfg conf/orchestration.cfg
ln -s ../conf/orchestration.cfg orchestration/cp-nano-orchestration.cfg
mv conf "/opt/seed/$1"
mv watchdog /opt/seed/watchdog
mkdir conf watchdog
# Use the patched Alpine libraries for the agent's private search path too.
cd /usr/lib/cpnano
for lib in libcrypto.so.3 libssl.so.3 libxml2.so.2.13.9 libxml2.so.2; do
    test -f "/usr/lib/$lib"
    ln -sf "/usr/lib/$lib" "$lib"
done
ln -sf libcrypto.so.3 libcrypto.so
ln -sf libssl.so.3 libssl.so
ln -sf libxml2.so.2 libxml2.so
rm /etc/cp/bin/yq
# Keep the upstream notices without carrying dormant installers or build logs.
cd /nano-service-installers
./install-cp-nano-agent.sh --noexec --target /tmp/notices
for notice in EULA.txt Licenses-for-Third-Party-Components.txt; do
    cp "/tmp/notices/$notice/$notice" /usr/share/doc/waf-hop/
done
cd /
rm -rf /tmp/notices /nano-service-installers /cp-nano-agent /entry.sh /var/log/nano_agent /opt/install.sh
mkdir -m 0700 /var/log/nano_agent
