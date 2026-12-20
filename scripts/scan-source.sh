#!/usr/bin/env bash
# Run from the repository root on Linux amd64. Only print finding metadata.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fetch() {
    curl --proto '=https' --proto-redir '=https' --retry 3 -fsSL "$1" -o "$tmp/$2"
    echo "$3  $tmp/$2" | sha256sum -c -
}
fetch https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
    lint.tgz 8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8
tar xzf "$tmp/lint.tgz" -C "$tmp" actionlint
"$tmp/actionlint" .github/workflows/*.yml
shellcheck scripts/*.sh images/*.sh

fetch https://github.com/opengrep/opengrep/releases/download/v2.2.0/opengrep_linux_x86 \
    opengrep c5c4eaa125fb86348107e90faedee4fb8dfcd69b02eede3d035a7dd798e73a74
fetch https://codeload.github.com/opengrep/opengrep-rules/tar.gz/f1d2b562b414783763fd02a6ed2736eaed622efa \
    rules.tgz 9a5f1cd5c625418cc1c776120123e2d4371df9bb66e099426b17c3488e13619d
chmod +x "$tmp/opengrep"
mkdir "$tmp/rules"
tar xzf "$tmp/rules.tgz" -C "$tmp/rules" --strip-components=1
rules=()
for group in bash yaml/github-actions python/lang/security javascript/lang/security c; do
    rules+=(--config "$tmp/rules/$group")
done
# Go templates are not YAML. Trivy checks both packaged render paths in
# the runtime job and the source scan still covers executable chart files.
"$tmp/opengrep" scan --enable-interfile --disable-nosem --no-git-ignore --exclude=.git --exclude=chart/waf-hop/templates \
    --exclude=chart/waf-hop/charts/platform/templates \
    --json "${rules[@]}" . > "$tmp/code.json"
jq -c '.errors[] | {path,level,line:.spans[0].start.line}' "$tmp/code.json"
jq -c '.results[] | {severity:.extra.severity,rule:.check_id,file:.path,line:.start.line}' "$tmp/code.json"
jq -e '(.paths.scanned | length > 0) and (.errors | length == 0) and
    all(.results[]; .extra.severity != "ERROR")' "$tmp/code.json"
