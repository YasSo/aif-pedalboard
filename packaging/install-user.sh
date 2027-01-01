#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
user_home=${HOME:?HOME must be set}
lib_dir=/usr/local/lib/aif-pedalboard
share_dir=/usr/local/share/aif-pedalboard
config_dir="$user_home/.config/aif-pedalboard"
unit_dir="$user_home/.config/systemd/user"
display_unit_dir=/etc/systemd/system
install_tmp=$(mktemp -d /tmp/aif-pedalboard-install.XXXXXX)
trap 'rm -rf "$install_tmp"' EXIT HUP INT TERM

if [ "$(id -un)" = root ]; then
    echo "通常ユーザで実行してください。" >&2
    exit 2
fi

. /etc/os-release
case "${ID:-}:$VERSION_CODENAME" in
    raspios:trixie|raspbian:trixie|debian:trixie) ;;
    *) echo "Raspberry Pi OS / Debian Trixie が必要です。" >&2; exit 1 ;;
esac
if [ "$(dpkg --print-architecture)" != arm64 ]; then
    echo "Raspberry Pi OS / Debian Trixie が必要です。" >&2
    exit 1
fi

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    ca-certificates gpgv wget curl git build-essential pkg-config python3 python3-pyqt5.qtsvg python3-rdflib \
    pyqt5-dev-tools libmagic-dev liblo-dev libasound2-dev libpulse-dev \
    libx11-dev libxcursor-dev libxext-dev qtbase5-dev libfluidsynth-dev \
    alsa-utils kbd jackd2 jack-example-tools libjack-jackd2-dev liblilv-0-0 lilv-utils lv2-dev \
    pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth

kxstudio_deb="$install_tmp/kxstudio-repos.deb"
kxstudio_pool_url='https://ppa.launchpadcontent.net/kxstudio-debian/kxstudio/ubuntu/pool/main/k/kxstudio-repos/kxstudio-repos_11.2.0_all.deb'
if ! wget --tries=3 --timeout=30 --waitretry=3 -O "$kxstudio_deb" "$kxstudio_pool_url"; then
    echo "KXStudio の配布先から取得できませんでした。公式 URL を再試行します。" >&2
    wget --tries=3 --timeout=30 --waitretry=3 -O "$kxstudio_deb" \
        'https://launchpad.net/~kxstudio-debian/+archive/kxstudio/+files/kxstudio-repos_11.2.0_all.deb'
fi
sudo apt-get install -y "$kxstudio_deb"
sudo apt-get update
carla_policy=$(LC_ALL=C apt-cache policy carla)
printf '%s\n' "$carla_policy"
if ! printf '%s\n' "$carla_policy" | grep -qE '^[[:space:]]*Candidate:[[:space:]]*[^ (]'; then
    echo "有効な APT 候補がないため Carla を導入できません。上の apt-cache policy の結果を確認してください。" >&2
    exit 1
fi
sudo apt-get install -y carla

# Resolve the current ARM64 release asset from the upstream GitHub release API.
pipedal_url=$(python3 -c 'import json,urllib.request; d=json.load(urllib.request.urlopen("https://api.github.com/repos/rerdavies/pipedal/releases/latest",timeout=30)); a=[x["browser_download_url"] for x in d.get("assets",[]) if x["name"].endswith("_arm64.deb")]; print(a[0] if a else "")')
if [ -z "$pipedal_url" ]; then echo "PiPedal の公式 ARM64 パッケージが見つかりません。" >&2; exit 1; fi
pipedal_filename=$(basename "$pipedal_url")
pipedal_cache_dir="$user_home/.cache/aif-pedalboard/downloads"
pipedal_deb="$pipedal_cache_dir/$pipedal_filename"
mkdir -p "$pipedal_cache_dir"
pipedal_package_is_valid() {
    [ -f "$1" ] &&
        [ "$(dpkg-deb --field "$1" Package 2>/dev/null || true)" = pipedal ] &&
        [ "$(dpkg-deb --field "$1" Architecture 2>/dev/null || true)" = arm64 ]
}
reuse_pipedal_package() {
    for candidate in \
        "$pipedal_deb" \
        "/tmp/$pipedal_filename" \
        "$user_home/$pipedal_filename" \
        "$user_home/Downloads/$pipedal_filename" \
        /tmp/aif-pedalboard-install.*/"$pipedal_filename"; do
        [ -f "$candidate" ] || continue
        if pipedal_package_is_valid "$candidate"; then
            if [ "$candidate" != "$pipedal_deb" ]; then
                install -m 0644 "$candidate" "$pipedal_deb"
            fi
            echo "PiPedal パッケージは取得済みのため再利用します: $pipedal_deb"
            return 0
        fi
    done
    return 1
}
if reuse_pipedal_package; then
    :
else
    pipedal_download="$install_tmp/$pipedal_filename"
    echo "PiPedal ARM64 パッケージを取得します。時間がかかる場合があります。"
    wget --tries=3 --timeout=30 --waitretry=3 -O "$pipedal_download" "$pipedal_url"
    if ! pipedal_package_is_valid "$pipedal_download"; then
        echo "取得したファイルが有効な PiPedal ARM64 パッケージではありません。" >&2
        exit 1
    fi
    install -m 0644 "$pipedal_download" "$pipedal_deb"
