# Operation Guide: Carla, PiPedal, and SSH

When using AIFPB, PiPedal, or Carla with the same audio interface, run only one audio engine at a time. AIFPB starts JACK, and PiPedal's `pipedald.service` also uses the audio interface. Stop one before starting another.

## Switching between AIFPB and PiPedal

These commands also change which mode starts after boot.

### Switch to PiPedal

```sh
systemctl --user disable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl disable --now "aif-pedalboard-display@$(id -un).service"
sudo systemctl enable --now pipedald.service
```

Open PiPedal at `http://<Pi hostname>.local/` or the Pi's IP address. The AIFPB Web UI uses port 8080 and is separate from PiPedal.

### Switch back to AIFPB

```sh
sudo systemctl disable --now pipedald.service
systemctl --user enable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl enable --now "aif-pedalboard-display@$(id -un).service"
```

The AIFPB JACK service starts the Carla, MIDI, and Bluetooth services. Check the mode with `systemctl --user status aif-pedalboard.service` and `sudo systemctl status pipedald.service`.

## Pair a phone for Bluetooth audio

Open the Web UI menu and choose **Bluetooth Audio**. To pair from the phone, turn on **Make AIFPB discoverable and pairable for 3 minutes**, then select the AIFPB device name shown in the dialog on the phone. You can also put the phone in its Bluetooth discovery or pairing screen, scan from AIFPB, and choose **Pair**. After pairing, use **Connect** or **Disconnect** in the same list. **Forget** removes the saved pairing.

The Web UI manages pairing and the Bluetooth connection. Audio routing continues to use the AIFPB Bluetooth audio service. Check `systemctl --user status aif-pedalboard-bt.service` if the phone connects but its audio does not reach the AIFPB output.

## Starting standard Carla

Stop both AIFPB and PiPedal before starting Carla. The following commands also disable their automatic startup:

```sh
systemctl --user disable --now \
    aif-pedalboard.service aif-pedalboard-web.service aif-pedalboard-loop-dsp.service
sudo systemctl disable --now "aif-pedalboard-display@$(id -un).service"
sudo systemctl disable --now pipedald.service
```

To open the AIFPB project in Carla's GUI, use:

```text
~/.config/aif-pedalboard/default-jack2.carxp
```

To keep the original AIFPB settings, copy the project under a different name before editing it in Carla. After Carla exits, use the commands above to enable AIFPB or PiPedal again.

To use audio in Carla, choose an audio driver in Carla's Engine settings. When using JACK, do not start a second JACK server.

## Using Carla's GUI over SSH from macOS

With SSH X11 forwarding, Carla runs on the Pi and its window is displayed on the Mac. Install the current XQuartz release from the [official XQuartz site](https://www.xquartz.org/). After a first installation, log out and back in, then launch XQuartz. See the [XQuartz releases page](https://www.xquartz.org/releases/).

Open XQuartz Preferences, go to Security, and enable `Authenticate connections`. Add a host entry to `~/.ssh/config` on the Mac. Replace the user and hostname with those for your Pi.

```sshconfig
Host pedalboard
    HostName <pi-hostname>.local
    User <pi-username>
    ForwardX11 yes
    ForwardX11Trusted no
    XAuthLocation /opt/X11/bin/xauth
```

Set the SSH configuration file permissions:

```sh
chmod 600 ~/.ssh/config
```

On the Pi, install `xauth` and check whether sshd allows X11 forwarding:

```sh
sudo apt-get install -y xauth
sudo sshd -T | grep '^x11forwarding'
```

If it shows `x11forwarding no`, set `X11Forwarding yes` in `/etc/ssh/sshd_config` on the Pi. Confirm `sudo sshd -t` succeeds, then run `sudo systemctl reload ssh`.

Once X11 forwarding is enabled, connect from Terminal on the Mac:

```sh
ssh -X pedalboard
echo "$DISPLAY"
carla
```

`DISPLAY` should normally show a value such as `localhost:10.0`. In Carla, choose `File > Open` and open the AIFPB project above. If Carla does not open, check for `xauth` warnings, the `DISPLAY` value, and `X11Forwarding` on the Pi.

`ssh -X` uses untrusted X11 forwarding. Only for a host you trust, use `ssh -Y` if the application requires trusted forwarding. `-Y` grants the remote application broad access to the Mac's X11 display, so use it only with a trusted host. See the [XQuartz SSH X11 forwarding FAQ](https://github.com/XQuartz/xquartz.github.io/blob/master/FAQs.md) and the [OpenSSH `ForwardX11Trusted` documentation](https://man.openbsd.org/ssh_config#ForwardX11Trusted).
