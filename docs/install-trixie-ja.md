# Raspberry Pi Imager で Raspberry Pi OS Trixie を選ぶ

## 対象と注意

対象は Raspberry Pi 4 Model B と Raspberry Pi OS Trixie 64-bit です。AIFPB の確認済み音声機器は Komplete Audio 6 Mk1 です。

## Raspberry Pi OS の準備

1. Raspberry Pi Imager を起動し、**デバイス**で Raspberry Pi 4 を選びます。
2. **OS** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)** を選びます。デスクトップが必要な場合は **Raspberry Pi OS (64-bit)** を選びます。どちらも Trixie ベースです。
3. **ストレージ**で書き込み先の SD カードを選びます。選択したカードの内容は消去されるため、容量とデバイスを確認します。
4. OS カスタマイズで hostname、ユーザ名とパスワード、ロケール、ネットワーク、SSH を設定します。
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

統合インストーラは Trixie と ARM64 を確認し、ALSA ツール、JACK とポート確認ツール、PipeWire、WirePlumber、Bluetooth 用 SPA、LV2 開発・検査ツールを導入します。Carla が未導入の場合は KXStudio リポジトリを追加し、候補を確認して Carla を導入します。PiPedal の公式 ARM64 リリース `.deb` は `~/.cache/aif-pedalboard/downloads/` に保存します。有効な同じ版がキャッシュ、ホーム直下、`Downloads/`、または従来の `/tmp` にあれば再利用し、なければ再取得します。PiPedal パッケージには ToobAmp LV2 プラグインが含まれます。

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

`K6` は ALSA の実カード ID です。現行インストーラは接続中の全二重カードを検出して値を作成しますが、ホットスワップやチャンネル数・ループ割り当ての設定には対応していません。導入後に AIF を交換する場合は[オーディオ機器と全体設定](audio-configuration-ja.md)の手順を参照してください。

PiPedal パッケージに含まれる ToobAmp LV2 プラグインをインストーラが URI で確認します。既定プロジェクトが使う `Modern UK 001.wav` は ToobAmp 付属の Cab IR から参照できるようにします。NAM モデル本体はインストーラに含まれません。使用する `.nam` ファイルを `/var/lib/aif-pedalboard/assets/NeuralAmpModels/` に置き、Web UI のプリセット設定で選択してください。追加の Cab IR と Reverb IR はそれぞれ `/var/lib/aif-pedalboard/assets/CabIR/`、`/var/lib/aif-pedalboard/assets/ReverbImpulseFiles/` に配置できます。

## サービスと Web UI の確認

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Web UI は `http://<Pi の hostname>.local:8080/` または Pi の IP アドレスで開きます。ブラウザ端末と Pi が同じ LAN に接続されている必要があります。PiPedal の Web UI は `http://<Pi の hostname>.local/` で確認できます。

Web UI の操作は [Web UI 操作マニュアル](web-ui-ja.md) を参照してください。

## OverlayFS

OverlayFS は、ルートファイルシステムへの書き込みを RAM 上の一時領域に受け、再起動または電源断で破棄する機能です。書き込みが多い用途で SD カードへの書き込みを減らし、動作中に行った設定変更や一時ファイルが次回起動へ持ち越されないようにできます。予期しない電源断後も、保護対象のルートファイルシステムは起動時の状態に戻ります。ただし、OverlayFS はバックアップではなく、SD カードや本体の故障からデータを守る機能でもありません。[Raspberry Pi 公式説明](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system)

### 保護領域と永続ストレージ

保護領域は OverlayFS の対象になるルートファイルシステムです。標準設定では `/` 以下が対象ですが、別のファイルシステムとしてマウントされた領域はそのマウント先のストレージに従います。`/boot/firmware` は別の Boot partition で、ルートの OverlayFS とは別に書き込み保護を設定します。

永続ストレージとは、再起動しても書き込み内容が残る保存領域です。OverlayFS の RAM 側ではなく、書き込み可能な別パーティション、USB ストレージ、ネットワークストレージなどに置きます。

このリポジトリの標準配置は次の通りです。

