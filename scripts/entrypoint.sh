#!/bin/sh
python3 backend/main.py --level "${LEVEL:-lossless}" --mode "${MODE:-api}" --url "${URL:-''}"
