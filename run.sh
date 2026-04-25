#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
exec /usr/bin/python3 chat.py "$@"
