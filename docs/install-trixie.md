# Installing Raspberry Pi OS Trixie and AIF Pedalboard

## Target and notes

This guide covers a Raspberry Pi 4 Model B running 64-bit Raspberry Pi OS Trixie. The confirmed audio interface is the Komplete Audio 6 Mk1.

## Prepare Raspberry Pi OS

1. Open Raspberry Pi Imager and select **Raspberry Pi 4** under **Device**.
2. Under **OS**, choose **Raspberry Pi OS (other)**, then **Raspberry Pi OS Lite (64-bit)**. Choose **Raspberry Pi OS (64-bit)** if you need the desktop. Both are based on Trixie.
3. Select the SD card under **Storage**. Writing the image erases the selected card, so check the device and capacity.
4. In OS customisation, set the hostname, username and password, locale, network, and SSH. For a clean installation test, use `aifpb-test` as the hostname.
5. Save the settings, write the OS, insert the card into the Pi, and boot it.

Current Raspberry Pi OS releases are based on Trixie. Lite does not include a desktop and is suitable for headless use. The AIFPB display TUI uses tty1. Lite boots to the CLI, so no extra setting is needed. If you choose the desktop edition, change the boot target to CLI so the TUI can use the built-in display. Run `sudo raspi-config`, select `1 System Options > S5 Boot > B1 Console Text console`, and reboot. With the desktop boot target, the TUI may not appear on the built-in display. See the [Raspberry Pi boot settings](https://www.raspberrypi.com/documentation/computers/configuration.html#boot-to-console-or-desktop).

The OS list in Imager can change. If Trixie is not listed, choose the latest Raspberry Pi OS release and check its release information.

## Clone and install AIF Pedalboard

After booting, connect the Pi to the network and clone the repository as the regular user. Install `git` first if it is not already available.

```sh
sudo apt-get update
sudo apt-get install -y git
git clone --branch main https://github.com/YasSo/aif-pedalboard.git
cd ~/aif-pedalboard
```

Connect the USB audio interface before running the installer.

```sh
sh install.sh
```

The installer checks for Trixie and ARM64, then installs ALSA tools, JACK and its port inspection tools, PipeWire, WirePlumber, Bluetooth SPA support, and LV2 development and inspection tools. If Carla is not installed, it adds the KXStudio repository, checks the Carla package candidate, and installs Carla. It keeps the official ARM64 PiPedal `.deb` in `/tmp` for installation. If a valid package for the same release is already there, it reuses it; otherwise, it downloads the package again. The PiPedal package includes ToobAmp LV2 plugins.

During package installation, jackd2 asks whether to enable real-time process priority. Choose **Yes**. AIFPB starts JACK in real-time mode. This setting grants real-time priority and memory locking to the `audio` group. Check that the user running AIFPB belongs to that group:

```sh
id -nG
```

If `audio` is not listed, add the user and then log out and back in, or reboot:

```sh
sudo usermod -aG audio "$USER"
```

You can change this setting later with `sudo dpkg-reconfigure jackd2`. See the [Debian JACK documentation](https://wiki.debian.org/JACK).

Application code is installed in `/usr/local/lib/aif-pedalboard/`; settings go in `~/.config/aif-pedalboard/`. The installer detects full-duplex ALSA cards and generates `audio-interface.env`; it asks you to choose if there is more than one candidate. It installs the initial Carla project and `Default` preset, then enables the related services. Helper commands are installed in `~/bin/`. Existing AIFPB settings and commands with matching names are replaced, so save anything you need first. The installer stops and disables PiPedal's `pipedald.service` to prevent it from competing with AIFPB for the audio device.

## Audio settings and plugins

Review the generated settings and detected ALSA cards:

```sh
cat ~/.config/aif-pedalboard/audio-interface.env
cat /proc/asound/cards
```

If the Komplete Audio 6 Mk1 appears with ALSA card ID `K6`, the generated settings should use:

```ini
AIFPB_ALSA_DEVICE=hw:K6
AIFPB_ALSA_CARD_ID=K6
AIFPB_SAMPLE_RATE=48000
AIFPB_BUFFER_SIZE=256
AIFPB_PERIODS=3
AIFPB_RT_PRIORITY=80
AIFPB_ASSET_DIR=/var/lib/aif-pedalboard/assets
```

`K6` is the actual ALSA card ID. For another interface, set `AIFPB_ALSA_DEVICE` and `AIFPB_ALSA_CARD_ID` to the ID shown in `/proc/asound/cards`.

The installer checks the ToobAmp LV2 plugin URIs included with PiPedal. The default project uses the ToobAmp factory Cab IR `Modern UK 001.wav`, which the installer makes available to AIFPB. NAM model files are not included; place a `.nam` file under `/var/lib/aif-pedalboard/assets/NeuralAmpModels/` and select it in the Web UI preset settings. Additional Cab IRs and reverb IRs can be placed under `/var/lib/aif-pedalboard/assets/CabIR/` and `/var/lib/aif-pedalboard/assets/ReverbImpulseFiles/`, respectively. The project uses `ZynAlienWah` as a Carla internal plugin; whether the KXStudio Carla package provides it still needs confirmation on a clean RP4B Trixie system.

## Services and Web UI

Check the services:

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Open `http://<Pi hostname>.local:8080/` or the Pi's IP address in a browser. The browser device and Pi must be on the same LAN. PiPedal's Web UI is available at `http://<Pi hostname>.local/`. Wi-Fi AP mode is planned for the future and is not configured by this guide.

For Web UI operation, see the [Web UI user guide](web-ui.md).

Pressing `q` in the on-device TUI exits the display program and leaves the screen blank. To show it again over SSH, run:

```sh
sudo systemctl start "aif-pedalboard-display@$(id -un).service"
```

To return tty1 to a login prompt, run `sudo systemctl start getty@tty1.service`. The audio and Web UI services keep running.

## OverlayFS

`install.sh` does not configure OverlayFS. After verifying audio input and output, the Web UI, MIDI, and Bluetooth, enable it if needed through Raspberry Pi OS configuration:

```sh
sudo raspi-config
```

Select `4 Performance Options > P2 Overlay File System` and enable the Overlay File System. Leave boot partition write protection disabled so `aif-pedalboard-overlay-mode` can update the boot settings. Reboot after changing the setting. See the [official Raspberry Pi Overlay File System instructions](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system).

Check the status with:

```sh
aif-pedalboard-overlay-mode status
```

The `on` and `off` commands change the boot setting and ask whether to reboot. Before updating packages or code, run `off` and reboot; after the update, run `on` again.

With OverlayFS enabled, changes to the root filesystem are discarded at reboot. AIFPB settings (`~/.config/aif-pedalboard/`) and assets (`/var/lib/aif-pedalboard/assets/`) are also on the root filesystem, so changes and newly saved files will not persist across reboots. Keeping them editable requires configuring persistent storage separately. The installer does not configure that storage.

## Current limitations

- Installing Carla from the KXStudio APT repository and availability of `ZynAlienWah` have not yet been verified on ARM64 Trixie hardware.
- Selecting the `.deb` from PiPedal's official ARM64 release API has not yet been verified on hardware.
- The installer checks the required LV2 plugin URIs after installation. If a plugin is missing, it stops before enabling the units.
- The USB audio interface must be connected at startup and visible to ALSA under the configured ID.

## References

- [Raspberry Pi Imager documentation](https://www.raspberrypi.com/documentation/computers/imager.html)
- [Raspberry Pi OS documentation](https://www.raspberrypi.com/documentation/computers/os.html)
- [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md)
- Debian Trixie packages: [libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev), [lv2-dev](https://packages.debian.org/trixie/lv2-dev), and [lilv-utils](https://packages.debian.org/trixie/lilv-utils)
