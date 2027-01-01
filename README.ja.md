# AIF Pedalboard

AIF Pedalboard（AIFPB）は、USB Audio Interface（AIF）と Raspberry Pi 上で動作する Carla を使って、ギター・ベース用のマルチエフェクター・ペダルボードを実現します。AIF がマルチチャンネル対応の場合、SEND/RETURN 端子として利用することで、外部エフェクターをエフェクトループに組み込めます。Carla の Patchbay 機能を使い、エフェクターの並び順も自由に入れ替えられます。このリポジトリでは、クリーンな Raspberry Pi OS のセットアップから再現できる手順を整えることを目指しています。

現在、動作確認している組み合わせは以下の通りです。

- [Native Instruments] Komplete Audio 6 (Mk1) + Raspberry Pi 4 Model B Rev 1.2 (4 GB)

## プロジェクトの状況

このリポジトリは開発中です。Raspberry Pi OS Trixie の ARM64 向け統合インストーラ、AIF チャンネル割り当て、MIDI Program Change の受信チャンネル設定と ALSA-to-JACK MIDI ルーティング、本体 TUI の有効/無効と端末サイズ設定、サービス定義、セットアップガイドを用意しています。可変 Loop 設定と画面サイズに応じた TUI レイアウトは引き続き開発中です。

## 本体ディスプレイ

`display.py` は 800×480 px の画面で使う 100文字×30行を基準にしています。端末が大きい場合は100×30セルの表示を中央に配置します。`TUI Display Settings` で表示の有効/無効と端末サイズを設定できます。小さい端末に合わせた簡略レイアウトは今後の対応項目です。

## インストール

Raspberry Pi OS Trixie の準備、リポジトリの取得、統合インストーラの実行手順は [Trixie 導入ガイド](docs/install-trixie-ja.md) を参照してください。

操作画面については [Web UI 操作マニュアル](docs/web-ui-ja.md) を参照してください。

AIF の初回選択、交換手順、全体設定の項目については[オーディオ機器と全体設定](docs/audio-configuration-ja.md)を参照してください。

AIFPB、Carla、PiPedal の切替や SSH 経由の Carla GUI については[運用ガイド](docs/advanced-operation-ja.md)を参照してください。

```sh
git clone --branch main https://github.com/YasSo/aif-pedalboard.git
cd ~/aif-pedalboard
sh install.sh
```

## 便利ツール

リポジトリ直下の `install.sh` は統合インストーラです。システム環境とユーザ用補助コマンドをまとめて配置します。

```sh
sh install.sh
```

## ユーザ環境への配置

`packaging/install-user.sh` は Trixie 上で必要な開発・音声パッケージを apt から導入します。Carla が未導入なら KXStudio リポジトリを追加して候補を確認後に導入し、PiPedal の公式 ARM64 `.deb` はユーザのキャッシュに保存してインストールします。その後、コードを `/usr/local/lib/aif-pedalboard/` に配置し、設定と NAM / IR の保存先を構成します。`/srv/aif-pedalboard` など永続領域がマウントされていれば設定とアセットをそこへ保存し、PiPedal の NAM / IR アップロード先と共有します。領域がなければ通常の root ファイルシステムを使います。音声競合を避けるため `pipedald.service` は停止・無効化します。単体でも次のように実行できます。

```sh
sh packaging/install-user.sh
```

インストーラの実行には管理者権限が必要です。ALSA 全二重カードを接続してから実行してください。既存の設定とアセットは保持し、オーディオ機器設定を置き換える場合は元ファイルをバックアップします。

`packaging/install-tools.sh` は `packaging/tools/` の補助コマンドを `~/bin/` に配置します。

| コマンド | 用途 |
| --- | --- |
| `aif-pedalboard-overlay-mode` | overlayroot の状態表示と起動設定変更。`on` / `off` の設定変更後に再起動を確認します。 |
| `aif-pedalboard-carla-headless` | AIFPB の JACK サービス停止中に Carla プロジェクトを単独起動します。 |
| `aif-pedalboard-loop` | ボードの外部エフェクトループを操作します。 |
| `aif-pedalboard-preset` | ボードのプリセットを操作します。 |
| `aif-pedalboard-fx` | Carla プロジェクトの LV2 FX 定義を確認・追加・復元します。 |
| `aif-pedalboard-configure-audio-interface` | 接続中の ALSA 全二重カードから `audio-interface.env` を生成します。 |

Carla プロジェクトの初期テンプレートは `/usr/local/share/aif-pedalboard/default-jack2.carxp`、実行時に使うプロジェクトは `~/.config/aif-pedalboard/default-jack2.carxp` に配置します。別のプロジェクトを使う場合は `AIFPB_CARLA_PROJECT` を指定できます。`aif-pedalboard-carla-headless` と `aif-pedalboard-fx` もユーザ設定の `audio-interface.env` を読み込みます。`aif-pedalboard-fx` はプロジェクトファイルを変更して Carla を再起動するため、変更前にプロジェクトを保存してください。

音声設定だけを作成する場合は、USB オーディオ機器を接続して `aif-pedalboard-configure-audio-interface` を実行します。既定の出力先は `~/.config/aif-pedalboard/audio-interface.env` です。既存ファイルは保持されます。置き換え時は `--force` を指定し、元ファイルを日時付きの名前で退避します。既存のアセット保存先も引き継ぎます。

Web UI は実行中ホストの名前、完全修飾名、`<ホスト名>.local`、ローカル IP でアクセスできます。追加の名前が必要な場合は `~/.config/aif-pedalboard/audio-interface.env` に `AIFPB_ALLOWED_HOSTS=alias.local,192.168.1.20` のようにカンマ区切りで設定できます。ブラウザからの更新 POST は同一オリジン確認を引き続き行います。
