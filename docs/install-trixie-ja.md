# Raspberry Pi Imager で Raspberry Pi OS Trixie を選ぶ

## 対象と注意

対象は Raspberry Pi 4 Model B と Raspberry Pi OS Trixie 64-bit です。AIFPB の確認済み音声機器は Komplete Audio 6 Mk1 です。

## Raspberry Pi OS の準備

1. Raspberry Pi Imager を起動し、**デバイス**で Raspberry Pi 4 を選びます。
2. **OS** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)** を選びます。デスクトップが必要な場合は **Raspberry Pi OS (64-bit)** を選びます。どちらも Trixie ベースです。
3. **ストレージ**で書き込み先の SD カードを選びます。選択したカードの内容は消去されるため、容量とデバイスを確認します。
4. OS カスタマイズで hostname、ユーザ名とパスワード、ロケール、ネットワーク、SSH を設定します。hostname には `aifpb` のようなホスト名を入力します（`.local` は付けません）。Raspberry Pi Connect は任意で、AIFPB や SSH の利用に必要ありません。
5. 設定を保存して OS を書き込み、カードを Pi に挿入して起動します。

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

OverlayFS は、ルートファイルシステムへの書き込みを RAM 上の一時領域に受け、再起動または電源断で破棄する機能です。書き込みが多い用途で SD カードへの書き込みを減らし、動作中に行った設定変更や一時ファイルが次回起動へ持ち越されないようにできます。予期しない電源断後も、保護対象のルートファイルシステムは起動時の状態に戻ります。

ペダルボードに組み込み、使用後にシャットダウンコマンドを実行せず電源を切ることがある運用では、root ファイルシステムを保護するため OverlayFS の有効化を推奨します。OS や AIFPB のプログラムを通常起動時に書き換えず、電源断後も起動可能な状態を保ちやすくします。固定運用では Boot partition の書き込み保護も `raspi-config` で有効にできます。その場合、OverlayFS の切替にも `raspi-config` を使います。ただし、OverlayFS はバックアップではなく、SD カードや本体の故障を防ぐものでもありません。また、USB ストレージや SD カード上の永続データ領域へ書き込み中に電源を切った場合、そのデータの破損や直前の変更の消失は防げません。[Raspberry Pi 公式説明](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system)

### 選べる運用方法

SD カードの分割が必要なのは、SD カード上に OverlayFS の外へ永続データ領域を作る場合だけです。AIFPB は次の運用方法から選べます。

| 運用方法 | 保護と保存の動作 | 難易度 |
| --- | --- | --- |
| 標準（`install.sh` 実行直後） | OverlayFS なし。root と AIFPB の設定・アセットは通常どおり SD カードへ保存されます | 初級 |
| OverlayFS のみ有効 | root の変更は再起動後に破棄されます。プリセット変更や NAM / IR の追加は実行中にできますが、再起動後も残すことはできません | 初級 |
| OverlayFS ＋ USB ストレージ（ペダルボード運用に推奨） | root は保護され、USB に置いた AIFPB 設定・プリセット・NAM / IR は再起動後も残せます。マウントと AIFPB の保存先を設定します | 中級 |
| SD カードを分割して OverlayFS を有効化 | root は保護され、別パーティションに置いた AIFPB 設定・プリセット・NAM / IR は再起動後も残せます。初回起動前の設定とパーティション操作が必要です | 上級 |

ここで「保護」とは root ファイルシステムの変更が再起動後に残らないことを指します。Boot partition の書き込み保護は別設定です。OverlayFS のみを使う場合も、Boot partition の保護を `raspi-config` で個別に有効化できます。`aif-pedalboard-overlay-mode on/off` を使う場合は Boot partition を書き込み可能にしておく必要があります。

プリセットやモデルを変更せず、同じ構成で使う場合は OverlayFS のみでも運用できます。設定変更や追加した NAM / IR を再起動後も残す場合は、USB ストレージまたは SD カード上の別パーティションが必要です。永続領域への書き込み中は、可能な範囲で通常のシャットダウンを行ってください。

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

