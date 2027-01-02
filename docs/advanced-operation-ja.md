# 運用ガイド: Carla、PiPedal、SSH

AIFPB、PiPedal、Carlaを同じオーディオ機器で使うときは、同時に起動する音声エンジンを一つにします。AIFPBはJACKを起動し、PiPedalの`pipedald.service`もオーディオ機器を使うためです。切替時は片方を停止してからもう片方を起動してください。

## AIFPBとPiPedalの切替

以下のコマンドは、起動時にどちらを使うかも切り替えます。

### PiPedalに切り替える

```sh
systemctl --user disable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl disable --now "aif-pedalboard-display@$(id -un).service"
sudo systemctl enable --now pipedald.service
```

PiPedalのWeb UIは `http://<Pi の hostname>.local/` またはPiのIPアドレスで開きます。AIFPBのWeb UIは`pipedald.service`と別のポート8080です。

### AIFPBに戻す

```sh
sudo systemctl disable --now pipedald.service
systemctl --user enable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl enable --now "aif-pedalboard-display@$(id -un).service"
```

AIFPBのJACKサービスがCarla、MIDI、Bluetooth用サービスを起動します。切替後は `systemctl --user status aif-pedalboard.service` と `sudo systemctl status pipedald.service` で状態を確認できます。

## Bluetooth Audio用にスマートフォンをペアリングする

Web UIのメニューから **Bluetooth Audio** を開きます。スマートフォン側からペアリングする場合は **Make AIFPB discoverable and pairable for 3 minutes** をオンにし、ダイアログに表示されたAIFPBの端末名をスマートフォンで選びます。スマートフォンをBluetoothの検索またはペアリング画面にしてから、AIFPB側でスキャンし、対象端末の **Pair** を選ぶ方法もあります。ペアリング後は同じ一覧から **Connect** または **Disconnect** を実行できます。**Forget** は保存済みのペアリングを解除します。

Web UIはペアリングとBluetooth接続を管理します。音声のルーティングは既存のAIFPB Bluetooth Audioサービスが行います。スマートフォンが接続しても音がAIFPBの出力へ届かない場合は、`systemctl --user status aif-pedalboard-bt.service` を確認してください。

## 標準のCarlaを起動する

AIFPBとPiPedalを停止してからCarlaを起動します。次のコマンドは両方の自動起動も無効にします。

```sh
systemctl --user disable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl disable --now "aif-pedalboard-display@$(id -un).service"
sudo systemctl disable --now pipedald.service
```

CarlaのGUIからプロジェクトを開く場合は、通常は次を指定します。

```text
~/.config/aif-pedalboard/default-jack2.carxp
```

元のAIFPB設定を保ちたい場合は、Carlaで編集する前にプロジェクトを別名でコピーしてください。Carlaを終了したあと、前の節のコマンドでAIFPBまたはPiPedalを再度有効にできます。

Carlaでオーディオを使う場合は、CarlaのEngine設定でオーディオドライバを選びます。JACKを使うときは、別のJACKサーバを二重に起動しないでください。

## macOSからSSH経由でCarla GUIを使う

SSHのX11転送では、Carla本体はPi上で動作し、ウィンドウだけをMacに表示します。MacでXQuartzを使う方法は、[XQuartz公式サイト](https://www.xquartz.org/)から現在のリリースを入手してインストールします。初回インストール後はログアウトして再ログインし、XQuartzを起動してください。[XQuartzのリリース情報](https://www.xquartz.org/releases/)を参照してください。

XQuartzのPreferencesを開き、Securityタブで`Authenticate connections`を有効にします。Macの`~/.ssh/config`にPi用の設定を追加します。ユーザ名とホスト名は実際の環境に合わせて置き換えてください。

```sshconfig
Host pedalboard
    HostName <pi-hostname>.local
    User <pi-username>
    ForwardX11 yes
    ForwardX11Trusted no
    XAuthLocation /opt/X11/bin/xauth
```

設定ファイルの権限を整えます。

```sh
chmod 600 ~/.ssh/config
```

Pi側で`xauth`を導入し、sshdのX11転送が有効か確認します。

```sh
sudo apt-get install -y xauth
sudo sshd -T | grep '^x11forwarding'
```

`x11forwarding no`の場合は、Piの`/etc/ssh/sshd_config`で`X11Forwarding yes`に設定し、`sudo sshd -t`が成功することを確認してから`sudo systemctl reload ssh`を実行します。

X11転送が有効になったらMacのターミナルから接続します。

```sh
ssh -X pedalboard
echo "$DISPLAY"
carla
```

`DISPLAY`には通常`localhost:10.0`のような値が表示されます。CarlaのGUIで`File > Open`を選び、上記のAIFPBプロジェクトを開きます。Carlaが開かない場合は`xauth`の警告、`DISPLAY`、Pi側の`X11Forwarding`を確認してください。

`ssh -X`は信頼されていないX11転送です。信頼するホストに限り、必要な場合だけ`ssh -Y`を使えます。`-Y`ではリモートアプリケーションにMacのX11画面への広いアクセスを許可するため、接続先を信頼できる場合に限定してください。[XQuartzのSSH X11転送FAQ](https://github.com/XQuartz/xquartz.github.io/blob/master/FAQs.md)と[OpenSSHのForwardX11Trusted説明](https://man.openbsd.org/ssh_config#ForwardX11Trusted)を参照してください。
