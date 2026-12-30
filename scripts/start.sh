#!/bin/sh
set -e
cd /app

if ! command -v ffmpeg >/dev/null 2>&1; then
    apk add --no-cache ffmpeg
fi

if ! python3 -c "import flask, requests, qrcode, cryptography, aiohttp, aiofiles, pymysql" >/dev/null 2>&1; then
    pip3 config set global.index-url https://mirrors.aliyun.com/pypi/simple/
    pip3 install --no-cache-dir -r requirements.txt
fi

exec python3 backend/main.py
