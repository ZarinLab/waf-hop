#!/bin/sh
# Source from a Linux preStop hook. Use monotonic time and both TCP tables.
drain_seconds() {
    read -r uptime _ < /proc/uptime
    echo "${uptime%%.*}"
}

# Arguments: space-separated uppercase hex ports, one local relay endpoint
# (or empty), warning time and orphan-only stop time in seconds.
wait_for_proxy() {
    start=$(drain_seconds)
    quiet=0
    unowned=0
    warned=0
    while :; do
        elapsed=$(($(drain_seconds) - start))
        if [ "$warned" -eq 0 ] && [ "$elapsed" -ge "$3" ]; then
            echo "WAF drain time limit reached" > /dev/termination-log || :
            warned=1
        fi
        # Treat an awk error, absent table or unrecognized row as busy.
        # Never use awk's exit code alone to identify pending output.
        state=$(awk -v ports="$1" -v relay="$2" '
            BEGIN {
                n=split(ports, p, " ")
                if (!n) busy=1
                for (i=1; i<=n; i++) {
                    if (length(p[i]) != 4 || p[i] !~ /^[0-9A-F]+$/) busy=1
                    watch[p[i]]=1
                }
            }
            FNR == 1 {
                if ($1 == "sl" && $2 == "local_address") headers++
                else busy=1
                next
            }
            {
                if (split($2, addr, ":") != 2 || addr[1] !~ /^[0-9A-F]+$/ ||
                    (length(addr[1]) != 8 && length(addr[1]) != 32) ||
                    length(addr[2]) != 4 || addr[2] !~ /^[0-9A-F]+$/) busy=1
                if ($2 == relay || !(addr[2] in watch)) next
                if (NF < 10) { busy=1; next }
                if ($4 == "06" || $4 == "07") next
                if ($4 == "04" && $10 ~ /^0$/ && length($5) == 17 &&
                    $5 ~ /^[0-9A-F]+:00000000$/ && $5 != "00000000:00000000") {
                    # FIN itself consumes a sequence number. Anything more
                    # is still in the kernel and delivery is unconfirmed.
                    if ($5 != "00000001:00000000") pending=1
                    next
                }
                busy=1
            }
            END { print (busy || headers != 2 ? "busy" : pending ? "pending" : "quiet") }
        ' /proc/net/tcp /proc/net/tcp6) || state=busy
        case "$state" in
            quiet) quiet=$((quiet+1)); unowned=0 ;;
            pending) unowned=$((unowned+1)); quiet=0 ;;
            *) quiet=0; unowned=0 ;;
        esac
        if [ "$quiet" -ge 3 ]; then return 0; fi
        if [ "$unowned" -ge 3 ] && [ "$elapsed" -ge "$4" ]; then
            echo "WAF drain incomplete, orphaned TCP output unacknowledged" > /dev/termination-log || :
            return 0
        fi
        sleep 1
    done
}
