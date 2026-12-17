#!/bin/sh
# scripts/nginx-render.sh  (runs via the official image's /docker-entrypoint.d
# hooks, BEFORE nginx starts; renders the nginx config template)
set -e
sed "s/\$HF4_HOSTS/${HF4_HOSTS}/g" /etc/nginx/hf4/nginx.conf.template \
    > /etc/nginx/nginx.conf
