# Installing Raspberry Pi OS Trixie and AIF Pedalboard

## Target and notes

This guide covers a Raspberry Pi 4 Model B running 64-bit Raspberry Pi OS Trixie. The confirmed audio interface is the Komplete Audio 6 Mk1.

## Prepare Raspberry Pi OS

1. Open Raspberry Pi Imager and select **Raspberry Pi 4** under **Device**.
2. Under **OS**, choose **Raspberry Pi OS (other)**, then **Raspberry Pi OS Lite (64-bit)**. Choose **Raspberry Pi OS (64-bit)** if you need the desktop. Both are based on Trixie.
3. Select the SD card under **Storage**. Writing the image erases the selected card, so check the device and capacity.
4. In OS customisation, set the hostname, username and password, locale, network, and SSH. Enter a hostname such as `aifpb` without `.local`. Raspberry Pi Connect is optional and is not required for AIFPB or SSH.
5. Decide whether you want a separate persistent data partition on this SD card for use with OverlayFS. This partition is only needed if AIFPB settings and assets must survive reboots while the root filesystem is protected. If you choose this option, follow [Split the SD card before first boot](overlayfs.md#split-the-sd-card-before-first-boot) after writing the image and before booting the Pi. Otherwise, continue with the standard SD card layout; USB storage can be configured later for persistent data.
6. Save the settings, write the OS, insert the card into the Pi, and boot it.

Current Raspberry Pi OS releases are based on Trixie. Lite does not include a desktop and is suitable for headless use. AIFPB displays its on-device TUI on tty2 and switches to tty2 automatically at startup. tty1 remains available for login. Lite boots to the CLI, so no extra setting is needed. If you choose the desktop edition, change the boot target to CLI so the TUI can use the built-in display. Run `sudo raspi-config`, select `1 System Options > S5 Boot > B1 Console Text console`, and reboot. With the desktop boot target, the TUI may not appear on the built-in display. Press `Ctrl` + `Alt` + `F1` on the keyboard to switch to tty1 and log in. See the [Raspberry Pi boot settings](https://www.raspberrypi.com/documentation/computers/configuration.html#boot-to-console-or-desktop).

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

The installer checks for Trixie and ARM64, then installs ALSA tools, JACK and its port inspection tools, the ALSA-to-JACK MIDI bridge, PipeWire, WirePlumber, PulseAudio command-line controls, BlueZ Bluetooth controls and Bluetooth SPA support, and LV2 development and inspection tools. If Carla is not installed, it adds the KXStudio repository, checks the Carla package candidate, and installs Carla. It keeps the official ARM64 PiPedal `.deb` in `~/.cache/aif-pedalboard/downloads/`. A valid package for the same release in that cache, the home directory, `Downloads/`, or the legacy `/tmp` locations is reused; otherwise, the package is downloaded again. The PiPedal package includes ToobAmp LV2 plugins.

During package installation, jackd2 asks whether to enable real-time process priority. Choose **Yes**. AIFPB starts JACK in real-time mode. This setting grants real-time priority and memory locking to the `audio` group. Check that the user running AIFPB belongs to that group:

```sh
id -nG
```

If `audio` is not listed, add the user and then log out and back in, or reboot:

```sh
sudo usermod -aG audio "$USER"
```

You can change this setting later with `sudo dpkg-reconfigure jackd2`. See the [Debian JACK documentation](https://wiki.debian.org/JACK).

The installer also sets real-time scheduling and memory-lock limits on the systemd user manager for the account running AIFPB (`LimitRTPRIO=95`, `LimitMEMLOCK=infinity`). Reboot after installation so the user manager starts with these limits. Verify them with `systemctl --user show aif-pedalboard.service -p LimitRTPRIO -p LimitMEMLOCK`.

Application code is installed in `/usr/local/lib/aif-pedalboard/`; settings normally go in `~/.config/aif-pedalboard/`. If `/srv/aif-pedalboard` or `AIFPB_DATA_DIR` points to a mounted data filesystem, the installer places settings and assets there and links the user configuration path to it. Existing settings and assets are copied without overwriting files already on the data filesystem. The installer detects full-duplex ALSA cards and generates `audio-interface.env`; it asks you to choose if there is more than one candidate. It installs the initial Carla project and `Default` preset, then enables the related services. Helper commands are installed in `~/bin/`. The installer shares PiPedal's NAM and IR upload directories with AIFPB, retains their original directories as backups, and stops and disables PiPedal's `pipedald.service` so it cannot compete for the audio device.

## Audio settings and plugins

Review the generated settings and detected ALSA cards. The asset path shown below is the default when no persistent data mount is configured; with `/srv/aif-pedalboard` mounted, it points under that mount instead.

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

`K6` is the actual ALSA card ID. The current installer detects a connected full-duplex card and generates these values, but it does not detect hot swaps or configure channel counts and loop mappings. To change the AIF after installation, follow [Changing the audio interface](audio-configuration.md).

The installer checks the ToobAmp LV2 plugin URIs included with PiPedal. The default project uses the ToobAmp factory Cab IR `Modern UK 001.wav`, which the installer makes available to AIFPB. NAM model files are not bundled with AIFPB. The installer shares PiPedal's `NeuralAmpModels`, `CabIR`, and `ReverbImpulseFiles` upload folders with AIFPB, so NAM and IR files are available to both applications. Without a mounted data filesystem, these files are stored under `/var/lib/aif-pedalboard/assets/`; when `/srv/aif-pedalboard` is mounted, the installer stores them under `/srv/aif-pedalboard/assets/` and also places AIFPB settings on that persistent filesystem. For a different mounted USB or data filesystem, run `AIFPB_DATA_DIR=/path/to/mount sh install.sh`. With OverlayFS enabled, install or update AIFPB while OverlayFS is disabled; without a persistent mount, runtime file changes are discarded after reboot. LV2 plugin binaries are installed as system packages and are not part of the shared asset directory. The Carla project uses the `ZynAlienWah` internal plugin.

## Services and Web UI

The installer enables lingering for the installation user so the AIFPB user services start at boot without an SSH or console login. On an existing installation, enable it once with `sudo loginctl enable-linger "$(id -un)"`, then reboot. Check the setting with `loginctl show-user "$(id -un)" -p Linger`; it should show `Linger=yes`.

Check the services:

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Open `http://<Pi hostname>.local:8080/` or the Pi's IP address in a browser. The browser device and Pi must be on the same LAN. PiPedal's Web UI is available at `http://<Pi hostname>.local/`.

For Web UI operation, see the [Web UI user guide](web-ui.md).

## OverlayFS

OverlayFS can protect the root filesystem from changes carrying over after an unexpected power loss, but it discards settings and asset changes that remain on the root filesystem. Choose an operating mode and storage location in the [OverlayFS operation and storage guide](overlayfs.md). If you want a persistent data partition on the same SD card, complete its [before-first-boot partitioning steps](overlayfs.md#split-the-sd-card-before-first-boot) before booting the Pi.

## References

- [Raspberry Pi Imager documentation](https://www.raspberrypi.com/documentation/computers/imager.html)
- [Raspberry Pi OS documentation](https://www.raspberrypi.com/documentation/computers/os.html)
- [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md)
- Debian Trixie packages: [libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev), [lv2-dev](https://packages.debian.org/trixie/lv2-dev), and [lilv-utils](https://packages.debian.org/trixie/lilv-utils)