永続領域への書き込み中に電源が切れると、書き込み対象のファイルが壊れる可能性があります。そのため、プリセットは番号ごとの小さな JSON ファイルに分け、1件の破損が他のプリセットへ広がらないようにします。設定やプリセットの書き込みでは一時ファイルを完成させてから置き換え、読み込み時に形式と内容を検証します。各プリセットには永続領域上の直前の正常コピーを保持し、さらに保護領域にある初期プリセットを最後の復旧元として使います。初期プリセットはユーザーが保存した最新の変更を含まないため、重要な設定・プリセットは別媒体にも定期的にバックアップしてください。

既存の `~/.config/aif-pedalboard/board.json` は初回起動時に番号ごとのファイルへ移行し、移行先を検証した後に削除します。移行中に失敗した場合は元ファイルを残すため、再実行できます。破損したプリセットは直前のコピーから復元し、そのコピーも使えない場合は保護領域の初期プリセットへ戻します。永続ストレージや SD カード全体の故障まで防ぐものではありません。

### 有効化する前の準備

`install.sh` は OverlayFS を自動で有効にせず、SD カードのパーティションも変更しません。インストーラは SD カードから起動中に実行されるため、稼働中の root パーティションをオフラインで安全に縮小できません。また、どの容量を OS とデータ用に割り当てるかは、SD カードの容量と保存するモデル・IRによって異なります。

### 初回起動前に SD カードを分割する

Raspberry Pi Imager はパーティション編集 UI を持ちませんが、OS イメージを書き込んだ後、初回起動前に root の自動拡張を止めれば、Linux マシン上で先に分割できます。Trixie の初回 root 拡張は boot の `cmdline.txt` にある単独の `resize` 引数で開始されます。これを初回起動前に取り除くと、root パーティションの自動拡張を抑止できます。[Trixie の拡張処理](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early)と[削除して動作確認された例](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103)を参照してください。

