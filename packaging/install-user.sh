#!/bin/sh
set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
user_home=${HOME:?HOME must be set}
lib_dir=/usr/local/lib/aif-pedalboard
share_dir=/usr/local/share/aif-pedalboard
user_config_dir="$user_home/.config/aif-pedalboard"
config_dir="$user_config_dir"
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

if [ "$(findmnt -n -o FSTYPE / 2>/dev/null || true)" = overlay ]; then
    echo "root OverlayFS が有効です。OverlayFS を無効にして再起動してからインストーラを実行してください。" >&2
    exit 1
fi

# A mounted data partition makes settings and audio assets persistent. Set
# AIFPB_DATA_DIR to use a different mounted USB or data filesystem.
data_root=${AIFPB_DATA_DIR:-}
if [ -z "$data_root" ] && mountpoint -q /srv/aif-pedalboard; then
    data_root=/srv/aif-pedalboard
fi
if [ -n "$data_root" ]; then
    data_root=$(realpath -m "$data_root")
    if ! mountpoint -q "$data_root"; then
        echo "永続データ領域がマウントされていません: $data_root" >&2
        exit 1
    fi
    config_dir="$data_root/config"
    asset_root="$data_root/assets"
else
    asset_root=/var/lib/aif-pedalboard/assets
fi

sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    ca-certificates gpgv wget curl git build-essential pkg-config python3 python3-pyqt5.qtsvg python3-rdflib \
    pyqt5-dev-tools libmagic-dev liblo-dev libasound2-dev libpulse-dev \
    libx11-dev libxcursor-dev libxext-dev qtbase5-dev libfluidsynth-dev \
    alsa-utils kbd jackd2 jack-example-tools a2jmidid libjack-jackd2-dev liblilv-0-0 lilv-utils lv2-dev \
    pipewire pipewire-pulse wireplumber pulseaudio-utils libspa-0.2-bluetooth bluez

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
if systemctl is-enabled --quiet pipedald.service || systemctl is-active --quiet pipedald.service; then
    sudo systemctl disable --now pipedald.service
fi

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
mkdir -p "$unit_dir"
if [ "$config_dir" != "$user_config_dir" ]; then
    mkdir -p "$(dirname "$user_config_dir")"
    sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" "$config_dir"
    if [ -L "$user_config_dir" ]; then
        current_config=$(realpath -m "$user_config_dir")
        if [ "$current_config" != "$config_dir" ]; then
            echo "既存の設定リンクが別の場所を指しています: $user_config_dir -> $current_config" >&2
            exit 1
        fi
    elif [ -d "$user_config_dir" ]; then
        sudo cp -an "$user_config_dir/." "$config_dir/"
        backup="$user_config_dir.rootfs-backup"
        if [ -e "$backup" ] || [ -L "$backup" ]; then
            echo "設定の退避先がすでにあります。内容を確認してください: $backup" >&2
            exit 1
        fi
        mv "$user_config_dir" "$backup"
        ln -s "$config_dir" "$user_config_dir"
    else
        ln -s "$config_dir" "$user_config_dir"
    fi
    sudo chown -R "$(id -un):$(id -gn)" "$config_dir"
fi
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" \
    "$asset_root/NeuralAmpModels" "$asset_root/CabIR" "$asset_root/ReverbImpulseFiles"

# Preserve assets from an earlier AIFPB install when switching to a mounted
# persistent data directory. cp -n leaves any destination file untouched.
default_asset_root=/var/lib/aif-pedalboard/assets
if [ "$asset_root" != "$default_asset_root" ] && [ -d "$default_asset_root" ]; then
    sudo cp -an "$default_asset_root/." "$asset_root/"
fi

# Share the same upload folders with PiPedal. Existing PiPedal uploads are
# copied first, and the original directory is retained as a root-filesystem
# backup before the shared-path symlink is installed.
pipedal_upload_root=/var/pipedal/audio_uploads
pipedal_group_added=0
if [ ! -d "$pipedal_upload_root" ]; then
    echo "PiPedal のアセット保存先が見つかりません: $pipedal_upload_root" >&2
    exit 1
