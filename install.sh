#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -ne 0 ]; then echo "使い方: $0" >&2; exit 2; fi

sh "$repo_dir/packaging/install-user.sh"
sh "$repo_dir/packaging/install-tools.sh"

echo "AIF Pedalboard のシステム環境とユーザー用ツールを配置しました。"
