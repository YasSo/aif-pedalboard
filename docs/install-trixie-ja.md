# Raspberry Pi Imager で Raspberry Pi OS Trixie を選ぶ

## 対象と注意

対象は Raspberry Pi 4 Model B と Raspberry Pi OS Trixie 64-bit です。AIFPB の確認済み音声機器は Komplete Audio 6 Mk1 です。

## Raspberry Pi OS の準備

1. Raspberry Pi Imager を起動し、**デバイス**で Raspberry Pi 4 を選びます。
2. **OS** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)** を選びます。デスクトップが必要な場合は **Raspberry Pi OS (64-bit)** を選びます。どちらも Trixie ベースです。
3. **ストレージ**で書き込み先の SD カードを選びます。選択したカードの内容は消去されるため、容量とデバイスを確認します。
4. OS カスタマイズで hostname、ユーザ名とパスワード、ロケール、ネットワーク、SSH を設定します。hostname には `aifpb` のようなホスト名を入力します（`.local` は付けません）。Raspberry Pi Connect は任意で、AIFPB や SSH の利用に必要ありません。
5. OverlayFS を使うとき、この SD カード上に永続データ用の別パーティションを作るか決めます。root ファイルシステムを保護しながら、AIFPB の設定やアセットを再起動後も残したい場合に限り必要です。この方法を選ぶ場合は、OS の書き込み後、Pi の初回起動前に[初回起動前に SD カードを分割する](overlayfs-ja.md#初回起動前に-sd-カードを分割する)の手順を行います。分割しない場合は標準構成で進めてください。永続データ用に USB ストレージを後から設定することもできます。
6. 設定を保存して OS を書き込み、カードを Pi に挿入して起動します。

Raspberry Pi OS の現行版は Trixie ベースです。Lite はデスクトップを含まないため、ヘッドレス運用向けです。AIFPB の本体 TUI は tty2 に表示し、起動時に自動で tty2 へ切り替えます。tty1 はログイン用に残します。Lite は CLI で起動するため追加設定は不要です。デスクトップ版を選んだ場合は、TUI を表示するため起動先を CLI に変更してください。`sudo raspi-config` を実行し、`1 System Options > S5 Boot > B1 Console Text console` を選んで再起動します。デスクトップ起動のままでは、TUI が本体画面に表示されないことがあります。キーボードで `Ctrl` + `Alt` + `F1` を押すと tty1 に切り替えてログインできます。[Raspberry Pi の起動設定](https://www.raspberrypi.com/documentation/computers/configuration.html#boot-to-console-or-desktop)

Imager の OS 一覧は更新されることがあるため、Trixie が表示されない場合は Raspberry Pi OS の最新版を選び、リリース情報を確認してください。

## AIFPB インストールに必要なもの

OS 起動後、ネットワークに接続して通常ユーザでリポジトリを取得します。`git` がまだない場合は先に導入します。

```sh
sudo apt-get update
sudo apt-get install -y git
git clone --branch main https://github.com/YasSo/aif-pedalboard.git
cd ~/aif-pedalboard
```

Komplete Audio 6 など、使用する USB オーディオ機器を接続してから統合インストーラを実行します。

```sh
sh install.sh
```

統合インストーラは Trixie と ARM64 を確認し、ALSA ツール、JACK とポート確認ツール、ALSA-to-JACK MIDI ブリッジ、PipeWire、WirePlumber、PulseAudioコマンドラインツール、BlueZ Bluetooth 操作ツール、Bluetooth 用 SPA、LV2 開発・検査ツールを導入します。Carla が未導入の場合は KXStudio リポジトリを追加し、候補を確認して Carla を導入します。PiPedal の公式 ARM64 リリース `.deb` は `~/.cache/aif-pedalboard/downloads/` に保存します。有効な同じ版がキャッシュ、ホーム直下、`Downloads/`、または従来の `/tmp` にあれば再利用し、なければ再取得します。PiPedal パッケージには ToobAmp LV2 プラグインが含まれます。

パッケージ導入中に jackd2 から「リアルタイム実行優先度を有効にしますか？」と聞かれたら **はい** を選びます。AIFPB は JACK をリアルタイムモードで起動します。この設定は `audio` グループにリアルタイム優先度とメモリロックを許可します。実行ユーザが `audio` グループに入っているか確認してください。

```sh
id -nG
```

`audio` が表示されない場合は追加して、再ログインまたは再起動します。

```sh
sudo usermod -aG audio "$USER"
```

この選択は後から `sudo dpkg-reconfigure jackd2` でも変更できます。[Debian JACK の説明](https://wiki.debian.org/JACK)も参照してください。

インストーラは、AIFPB を実行するアカウントの systemd user manager にリアルタイム優先度とメモリロックの上限（`LimitRTPRIO=95`、`LimitMEMLOCK=infinity`）も設定します。設定を user manager に反映するには、導入後に再起動してください。次のコマンドで確認できます。

```sh
systemctl --user show aif-pedalboard.service -p LimitRTPRIO -p LimitMEMLOCK
```

コードは `/usr/local/lib/aif-pedalboard/`、設定は通常 `~/.config/aif-pedalboard/` に配置されます。`/srv/aif-pedalboard` または `AIFPB_DATA_DIR` で指定した永続領域がマウント済みの場合、設定とアセットをそこへ置き、ユーザ設定パスをリンクします。既存の設定とアセットは永続領域上の同名ファイルを上書きせずにコピーします。接続中の ALSA 全二重カードを調べて `audio-interface.env` を生成し、複数候補では選択を求めます。初期 Carla プロジェクトと `Default` プリセットを配置し、関連サービスを有効にします。補助コマンドは `~/bin/` に配置されます。PiPedal の NAM / IR アップロード先を AIFPB と共有し、元のディレクトリはバックアップとして残します。AIFPB と音声デバイスが競合しないよう、PiPedal の `pipedald.service` は停止・無効化されます。

## オーディオ設定とプラグイン

設定を確認します。次のアセットパスは永続データ領域を使わない場合の既定値です。`/srv/aif-pedalboard` をマウントしている場合は、その配下のパスになります。

```sh
cat ~/.config/aif-pedalboard/audio-interface.env
cat /proc/asound/cards
```

Komplete Audio 6 Mk1 のカード ID が `K6` の場合、例の値を使えます。

```ini
AIFPB_ALSA_DEVICE=hw:K6
AIFPB_ALSA_CARD_ID=K6
AIFPB_SAMPLE_RATE=48000
AIFPB_BUFFER_SIZE=256
AIFPB_PERIODS=3
AIFPB_RT_PRIORITY=80
AIFPB_ASSET_DIR=/var/lib/aif-pedalboard/assets
```

`K6` は ALSA の実カード ID です。現行インストーラは接続中の全二重カードを検出して値を作成しますが、ホットスワップやチャンネル数・ループ割り当ての設定には対応していません。導入後に AIF を交換する場合は[オーディオ機器と全体設定](audio-configuration-ja.md)の手順を参照してください。

PiPedal パッケージに含まれる ToobAmp LV2 プラグインをインストーラが URI で確認します。既定プロジェクトが使う `Modern UK 001.wav` は ToobAmp 付属の Cab IR から参照できるようにします。NAM モデル本体は AIFPB に同梱しません。インストーラは PiPedal の `NeuralAmpModels`、`CabIR`、`ReverbImpulseFiles` のアップロード先を AIFPB と共有するため、NAM と IR は両方のアプリから利用できます。永続データ領域をマウントしていない場合は `/var/lib/aif-pedalboard/assets/` に保存し、`/srv/aif-pedalboard` がマウント済みの場合は `/srv/aif-pedalboard/assets/` と設定ディレクトリを永続領域に配置します。別の USB またはデータ領域を使う場合は、`AIFPB_DATA_DIR=/path/to/mount sh install.sh` のように実行してください。OverlayFS 有効時は OverlayFS を無効にしてから AIFPB を導入・更新してください。永続マウントがない場合、OverlayFS 有効中に追加・変更したファイルは再起動後に残りません。LV2 プラグイン本体はシステムパッケージとして導入され、共有アセット領域には含まれません。Carla プロジェクトでは `ZynAlienWah` 内蔵プラグインを使います。

## サービスと Web UI の確認

インストーラは、SSH や本体コンソールへのログインがなくても AIFPB のユーザーサービスが起動するよう、インストールユーザーの linger を有効にします。既存環境では一度 `sudo loginctl enable-linger "$(id -un)"` を実行してから再起動してください。`loginctl show-user "$(id -un)" -p Linger` の結果が `Linger=yes` なら有効です。

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Web UI は `http://<Pi の hostname>.local:8080/` または Pi の IP アドレスで開きます。ブラウザ端末と Pi が同じ LAN に接続されている必要があります。PiPedal の Web UI は `http://<Pi の hostname>.local/` で確認できます。

Web UI の操作は [Web UI 操作マニュアル](web-ui-ja.md) を参照してください。

## OverlayFS

OverlayFS は予期しない電源断後に root ファイルシステムを起動時の状態へ戻しやすくしますが、root 上にだけ保存した設定やアセットの変更は再起動後に残りません。運用方法と保存先は[OverlayFS の運用・保存領域ガイド](overlayfs-ja.md)を参照してください。同じ SD カード上に永続データ用パーティションを作る場合は、Pi の初回起動前に[分割手順](overlayfs-ja.md#初回起動前に-sd-カードを分割する)を完了してください。

## 参照

- Raspberry Pi Imager の設定と OS 書き込みは [Raspberry Pi Imager 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/imager.html) を参照してください。
- Raspberry Pi OS のエディションとアーキテクチャは [Raspberry Pi OS 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/os.html) を参照してください。
- Carla のビルド手順と依存関係は [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md) を参照してください。
- JACK 開発パッケージは [Debian Trixie の libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev) を参照してください。
- LV2 と lilv のパッケージ情報は [lv2-dev](https://packages.debian.org/trixie/lv2-dev) と [lilv-utils](https://packages.debian.org/trixie/lilv-utils) を参照してください。
