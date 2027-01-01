# OverlayFS の運用と保存領域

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

インストーラは、実行時に `/srv/aif-pedalboard` がマウントされていれば永続領域として使います。別の USB またはデータファイルシステムを使う場合は `AIFPB_DATA_DIR` でマウント先を指定します。永続領域がマウントされていなければ、通常の root ファイルシステム上のパスを使います。

このリポジトリの標準配置は次の通りです。

| AIFPB の内容 | 配置先 | 標準 OverlayFS 有効時 |
| --- | --- | --- |
| アプリケーションコード、DSP 実行ファイル | `/usr/local/lib/aif-pedalboard/` | 保護対象。更新は `off` にして再起動後に行う |
| 共有 Carla テンプレート | `/usr/local/share/aif-pedalboard/` | 保護対象 |
| ユーザー設定、Carla プロジェクト、プリセット | `~/.config/aif-pedalboard/`（永続領域設定時は `<mount>/config/`） | 永続領域なしでは保護対象。マウント済み領域に置いた場合は永続 |
| NAM、追加 Cab IR、Reverb IR | `/var/lib/aif-pedalboard/assets/`（永続領域設定時は `<mount>/assets/`） | 永続領域なしでは保護対象。マウント済み領域に置いた場合は永続 |
| 補助コマンド | `~/bin/` | 保護対象 |
| OS / systemd 設定 | `/etc/` などルート内 | 保護対象 |
| 起動ファイル | `/boot/firmware/` | 別設定。Boot partition の書き込み保護を有効にすると変更できない |

永続領域をマウントしない場合、AIFPB の設定と音声アセットは root ファイルシステムに保存されます。OverlayFS 有効中の変更は再起動後に残りません。

### PiPedal と NAM / IR を共有する

インストーラは `NeuralAmpModels`、`CabIR`、`ReverbImpulseFiles` を AIFPB と PiPedal で共有します。PiPedal の `/var/pipedal/audio_uploads/` 以下にある該当パスを AIFPB のアセット先へリンクします。既存の PiPedal ファイルは共有先へコピーし、元のディレクトリは `.aif-pedalboard-backup` を付けて残します。PiPedal のアップロード用グループがあれば AIFPB 実行ユーザーを追加し、両方のアプリから読み書きできるようにします。新しいグループ設定を反映するため、導入後に再起動してください。

OverlayFS を無効にし、データ領域をマウントしない場合、共有ファイルは root ファイルシステムに保存され、通常の再起動後も残ります。OverlayFS 有効でデータ領域がない場合、実行中に追加した変更は再起動後に破棄されます。永続化する場合は、インストール前に書き込み可能な USB またはデータパーティションをマウントしてください。既定のマウント先は `/srv/aif-pedalboard` です。別のマウント先では `AIFPB_DATA_DIR=/path/to/mount sh install.sh` を実行します。インストーラは設定と共有アセットをマウント先に置き、両アプリを同じアセットへ接続します。

LV2 プラグイン本体は共有アセット領域には置きません。プラグインのパッケージ導入・更新は OverlayFS を無効にして行います。Carla プロジェクトや AIFPB のプリセット設定は、AIFPB 設定ディレクトリを永続領域にした場合に保存されます。

永続領域への書き込み中に電源が切れると、書き込み対象のファイルが壊れる可能性があります。そのため、プリセットは番号ごとの小さな JSON ファイルに分け、1件の破損が他のプリセットへ広がらないようにします。設定やプリセットの書き込みでは一時ファイルを完成させてから置き換え、読み込み時に形式と内容を検証します。各プリセットには永続領域上の直前の正常コピーを保持し、さらに保護領域にある初期プリセットを最後の復旧元として使います。初期プリセットはユーザーが保存した最新の変更を含まないため、重要な設定・プリセットは別媒体にも定期的にバックアップしてください。

既存の `~/.config/aif-pedalboard/board.json` は初回起動時に番号ごとのファイルへ移行し、移行先を検証した後に削除します。移行中に失敗した場合は元ファイルを残すため、再実行できます。破損したプリセットは直前のコピーから復元し、そのコピーも使えない場合は保護領域の初期プリセットへ戻します。永続ストレージや SD カード全体の故障まで防ぐものではありません。

### 有効化する前の準備

`install.sh` は OverlayFS を自動で有効にせず、SD カードのパーティションも変更しません。インストーラは SD カードから起動中に実行されるため、稼働中の root パーティションをオフラインで安全に縮小できません。また、どの容量を OS とデータ用に割り当てるかは、SD カードの容量と保存するモデル・IRによって異なります。

