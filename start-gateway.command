#!/bin/sh
set -eu
cd "$(dirname "$0")"
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export PATH
if [ "$#" -eq 0 ] && [ -t 0 ]; then
    echo "SeekMemory · 单用户本机网关"
    echo "直接回车启动。首次接入 DSH 请先退出宿主，再输入配置名称（如 desktop）。"
    echo "输入名称会备份该配置、链接当前源码并设置单用户连接。已有自定义补丁时会停止。"
    printf "DSH 配置名称（留空不修改）> "
    IFS= read -r profile
    if [ -n "$profile" ]; then
        set -- --connect-dsh "$profile"
    fi
fi
exec /bin/sh scripts/launch-python.sh scripts/start_gateway.py "$@"
