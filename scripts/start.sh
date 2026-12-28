#!/bin/sh
set -e
cd /app
apk add --no-cache ffmpeg
pip3 config set global.index-url https://mirrors.aliyun.com/pypi/simple/
pip3 install --no-cache-dir -r requirements.txt
exec python3 backend/main.py