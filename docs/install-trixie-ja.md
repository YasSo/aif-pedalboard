# Raspberry Pi Imager で Raspberry Pi OS Trixie を選ぶ

## 対象と注意

対象は Raspberry Pi 4 Model B と Raspberry Pi OS Trixie 64-bit です。AIFPB の確認済み音声機器は Komplete Audio 6 Mk1 です。

## Raspberry Pi OS の準備

1. Raspberry Pi Imager を起動し、**デバイス**で Raspberry Pi 4 を選びます。
2. **OS** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)** を選びます。デスクトップが必要な場合は **Raspberry Pi OS (64-bit)** を選びます。どちらも Trixie ベースです。
3. **ストレージ**で書き込み先の SD カードを選びます。選択したカードの内容は消去されるため、容量とデバイスを確認します。
4. OS カスタマイズで hostname、ユーザ名とパスワード、ロケール、ネットワーク、SSH を設定します。クリーン導入試験では hostname を `aifpb-test` にします。
5. 設定を保存して OS を書き込み、カードを Pi に挿入して起動します。

Raspberry Pi OS の現行版は Trixie ベースです。Lite はデスクトップを含まないため、ヘッドレス運用向けです。AIFPB の本体 TUI は tty1 に表示します。Lite は CLI で起動するため追加設定は不要です。デスクトップ版を選んだ場合は、TUI を表示するため起動先を CLI に変更してください。`sudo raspi-config` を実行し、`1 System Options > S5 Boot > B1 Console Text console` を選んで再起動します。デスクトップ起動のままでは、TUI が本体画面に表示されないことがあります。[Raspberry Pi の起動設定](https://www.raspberrypi.com/documentation/computers/configuration.html#boot-to-console-or-desktop)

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

統合インストーラは Trixie と ARM64 を確認し、ALSA ツール、JACK とポート確認ツール、PipeWire、WirePlumber、Bluetooth 用 SPA、LV2 開発・検査ツールを導入します。Carla が未導入の場合は KXStudio リポジトリを追加し、候補を確認して Carla を導入します。PiPedal の公式 ARM64 リリース `.deb` は `/tmp` に保存してインストールします。同じ版の有効なパッケージが `/tmp` に残っていれば再利用し、なければ再取得します。PiPedal パッケージには ToobAmp LV2 プラグインが含まれます。

パッケージ導入中に jackd2 から「リアルタイム実行優先度を有効にしますか？」と聞かれたら **はい** を選びます。AIFPB は JACK をリアルタイムモードで起動します。この設定は `audio` グループにリアルタイム優先度とメモリロックを許可します。実行ユーザが `audio` グループに入っているか確認してください。

```sh
id -nG
```

`audio` が表示されない場合は追加して、再ログインまたは再起動します。

```sh
sudo usermod -aG audio "$USER"
```

この選択は後から `sudo dpkg-reconfigure jackd2` でも変更できます。[Debian JACK の説明](https://wiki.debian.org/JACK)も参照してください。

コードは `/usr/local/lib/aif-pedalboard/`、設定は `~/.config/aif-pedalboard/` に配置されます。接続中の ALSA 全二重カードを調べて `audio-interface.env` を生成し、複数候補では選択を求めます。初期 Carla プロジェクトと `Default` プリセットを配置し、関連サービスを有効にします。補助コマンドは `~/bin/` に配置されます。PiPedal の `pipedald.service` は AIFPB と音声デバイスが競合しないよう停止・無効化されます。既存の AIFPB 設定や同名コマンドは置き換わるため、必要なデータは事前に保存してください。

## オーディオ設定とプラグイン

設定を確認します。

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

`K6` は ALSA の実カード ID です。別機器では `/proc/asound/cards` に表示される ID に合わせて `AIFPB_ALSA_DEVICE` と `AIFPB_ALSA_CARD_ID` を変更します。

PiPedal パッケージに含まれる ToobAmp LV2 プラグインをインストーラが URI で確認します。既定プロジェクトが使う `Modern UK 001.wav` は ToobAmp 付属の Cab IR から参照できるようにします。NAM モデル本体はインストーラに含まれません。使用する `.nam` ファイルを `/var/lib/aif-pedalboard/assets/NeuralAmpModels/` に置き、Web UI のプリセット設定で選択してください。追加の Cab IR と Reverb IR はそれぞれ `/var/lib/aif-pedalboard/assets/CabIR/`、`/var/lib/aif-pedalboard/assets/ReverbImpulseFiles/` に配置できます。

## サービスと Web UI の確認

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Web UI は `http://<Pi の hostname>.local:8080/` または Pi の IP アドレスで開きます。ブラウザ端末と Pi が同じ LAN に接続されている必要があります。PiPedal の Web UI は `http://<Pi の hostname>.local/` で確認できます。Wi-Fi AP モードは将来の機能で、この手順では設定されません。

Web UI の操作は [Web UI 操作マニュアル](web-ui-ja.md) を参照してください。

本体ディスプレイのTUIで `q` を押すと表示プログラムが終了し、画面が空白になります。SSHから再表示するには次を実行します。

```sh
sudo systemctl start "aif-pedalboard-display@$(id -un).service"
```

ログイン端末に戻す場合は `sudo systemctl start getty@tty1.service` を実行します。音声とWeb UIのサービスは終了しません。

## OverlayFS

`install.sh` は OverlayFS を設定しません。音声入出力、Web UI、MIDI、Bluetooth の確認後に、必要なら Raspberry Pi OS の設定ツールで有効にします。

```sh
sudo raspi-config
```

`4 Performance Options > P2 Overlay File System` を選び、Overlay File System を有効にします。Boot partition の書き込み保護は無効のままにしてください。`aif-pedalboard-overlay-mode` が起動設定を変更するために必要です。変更後、再起動します。[Raspberry Pi 公式 Overlay File System 手順](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system)

状態は次のコマンドで確認できます。

```sh
aif-pedalboard-overlay-mode status
```

このコマンドの `on` / `off` は起動設定を変更し、再起動するか確認します。パッケージやコードを更新するときは `off` にして再起動してから作業し、作業後に `on` に戻します。

OverlayFS 有効時は、ルートファイルシステムへの変更が再起動で消えます。AIFPB の設定 (`~/.config/aif-pedalboard/`) やアセット (`/var/lib/aif-pedalboard/assets/`) も現在はルートファイルシステム上にあるため、OverlayFS 有効後に加えた変更や保存したファイルは再起動後に残りません。これらを継続して編集・追加する場合は、別の永続ストレージへの配置設定が必要です。現時点ではその設定はインストーラに含まれません。

## いまの制約

- Carla の KXStudio APT リポジトリ導入と `ZynAlienWah` の提供状況は実機の ARM64 Trixie でまだ検証していません。
- PiPedal の公式 ARM64 リリース API から `.deb` を選ぶ処理は実機でまだ検証していません。
- プロジェクトが参照する LV2 プラグインを導入後に URI で検査します。必要なプラグインが見つからない場合、インストーラは unit を有効化する前に停止します。
- 起動時には USB オーディオ機器が接続され、設定した ID で ALSA に表示されている必要があります。

## 参照

- Raspberry Pi Imager の設定と OS 書き込みは [Raspberry Pi Imager 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/imager.html) を参照してください。
- Raspberry Pi OS のエディションとアーキテクチャは [Raspberry Pi OS 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/os.html) を参照してください。
- Carla のビルド手順と依存関係は [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md) を参照してください。
- JACK 開発パッケージは [Debian Trixie の libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev) を参照してください。
- LV2 と lilv のパッケージ情報は [lv2-dev](https://packages.debian.org/trixie/lv2-dev) と [lilv-utils](https://packages.debian.org/trixie/lilv-utils) を参照してください。