### 初回起動前に SD カードを分割する

Raspberry Pi Imager はパーティション編集 UI を持ちませんが、OS イメージを書き込んだ後、初回起動前に root の自動拡張を止めれば、Linux マシン上で先に分割できます。Trixie の初回 root 拡張は boot の `cmdline.txt` にある単独の `resize` 引数で開始されます。これを初回起動前に取り除くと、root パーティションの自動拡張を抑止できます。[Trixie の拡張処理](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early)と[削除して動作確認された例](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103)を参照してください。

1. Raspberry Pi Imager で Trixie Lite を書き込み、必要な Customisation を設定します。Pi ではまだ起動しないでください。
2. macOS では `/Volumes/bootfs/cmdline.txt` を開きます。Windows ではエクスプローラーに表示される boot ボリューム（通常は `bootfs` という名前で、`E:` などのドライブ文字が付きます）内の `cmdline.txt` を開きます。Linux ではマウントされた boot ボリューム内のファイルを開きます。単独の `resize` という語だけを削除してください。ファイルは一行のままにし、`root=...` など他の引数を変更しないでください。`resize` が見つからない場合は、他の引数を推測で変更せず中止してください。
3. SD カードを Linux マシンに接続し、[GParted](https://gparted.org/) を起動します。Mac の UTM や Windows の WSL で動かす Linux 仮想環境も使えます。その場合は SD カードリーダーを仮想環境に接続し、ゲスト Linux から SD カードをブロックデバイスとして認識できるようにしてください。GParted 右上のデバイス選択欄で SD カードを選びます。たとえば 32 GB のカードが `/dev/sdb` と表示される場合は、その容量も確認して選択します。デバイス名は環境によって異なり（`/dev/sdX` や `/dev/mmcblkX` など）、例の名前をそのまま使わないでください。boot と root の各パーティションがマウントされていたらアンマウントします。
4. 小さな FAT boot パーティションは変更しません。大きな ext4 root パーティションを選び、**Partition > Resize/Move** を開きます。たとえば 32 GB のカードなら、root に約 16 GiB（OS、AIFPB、今後の更新用）を残し、残りをデータ用にする構成が考えられます。サイズ変更画面では root の開始位置を変えず、終了位置を縮めて後ろに未割当領域を作ります。その未割当領域を選んで **New** を開き、残り全体を使う ext4 パーティションを作成して、ラベルを `AIFPB_DATA` にします。容量は一例です。OS、AIFPB、更新、追加予定のパッケージが入る root 容量を確保してください。

#### コマンドラインで行う例（Linux）

次は GParted の代わりに `lsblk`、`parted`、`resize2fs` を使う例です。変数を引き継ぐため、各コマンドブロックは同じ端末で続けて実行してください。デバイス名は環境ごとに異なります。SD カードの機種と容量を確認して実際のパスに置き換えてください。`/dev/sdX` をそのまま使ったり、カードが `/dev/sdb` だと決めつけたりしないでください。

```sh
sudo lsblk -e7 -o NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,MODEL,TRAN,MOUNTPOINTS
```

たとえば USB カードリーダーは、容量 29.7G の `/dev/sdb` として表示され、その下に 512M・`vfat`・`bootfs` の `/dev/sdb1` と、`ext4` の root パーティション `/dev/sdb2` が表示されます。内蔵カードリーダーでは `/dev/mmcblk0`、パーティションは `/dev/mmcblk0p1`、`/dev/mmcblk0p2` のような名前になることがあります。作業前にディスク容量と各パーティションの形式を確認します。以下は root がパーティション 2、新しい data がパーティション 3 の場合です。4つの変数を表示に合わせて設定してください。

```sh
DISK=/dev/sdb
BOOT_PART=/dev/sdb1
ROOT_PART=/dev/sdb2
ROOT_NUM=2
DATA_PART=/dev/sdb3
sudo parted "$DISK" unit GiB print free
```

`ROOT_PART` が大きな ext4 パーティションであり、現在の終端が例の 16 GiB より手前にあることを確認します。すでに 16 GiB より後ろまで root がある場合は、以下のコマンドをそのまま使わないでください。ext4 の縮小は別の順序で行う必要があります。`lsblk` の `MOUNTPOINTS` が空でないパーティションをアンマウントします。次の例は両方がマウントされている場合です。片方だけならそのパスだけを指定し、どちらもマウントされていなければ `umount` は実行しません。その後、root ファイルシステムを検査します。

```sh
# 2つのパーティションが両方マウントされている場合の例です。必要に応じてパスを調整します。
sudo umount "$BOOT_PART" "$ROOT_PART"
sudo e2fsck -f "$ROOT_PART"
```

次の `parted` コマンドはパーティション表をすぐに変更し、後から適用する操作はありません。実行前に `DISK`、`ROOT_NUM`、表示された未割当領域をもう一度確認します。root パーティションを例の終端まで広げ、残りに data パーティションを作ります。root の開始位置は変更しません。

```sh
sudo parted --script "$DISK" unit GiB resizepart "$ROOT_NUM" 16GiB
sudo parted --script "$DISK" unit GiB mkpart primary ext4 16GiB 100%
sudo parted "$DISK" unit GiB print free
```

表示された配置で root の終端が約 16 GiB になり、その後ろに新しいパーティションができたことを確認してから、root ファイルシステムを広げ、新しい data パーティションだけをフォーマットします。

```sh
sudo partprobe "$DISK"
sudo resize2fs "$ROOT_PART"
sudo mkfs.ext4 -L AIFPB_DATA "$DATA_PART"
sudo lsblk -f "$DISK"
```

16 GiB という境界やパーティション番号は例です。`lsblk` / `parted` に表示された root の番号と実際のパスを使ってください。`mkfs.ext4` は指定したパーティションを消去するため、実行前に新しいパーティションのパスが正しいことを確認します。

5. 続行前に、選択したデバイスが SD カードであり、boot、root、data の3領域が表示されていることを確認します。GParted では適用前に保留中の操作を確認してください。パーティション変更は起動不能やデータ損失につながる可能性があります。コマンドラインでは変更が即時に適用されるため、表示された配置を確認してから SD カードを安全に取り外します。[GParted の Resize/Move 手順](https://gparted.org/display-doc.php?lang=&name=help-manual)
6. SD カードを Pi に戻して初回起動します。指定した hostname、ユーザー、ネットワーク、SSH を確認し、`lsblk -f` で data パーティションの UUID を確認します。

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

   保存後、systemd の mount unit を再読み込みしてからマウントを確認します。

   ```sh
   sudo systemctl daemon-reload
   sudo mount -a
   findmnt /srv/aif-pedalboard
   df -h /srv/aif-pedalboard
   ```

   マウントに失敗した場合は OverlayFS を有効にせず、`/etc/fstab` の UUID とファイルシステム種別を直します。`mount -a` が成功し、`findmnt` が新しいデータパーティションを示してから、AIFPB データをこの領域へ配置してください。

8. OverlayFS はまだ無効のまま、`/srv/aif-pedalboard` がマウントされている状態で、まだ取得していなければリポジトリを clone して AIFPB を導入します。インストーラがこのマウントを検出し、設定と共有アセットを永続領域に置き、PiPedal の NAM / IR 保存先も同じ領域へ接続します。

   ```sh
   sudo apt-get update
   sudo apt-get install -y git
   if [ ! -d "$HOME/aif-pedalboard/.git" ]; then
       git clone --branch main https://github.com/YasSo/aif-pedalboard.git "$HOME/aif-pedalboard"
   fi
   cd "$HOME/aif-pedalboard"
   sh install.sh
   ```

   既存の AIFPB 設定とアセットは、data パーティション上の同名ファイルを上書きせずにコピーします。元の設定ディレクトリは `~/.config/aif-pedalboard.rootfs-backup`、PiPedal の以前のアップロードディレクトリは `.aif-pedalboard-backup` 付きで残ります。再起動前にマウントとリンク先を確認します。

   ```sh
   findmnt /srv/aif-pedalboard
   readlink -f "$HOME/.config/aif-pedalboard"
   grep '^AIFPB_ASSET_DIR=' "$HOME/.config/aif-pedalboard/audio-interface.env"
   readlink -f /var/pipedal/audio_uploads/NeuralAmpModels
   ```

   次の手順で永続パスを確認するまで OverlayFS は有効にしないでください。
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

## References

- [Raspberry Pi の Overlay File System 公式説明](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system)
- [Trixie の初回 root 拡張処理](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early) と[分割手順の確認例](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103)
- [GParted の Resize/Move 手順](https://gparted.org/display-doc.php?lang=&name=help-manual)
