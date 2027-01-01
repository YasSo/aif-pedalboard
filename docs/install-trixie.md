# Installing Raspberry Pi OS Trixie and AIF Pedalboard

## Target and notes

This guide covers a Raspberry Pi 4 Model B running 64-bit Raspberry Pi OS Trixie. The confirmed audio interface is the Komplete Audio 6 Mk1.

## Prepare Raspberry Pi OS

1. Open Raspberry Pi Imager and select **Raspberry Pi 4** under **Device**.
2. Under **OS**, choose **Raspberry Pi OS (other)**, then **Raspberry Pi OS Lite (64-bit)**. Choose **Raspberry Pi OS (64-bit)** if you need the desktop. Both are based on Trixie.
3. Select the SD card under **Storage**. Writing the image erases the selected card, so check the device and capacity.
4. In OS customisation, set the hostname, username and password, locale, network, and SSH.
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

The installer checks for Trixie and ARM64, then installs ALSA tools, JACK and its port inspection tools, PipeWire, WirePlumber, Bluetooth SPA support, and LV2 development and inspection tools. If Carla is not installed, it adds the KXStudio repository, checks the Carla package candidate, and installs Carla. It keeps the official ARM64 PiPedal `.deb` in `~/.cache/aif-pedalboard/downloads/`. A valid package for the same release in that cache, the home directory, `Downloads/`, or the legacy `/tmp` locations is reused; otherwise, the package is downloaded again. The PiPedal package includes ToobAmp LV2 plugins.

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

`K6` is the actual ALSA card ID. The current installer detects a connected full-duplex card and generates these values, but it does not detect hot swaps or configure channel counts and loop mappings. To change the AIF after installation, follow [Changing the audio interface](audio-configuration.md).

The installer checks the ToobAmp LV2 plugin URIs included with PiPedal. The default project uses the ToobAmp factory Cab IR `Modern UK 001.wav`, which the installer makes available to AIFPB. NAM model files are not included; place a `.nam` file under `/var/lib/aif-pedalboard/assets/NeuralAmpModels/` and select it in the Web UI preset settings. Additional Cab IRs and reverb IRs can be placed under `/var/lib/aif-pedalboard/assets/CabIR/` and `/var/lib/aif-pedalboard/assets/ReverbImpulseFiles/`, respectively. The Carla project uses the `ZynAlienWah` internal plugin.

## Services and Web UI

Check the services:

```sh
systemctl --user status aif-pedalboard aif-pedalboard-carla aif-pedalboard-web
systemctl --user status aif-pedalboard-loop-dsp aif-pedalboard-midi aif-pedalboard-bt
```

Open `http://<Pi hostname>.local:8080/` or the Pi's IP address in a browser. The browser device and Pi must be on the same LAN. PiPedal's Web UI is available at `http://<Pi hostname>.local/`.

For Web UI operation, see the [Web UI user guide](web-ui.md).

## OverlayFS

OverlayFS redirects writes to the root filesystem into a temporary area in RAM and discards them at reboot or power-off. It can reduce writes to the SD card in write-heavy use and prevent runtime changes and temporary files from carrying over to the next boot. After an unexpected power loss, the protected root filesystem returns to its startup state. OverlayFS is not a backup and does not protect data from SD card or hardware failure. See the [official Raspberry Pi explanation](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system).

### Protected areas and persistent storage

The protected area is the root filesystem covered by OverlayFS. In the standard setup, this is `/`; locations mounted as separate filesystems follow the storage mounted there. `/boot/firmware` is a separate boot partition, and its write protection is configured separately from the root OverlayFS.

Persistent storage is writable storage whose changes survive a reboot. It must be outside the RAM upper layer, for example on a separate writable partition, USB storage, or network storage.

The repository's default paths are:

| AIFPB contents | Path | With standard OverlayFS enabled |
| --- | --- | --- |
| Application code and DSP executable | `/usr/local/lib/aif-pedalboard/` | Protected; turn OverlayFS off and reboot before updating |
| Shared Carla template | `/usr/local/share/aif-pedalboard/` | Protected |
| User settings, Carla project, and presets | `~/.config/aif-pedalboard/` | Protected; changes made with OverlayFS on are discarded at reboot |
| NAM, additional Cab IR, and reverb IR files | `/var/lib/aif-pedalboard/assets/` | Protected; files added with OverlayFS on are discarded at reboot |
| Helper commands | `~/bin/` | Protected |
| OS and systemd settings | `/etc/` and other paths on root | Protected |
| Boot files | `/boot/firmware/` | Separate setting; enabling boot partition write protection prevents edits |

The default setup has no persistent storage configured for AIFPB settings or audio assets. Enabling OverlayFS alone will not preserve NAM, IR, or preset changes.

### Before enabling OverlayFS

`install.sh` does not enable OverlayFS automatically. If it did so immediately after installation, settings and assets added later would disappear at reboot. The persistent partition or external storage also depends on the SD card layout and the user's storage needs. Having the installer choose and move data could hide existing files or cause capacity and boot-time mount failures.

If you do not plan to configure persistent storage, leave OverlayFS disabled. If you want to use it, follow these steps:

1. Run `install.sh` with OverlayFS disabled and verify audio, the Web UI, MIDI, Bluetooth, and the TUI.
2. Prepare a writable separate partition or external storage for data. Configure it to mount reliably at boot using its UUID or another stable identifier in `/etc/fstab`. The device path and UUID differ by system.
3. Copy the data you want to keep from `~/.config/aif-pedalboard/` and/or `/var/lib/aif-pedalboard/assets/` to the persistent storage. Connect the original paths to those locations with bind mounts or symlinks, and make sure the mounts are available before AIFPB user services start. If you change the asset path, update `AIFPB_ASSET_DIR` in `audio-interface.env` as well.
4. Reboot once with OverlayFS disabled and verify that settings, presets, models, and IRs can be read and written. Then enable OverlayFS, reboot, and verify that the data remains available.
5. Open Raspberry Pi OS configuration and select `4 Performance Options > P2 Overlay File System` to enable Overlay File System. Leave boot partition write protection disabled. Reboot to apply the setting.

For a simple setup without persistent storage, run `aif-pedalboard-overlay-mode off` and reboot before making settings or asset changes you want to keep. Enable OverlayFS again after those changes.

Check the status with:

```sh
aif-pedalboard-overlay-mode status
```

The `aif-pedalboard-overlay-mode on` and `off` commands change the boot setting and ask whether to reboot in an interactive terminal. The change takes effect after reboot. Before updating packages or code, run `off` and reboot; after the update, run `on` again.

If OverlayFS is enabled without a persistent data mount, changes in RAM are lost even after an unexpected power loss. Keep a separate backup of important presets and assets.

## References

- [Raspberry Pi Imager documentation](https://www.raspberrypi.com/documentation/computers/imager.html)
- [Raspberry Pi OS documentation](https://www.raspberrypi.com/documentation/computers/os.html)
- [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md)
- Debian Trixie packages: [libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev), [lv2-dev](https://packages.debian.org/trixie/lv2-dev), and [lilv-utils](https://packages.debian.org/trixie/lilv-utils)
