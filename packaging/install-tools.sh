#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tools_dir="$repo_dir/packaging/tools"
bin_dir="${HOME:?HOME must be set}/bin"
mkdir -p "$bin_dir"

for source in "$tools_dir"/*; do
    [ -f "$source" ] || continue
    name=${source##*/}
    target="$bin_dir/$name"
    install -m 0755 "$source" "$target"
done
echo "AIF Pedalboard ツールを $bin_dir に配置しました。"