fi
sudo apt-get install -y "$pipedal_deb"

for uri in \
    'http://two-play.com/plugins/toob-cab-ir' \
    'http://two-play.com/plugins/toob-nam' \
    'http://two-play.com/plugins/toob-convolution-reverb-stereo' \
    'http://two-play.com/plugins/toob-freeverb' \
    'http://two-play.com/plugins/toob-noise-gate' \
    'http://two-play.com/plugins/toob-compressor' \
    'http://two-play.com/plugins/toob-chorus'; do
    if ! lv2ls | grep -Fxq "$uri"; then
        echo "必要な LV2 プラグインが見つかりません: $uri" >&2
        exit 1
    fi
done

sudo install -d -m 0755 "$lib_dir" "$share_dir"
mkdir -p "$config_dir" "$unit_dir"
asset_root=/var/lib/aif-pedalboard/assets
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" \
    "$asset_root/NeuralAmpModels" "$asset_root/CabIR" "$asset_root/ReverbImpulseFiles"
factory_cab_ir=/usr/lib/lv2/ToobAmp.lv2/impulseFiles/CabIR/'Modern UK 001.wav'
cab_ir_dir="$user_home/Carla/TooB Cab IR"
if [ -f "$factory_cab_ir" ]; then
    mkdir -p "$cab_ir_dir"
    if [ ! -e "$cab_ir_dir/Modern UK 001.wav" ] && [ ! -L "$cab_ir_dir/Modern UK 001.wav" ]; then
        ln -s "$factory_cab_ir" "$cab_ir_dir/Modern UK 001.wav"
    fi
fi
for name in board.py start.py display.py; do
    sudo install -m 0644 "$repo_dir/src/aif_pedalboard/$name" "$lib_dir/$name"
done
sudo install -m 0644 "$repo_dir/packaging/tools/aif-pedalboard-fx" "$lib_dir/fx.py"
sudo install -m 0644 "$repo_dir/packaging/carla/default-jack2.carxp" "$share_dir/default-jack2.carxp"
sudo install -m 0644 "$repo_dir/packaging/defaults/presets.json" "$share_dir/presets.json"
install -m 0644 "$repo_dir/packaging/carla/default-jack2.carxp" "$config_dir/default-jack2.carxp"
install -m 0644 "$repo_dir/packaging/defaults/presets.json" "$config_dir/presets.json"
install -m 0644 "$repo_dir/packaging/defaults/preload.json" "$config_dir/preload.json"

cc -O2 -Wall -Wextra "$repo_dir/src/aif_pedalboard/loop-dsp.c" -ljack -lm -o "$install_tmp/loop-dsp"
sudo install -m 0755 "$install_tmp/loop-dsp" "$lib_dir/loop-dsp"

python3 "$repo_dir/packaging/tools/aif-pedalboard-configure-audio-interface" \
    --output "$config_dir/audio-interface.env" --force
python3 "$lib_dir/board.py" init

for source in "$repo_dir"/packaging/systemd/user/*.service; do
    name=${source##*/}
    target="$unit_dir/$name"
    install -m 0644 "$source" "$target"
done

for name in \
    aif-pedalboard-display@.service \
    aif-pedalboard-display-settings@.path \
    aif-pedalboard-display-settings@.service; do
    python3 - "$repo_dir/packaging/systemd/system/$name" "$user_home" "$install_tmp/$name" <<'PY'
from pathlib import Path
import sys
source, home, destination = map(Path, sys.argv[1:])
destination.write_text(source.read_text().replace('%h', str(home)))
PY
    sudo install -m 0644 "$install_tmp/$name" "$display_unit_dir/$name"
done

user_manager_limit_dir="/etc/systemd/system/user@$(id -u).service.d"
sudo install -d -m 0755 "$user_manager_limit_dir"
sudo install -m 0644 "$repo_dir/packaging/systemd/system/aif-pedalboard-user-limits.conf" \
    "$user_manager_limit_dir/aif-pedalboard-limits.conf"

systemctl --user daemon-reload
sudo systemctl daemon-reload
systemctl --user enable aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-midi.service aif-pedalboard-loop-dsp.service
sudo systemctl enable "aif-pedalboard-display@$(id -un).service"
touch "$config_dir/display-settings.reload"
sudo systemctl enable --now "aif-pedalboard-display-settings@$(id -un).path"
if systemctl is-enabled --quiet pipedald.service || systemctl is-active --quiet pipedald.service; then
    sudo systemctl disable --now pipedald.service
fi

echo "コード・設定・unit を配置しました。設定は $config_dir/audio-interface.env にあります。"
echo "リアルタイム優先度とメモリロックの systemd 制限を設定しました。user manager への適用には再起動が必要です。"
echo "競合する音声サービス pipedald は停止・無効化しました。AIFPB サービスは次回ログインまたは起動時に開始します。"