1. Raspberry Pi Imager で Trixie Lite を書き込み、必要な Customisation を設定します。書き込み後、Pi で起動する前に boot ボリュームを確認します。`user-data` に hostname などの設定が書かれているか確認してください。値が見当たらない場合は、パーティション作業より先に Imager のカスタマイズ書き込みを解決します。
2. Mac では boot ボリューム内の `cmdline.txt` を開き、単独の `resize` という語だけを削除します。ファイルは一行のままにし、`root=...` など他の引数を変更しないでください。boot ボリュームの名前は環境により異なります。`resize` が見つからない場合は、他の引数を推測で変更せず中止してください。
3. SD カードを Linux マシンに接続し、[GParted](https://gparted.org/) を起動します。容量とデバイス名を確認して SD カードを選び、boot と root の各パーティションがマウントされていたらアンマウントします。
4. 小さな FAT boot パーティションは変更しません。大きな ext4 root パーティションを **Partition > Resize/Move** で必要な OS 容量まで拡張または縮小します。root に残す容量は OS、AIFPB、更新用の空きも含めて決めます。次に root の後ろに残る未割当領域から新しい ext4 パーティションを作り、`AIFPB_DATA` とラベルを付けます。root の開始位置は動かさないでください。
5. 変更を適用する前に対象が SD カードであることを再確認します。パーティション変更は起動不能やデータ損失につながる可能性があります。適用後に boot、root、data の3領域が表示されることを確認し、SD カードを安全に取り外します。[GParted の Resize/Move 手順](https://gparted.org/display-doc.php?lang=&name=help-manual)
6. SD カードを Pi に戻して初回起動します。Imager の設定が適用されたか、指定 hostname、ユーザー、ネットワーク、SSH を確認します。hostname が `raspberrypi` のまま、または設定が全く適用されていない場合は Imager / Trixie 初回設定の問題を切り分けます。Raspberry Pi Connect は不要です。`lsblk -f` で data パーティションの UUID を確認します。

   ```sh
   lsblk -f
   ```

7. Pi 上でマウント先を作り、`/etc/fstab` に新しい領域の UUID を使った行を追加します。`<UUID>` は `lsblk -f` に表示された値へ置き換えます。

   ```sh
   sudo mkdir -p /srv/aif-pedalboard
   sudoedit /etc/fstab
   ```

   次の1行を追加します。

   ```fstab
   UUID=<UUID>  /srv/aif-pedalboard  ext4  defaults  0  2
   ```

   保存後、マウントを確認します。

   ```sh
   sudo mount -a
   findmnt /srv/aif-pedalboard
   df -h /srv/aif-pedalboard
   ```

   マウントに失敗した場合は OverlayFS を有効にせず、`/etc/fstab` の UUID とファイルシステム種別を直します。`mount -a` が成功し、`findmnt` が新しいデータパーティションを示してから、AIFPB データをこの領域へ配置してください。

8. `install.sh` を実行して AIFPB を導入し、`~/.config/aif-pedalboard/` と `/var/lib/aif-pedalboard/assets/` のうち保持するデータを永続領域へコピーします。元の配置先から bind mount または symlink で接続し、ユーザーサービス起動前にマウントされることを確認します。アセットの保存先を変える場合は `audio-interface.env` の `AIFPB_ASSET_DIR` も合わせます。
9. OverlayFS を無効のまま再起動し、設定、プリセット、モデル、IR が読み書きできることを確認します。続けて OverlayFS を有効にした状態でも再起動し、データが残ることを確認します。
10. Raspberry Pi OS の設定を開き、`4 Performance Options > P2 Overlay File System` で Overlay File System を有効にします。ここでは root OverlayFS と Boot partition の書き込み保護を別々に選べます。`aif-pedalboard-overlay-mode on/off` を使う場合は Boot partition の書き込み保護を無効にします。保護を有効にする場合は、OverlayFS の切替にも `raspi-config` を使います。選択後に再起動します。

永続ストレージを構成しない簡易運用では、設定やアセットの変更を残す前に `aif-pedalboard-overlay-mode off` を実行して再起動し、変更後に OverlayFS を再び有効にしてください。

状態確認:

```sh
aif-pedalboard-overlay-mode status
```

`aif-pedalboard-overlay-mode on` / `off` は `/boot/firmware/cmdline.txt` の起動設定を変更します。Boot partition が書き込み保護されていると変更できません。このコマンドは Boot partition の保護設定自体は切り替えません。Boot partition を保護したまま運用する場合は `raspi-config` の `4 Performance Options > P2 Overlay File System` で root OverlayFS を切り替えます。保護を使わずこのコマンドで切り替える運用では、誤操作から起動ファイルを守る効果は得られません。Boot partition の保護は、ファームウェアや起動設定を更新するときに一時的に解除して、更新後に再び有効にできます。

コマンドの `on` / `off` は対話端末では再起動するか確認します。変更は再起動後に反映されます。パッケージやコードを更新するときは root OverlayFS を `off` にして再起動してから作業します。Boot partition を保護している場合、boot ファイルの更新前に `raspi-config` でも保護を解除してください。更新後、選んだ運用方法に従って保護設定を戻します。

OverlayFS が有効で永続領域への接続を設定していないときは、電源断の前でも RAM 上の変更は失われます。大切なプリセットやアセットは別途バックアップしてください。

## 参照

- Raspberry Pi Imager の設定と OS 書き込みは [Raspberry Pi Imager 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/imager.html) を参照してください。
- Raspberry Pi OS のエディションとアーキテクチャは [Raspberry Pi OS 公式ドキュメント](https://www.raspberrypi.com/documentation/computers/os.html) を参照してください。
- Carla のビルド手順と依存関係は [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md) を参照してください。
- JACK 開発パッケージは [Debian Trixie の libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev) を参照してください。
- LV2 と lilv のパッケージ情報は [lv2-dev](https://packages.debian.org/trixie/lv2-dev) と [lilv-utils](https://packages.debian.org/trixie/lilv-utils) を参照してください。
