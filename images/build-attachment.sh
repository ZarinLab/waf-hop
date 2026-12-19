#!/bin/sh
# Generate headers with the same ABI flags as the pinned server.
set -eu
mkdir -p /work/nginx-src /work/attachment /out/nginx/modules
tar xzf /tmp/nginx.tgz -C /work/nginx-src --strip-components=1
tar xzf /tmp/attachment.tgz -C /work/attachment --strip-components=1
cd /work/nginx-src
test "$(nginx -v 2>&1)" = "nginx version: nginx/1.30.9"
flags=$(nginx -V 2>&1 | sed -n 's/^configure arguments: //p' | sed 's/ --with-cc-opt=.*//')
printf '%s\n' "$flags" | grep -q ' --with-compat '
# Split the pinned server's options into individual arguments without eval.
set -f
# shellcheck disable=SC2086
./configure $flags
set +f
awk '/^ALL_INCS =/{active=1} active && !NF{exit} active{for(i=1;i<=NF;i++)if($i=="-I")print $(i+1)}' \
    objs/Makefile > include_paths.mk
grep -qx objs include_paths.mk
printf '%s\n' '-Os -fstack-protector-strong -D_FORTIFY_SOURCE=2' > cc_flags.mk
cmake -S /work/attachment -B /work/build -DCMAKE_INSTALL_PREFIX=/work \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_BUILD_TYPE=Release -DCMAKE_SKIP_RPATH=ON
cmake --build /work/build --target ngx_module -j 2
for lib in libshmem_ipc_2.so libosrc_nginx_attachment_util.so libosrc_compression_utils.so; do
    cp "$(find /work/build -name "$lib")" "/out/$lib"
done
cp "$(find /work/build -name libngx_module.so)" /out/nginx/modules/ngx_cp_attachment_module.so