fi
if [ -d "$pipedal_upload_root" ]; then
    for asset_name in NeuralAmpModels CabIR ReverbImpulseFiles; do
        source_dir="$pipedal_upload_root/$asset_name"
        shared_dir="$asset_root/$asset_name"
        if [ -L "$source_dir" ]; then
            current_target=$(realpath -m "$source_dir")
            expected_target=$(realpath -m "$shared_dir")
            if [ "$current_target" != "$expected_target" ]; then
                echo "PiPedal アセットのリンク先が共有先と異なります: $source_dir -> $current_target" >&2
                exit 1
            fi
        elif [ -d "$source_dir" ]; then
            sudo cp -an "$source_dir/." "$shared_dir/"
            backup="$source_dir.aif-pedalboard-backup"
            if [ -e "$backup" ] || [ -L "$backup" ]; then
                echo "PiPedal アセットの退避先がすでにあります。内容を確認してください: $backup" >&2
                exit 1
            fi
            sudo mv "$source_dir" "$backup"
            sudo ln -s "$shared_dir" "$source_dir"
        else
            sudo ln -s "$shared_dir" "$source_dir"
        fi
    done

    pipedal_group=$(stat -c %G "$pipedal_upload_root" 2>/dev/null || true)
    if [ -n "$pipedal_group" ] && getent group "$pipedal_group" >/dev/null 2>&1; then
        sudo chgrp -R "$pipedal_group" "$asset_root"
        sudo chmod -R g+rwX "$asset_root"
        sudo find "$asset_root" -type d -exec chmod g+s {} +
        if ! id -nG "$(id -un)" | tr ' ' '\n' | grep -Fxq "$pipedal_group"; then
            sudo usermod -a -G "$pipedal_group" "$(id -un)"
            pipedal_group_added=1
        fi
    fi
fi
factory_cab_ir=/usr/lib/lv2/ToobAmp.lv2/impulseFiles/CabIR/'Modern UK 001.wav'
cab_ir_dir="$user_home/Carla/TooB Cab IR"
if [ -f "$factory_cab_ir" ]; then
    mkdir -p "$cab_ir_dir"
    if [ ! -e "$cab_ir_dir/Modern UK 001.wav" ] && [ ! -L "$cab_ir_dir/Modern UK 001.wav" ]; then
        ln -s "$factory_cab_ir" "$cab_ir_dir/Modern UK 001.wav"
    fi
fi
for name in board.py board_graph.py start.py display.py bluetooth_control.py; do
    sudo install -m 0644 "$repo_dir/src/aif_pedalboard/$name" "$lib_dir/$name"
done
sudo install -d -m 0755 /etc/wireplumber/wireplumber.conf.d
sudo install -m 0644 "$repo_dir/packaging/wireplumber/50-aifpb-bluetooth.conf" \
    /etc/wireplumber/wireplumber.conf.d/50-aifpb-bluetooth.conf
sudo install -m 0644 "$repo_dir/packaging/tools/aif-pedalboard-fx" "$lib_dir/fx.py"
sudo install -m 0644 "$repo_dir/packaging/carla/default-jack2.carxp" "$share_dir/default-jack2.carxp"
sudo install -m 0644 "$repo_dir/packaging/defaults/presets.json" "$share_dir/presets.json"
if [ ! -e "$config_dir/default-jack2.carxp" ]; then
    install -m 0644 "$repo_dir/packaging/carla/default-jack2.carxp" "$config_dir/default-jack2.carxp"
fi
if [ ! -e "$config_dir/presets.json" ]; then
    install -m 0644 "$repo_dir/packaging/defaults/presets.json" "$config_dir/presets.json"
fi
if [ ! -e "$config_dir/preload.json" ]; then
    install -m 0644 "$repo_dir/packaging/defaults/preload.json" "$config_dir/preload.json"
fi

cc -O2 -Wall -Wextra "$repo_dir/src/aif_pedalboard/loop-dsp.c" -ljack -lm -o "$install_tmp/loop-dsp"
sudo install -m 0755 "$install_tmp/loop-dsp" "$lib_dir/loop-dsp"

python3 "$repo_dir/packaging/tools/aif-pedalboard-configure-audio-interface" \
    --output "$config_dir/audio-interface.env" --asset-dir "$asset_root" --force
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
sudo loginctl enable-linger "$(id -un)"
systemctl --user enable aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-midi.service aif-pedalboard-midi-bridge.service aif-pedalboard-loop-dsp.service aif-pedalboard-bluetooth-agent.service
systemctl --user enable --now aif-pedalboard-bluetooth-agent.service
sudo systemctl enable "aif-pedalboard-display@$(id -un).service"
touch "$config_dir/display-settings.reload"
sudo systemctl enable --now "aif-pedalboard-display-settings@$(id -un).path"
echo "コード・設定・unit を配置しました。設定は $config_dir/audio-interface.env にあります。"
if [ -n "$data_root" ]; then
    echo "AIFPB の設定と共有 NAM / IR は永続領域に配置しました: $data_root"
else
    echo "AIFPB の設定と共有 NAM / IR は root ファイルシステムに配置しました。OverlayFS 有効時は変更が再起動後に残りません。"
fi
if [ "$pipedal_group_added" -eq 1 ]; then
    echo "PiPedal の共有アセット権限を反映するため、再起動後に両アプリから読み書きしてください。"
fi
echo "リアルタイム優先度とメモリロックの systemd 制限を設定しました。user manager への適用には再起動が必要です。"
echo "競合する音声サービス pipedald は停止・無効化しました。AIFPB サービスは次回ログインまたは起動時に開始します。"