| AIFPB の内容 | 配置先 | 標準 OverlayFS 有効時 |
| --- | --- | --- |
| アプリケーションコード、DSP 実行ファイル | `/usr/local/lib/aif-pedalboard/` | 保護対象。更新は `off` にして再起動後に行う |
| 共有 Carla テンプレート | `/usr/local/share/aif-pedalboard/` | 保護対象 |
| ユーザー設定、Carla プロジェクト、プリセット | `~/.config/aif-pedalboard/` | 保護対象。OverlayFS 有効中の変更は再起動で消える |
| NAM、追加 Cab IR、Reverb IR | `/var/lib/aif-pedalboard/assets/` | 保護対象。OverlayFS 有効中に追加したファイルは再起動で消える |
| 補助コマンド | `~/bin/` | 保護対象 |
| OS / systemd 設定 | `/etc/` などルート内 | 保護対象 |
| 起動ファイル | `/boot/firmware/` | 別設定。Boot partition の書き込み保護を有効にすると変更できない |

現在の既定構成には、AIFPB の設定や音声アセット用の永続ストレージはありません。したがって、OverlayFS を有効にするだけでは NAM、IR、プリセットなどを永続化できません。

### 有効化する前の準備

`install.sh` は OverlayFS を自動で有効にしません。インストール直後に有効化すると、設定・アセットを追加しても再起動で消えるためです。また、どのパーティションや外部ストレージを永続領域にするかは、SD カード構成とユーザーの保存要件によって異なります。インストーラが保存先を決めて移動すると、既存データを隠したり、容量不足や起動時のマウント失敗を招く可能性があります。

永続ストレージを使わない場合は、OverlayFS を有効化しないでください。利用する場合は、次の順に作業します。

1. OverlayFS を無効のまま `install.sh` を実行し、音声、Web UI、MIDI、Bluetooth、TUI を確認します。
2. 永続化するデータ用の書き込み可能な別パーティションまたは外部ストレージを用意し、起動時に安定してマウントされるよう `/etc/fstab` に UUID 等で設定します。実際のデバイス名と UUID は環境ごとに異なります。
3. `~/.config/aif-pedalboard/` と `/var/lib/aif-pedalboard/assets/` のうち残したいデータを永続領域へコピーし、元の配置先からその保存先へ bind mount または symlink で接続します。AIFPB のユーザーサービスが始まる前にマウントされることを確認します。アセットの保存先を変える場合は `audio-interface.env` の `AIFPB_ASSET_DIR` も合わせます。
4. OverlayFS を有効にせず再起動し、設定、プリセット、モデル、IR が読み書きできることを確認します。続けて OverlayFS を有効にした状態でも再起動し、データが残ることを確認します。
5. Raspberry Pi OS の設定を開き、`4 Performance Options > P2 Overlay File System` で Overlay File System を有効にします。Boot partition の書き込み保護は無効のままにしておきます。選択後に再起動します。

永続ストレージを構成しない簡易運用では、設定やアセットの変更を残す前に `aif-pedalboard-overlay-mode off` を実行して再起動し、変更後に OverlayFS を再び有効にしてください。

状態確認:

```sh
aif-pedalboard-overlay-mode status
```

`aif-pedalboard-overlay-mode on` / `off` は起動設定を変更し、対話端末では再起動するか確認します。変更は再起動後に反映されます。パッケージやコードを更新するときは `off` にして再起動してから作業し、作業後に `on` に戻します。

OverlayFS が有効で永続領域への接続を設定していないときは、電源断の前でも RAM 上の変更は失われます。大切なプリセットやアセットは別途バックアップしてください。

## 参照

- Raspberry Pi Imager の設定と OS 書き込みは [Raspberry Pi Imager 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/imager.html) を参照してください。
- Raspberry Pi OS のエディションとアーキテクチャは [Raspberry Pi OS 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/os.html) を参照してください。
- Carla のビルド手順と依存関係は [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md) を参照してください。
- JACK 開発パッケージは [Debian Trixie の libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev) を参照してください。
- LV2 と lilv のパッケージ情報は [lv2-dev](https://packages.debian.org/trixie/lv2-dev) と [lilv-utils](https://packages.debian.org/trixie/lilv-utils) を参照してください。
