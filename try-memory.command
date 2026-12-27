#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec /bin/sh scripts/launch-python.sh scripts/try_memory.py --interactive "$@"
