#!/bin/sh
# Finder starts outside the checkout. Only use an installed Python, never download one.
set -eu
cd "$(dirname "$0")"
if command -v python3 >/dev/null && python3 -I -S -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    exec python3 -I -B -S scripts/try_memory.py --interactive
fi
for uv in uv /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.local/bin/uv"; do
    if command -v "$uv" >/dev/null && py=$("$uv" python find --offline --no-python-downloads '>=3.10' 2>/dev/null); then
        exec "$py" -I -B -S scripts/try_memory.py --interactive
    fi
done
echo '未找到 Python 3.10 或更新版本。请先安装 Python，再打开本文件。' >&2
exit 1
