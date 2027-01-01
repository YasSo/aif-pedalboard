# オーディオ機器と全体設定

[日本語](audio-configuration-ja.md) | [English](audio-configuration.md)

## 現在の動作

`install.sh` を実行する前に、使用する USB Audio Interface を接続します。インストーラは ALSA 上の全二重カードを調べ、`~/.config/aif-pedalboard/audio-interface.env` を作成します。候補が複数ある場合は選択を求めます。

現在のシステムは、機器の抜き差しや交換を自動で検出して設定し直しません。設定済みの ALSA カード ID と JACK 設定を読み込みます。Web UI では、検出された各 Capture/Playback チャンネルに機能を割り当てます。Input1 は必須、Input2 は任意です。Main Output はモノラルまたはステレオにできます。Loop の SEND と対応する RETURN は両方を割り当てる必要があります。現在の音声エンジンが対応する Loop は最大2系統のモノラルです。余ったチャンネルは未使用にできます。Playback には Input1 Bypass、Input2 Bypass、Input1 + Input2 Bypass も割り当てられます。プリセット側が Mute でも、これらのダイレクト出力は常時接続されます。2in/2out と 4in/2out では Main Output (Mono) と Loop1、4in/4out 以上ではステレオ Main Output とモノラル Loop1/Loop2 を既定で割り当て、余ったチャンネルは未使用にします。

起動時に、設定された AIF が変わった場合は既定のチャンネル割り当てを作ります。保存済みの割り当てに Input1 または有効な Main Output がなければ、検出されたチャンネル数に応じた既定値へ戻します。JACK のポートがあるのに音が出ない場合は、Web UI の **AIF Channel Assignments** を確認してください。

## 導入後に AIF を交換する

1. 現在の機器を外す前に AIFPB エンジンを停止します。

   ```sh
   systemctl --user stop aif-pedalboard.service
   ```

2. 交換する AIF を接続し、ALSA が認識したことを確認します。

   ```sh
   cat /proc/asound/cards
   ```

3. オーディオ機器設定を作り直します。全二重カードが一つなら自動選択し、複数ある場合は選択を求めます。`--force` は置き換え前の設定を同じ場所にバックアップし、既存のアセット保存先を引き継ぎます。

   ```sh
   aif-pedalboard-configure-audio-interface --force
   ```

4. `~/.config/aif-pedalboard/audio-interface.env` を確認します。必要に応じてサンプルレート、バッファサイズ、period 数、アセットルートを調整します。
5. エンジンと TUI を再起動して、両方に新しい設定を読み込ませます。

   ```sh
   systemctl --user restart aif-pedalboard.service
   sudo systemctl restart "aif-pedalboard-display@$(id -un).service"
   ```

この手順で更新するのはデバイス ID と JACK パラメーターです。ALSA カード ID が変わると、検出したチャンネル数に応じた既定の割り当てを作成します。Web UI のハンバーガーメニューにある `AIF Channel Assignments` で確認し、必要なら対応する入力・出力・SEND/RETURN 機能を調整してください。Loop は最大2系統のモノラルで、TUI レイアウトもこの画面では変更できません。

## 全体設定の方向性

オーディオ機器や表示に関する項目は、プリセットごとのエフェクト選択・つまみ設定とは分けて、全体設定として扱うのがよさそうです。将来の Web UI 設定画面では、次の項目を設定できるようにします。

- オーディオ機器の選択、接続状態、サンプルレート、バッファサイズ、period 数。
- 入力・出力チャンネル数と Mono、Stereo、Effect/Bypass などのモード。
- Loop 数と各外部ループの SEND/RETURN チャンネルペア。
- FX と Loop の数。接続 AIF のチャンネル数と Carla ポートに合わせて検証する。
- 設定済みの行数・列数を超える端末サイズにも対応する TUI レイアウト。

起動時に機器を再検出し、設定済み機器が見つからない場合や変わった場合は知らせる設計にします。複数接続時に任意の機器へ黙って切り替える動作は避けます。設定画面で機器交換を確定し、使えるルーティングを表示する形がよさそうです。最初の機器選択を安定させてからホットプラグ復帰に対応します。

信号チェーンの編集では、**Add pedal** と **Add splitter** を分けます。Pedal は直列エフェクトまたは SEND/RETURN を持つノードです。Splitter は並列ブランチを作り、その中に別の Pedal や Loop を置いてからミキサーで合流させます。現在の Loop の `Parallel Mix` は、その Loop の原音と RETURN を混ぜる機能で、汎用の並列ルーティングとは区別します。

## TUI レイアウトの方向性

現行 TUI は 800×480 画面に対応する 100文字×30行を使います。`TUI Display Settings` で本体画面の表示を無効にしたり、端末の行数と列数を指定したりできます。手動サイズは表示サービスの起動時に適用します。画面サイズに応じたレイアウト切替は今後の課題です。100×30より小さい端末では、現在のプリセット、入出力モード、短縮したエフェクトチェーンを示す簡易レイアウトを使う予定です。FXやLoopの数が幅を超える場合は、枠の外へ描画せず、折り返し・ページ切替・スクロールで表示する設計にします。

3系統以上の Loop やステレオ Loop、ホットプラグ対応、TUI レイアウト変更は今後の設計目標です。Web UI は対応済みの機能を、検出した物理チャンネルへ割り当てます。
