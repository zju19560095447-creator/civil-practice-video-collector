#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "请安装 Python 3.12 后重试。"
  read -r -p "按回车退出"
  exit 1
fi
python3 launch.py || read -r -p "请查看上方错误，按回车退出"
