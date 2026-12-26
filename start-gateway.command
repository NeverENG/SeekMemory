#!/bin/sh
set -eu
cd "$(dirname "$0")"
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export PATH
if [ "$#" -eq 0 ] && [ -t 0 ]; then
    set -- --menu
fi
exec /bin/sh scripts/launch-python.sh scripts/start_gateway.py "$@"
