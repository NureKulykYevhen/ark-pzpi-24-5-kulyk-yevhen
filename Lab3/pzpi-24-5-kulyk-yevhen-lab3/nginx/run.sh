#!/bin/sh
# Запускає Nginx і перечитує налаштування, коли змінюється сертифікат.
certificate=/etc/nginx/certificates/server.crt

(
    current=$(md5sum "$certificate")
    while sleep 5; do
        latest=$(md5sum "$certificate")
        if [ "$latest" != "$current" ] && nginx -s reload; then
            current=$latest
        fi
    done
) &

exec nginx -g "daemon off;"
