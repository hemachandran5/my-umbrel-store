#!/bin/sh
set -e
mkdir -p /app/data/topics /app/data/audio /app/data/output /app/data/projects /app/data/home/.config/opencode
chown -R 1000:1000 /app/data
exec setpriv --reuid=1000 --regid=1000 --clear-groups dumb-init -- "$@"
