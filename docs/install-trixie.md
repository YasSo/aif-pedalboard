# Installing Raspberry Pi OS Trixie and AIF Pedalboard

## Target and notes

This guide covers a Raspberry Pi 4 Model B running 64-bit Raspberry Pi OS Trixie. The confirmed audio interface is the Komplete Audio 6 Mk1.

## Prepare Raspberry Pi OS

1. Open Raspberry Pi Imager and select **Raspberry Pi 4** under **Device**.
2. Under **OS**, choose **Raspberry Pi OS (other)**, then **Raspberry Pi OS Lite (64-bit)**. Choose **Raspberry Pi OS (64-bit)** if you need the desktop. Both are based on Trixie.
3. Select the SD card under **Storage**. Writing the image erases the selected card, so check the device and capacity.
4. In OS customisation, set the hostname, username and password, locale, network, and SSH. Enter a hostname such as `aifpb` without `.local`. Raspberry Pi Connect is optional and is not required for AIFPB or SSH.
5. Save the settings, write the OS, insert the card into the Pi, and boot it.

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

OverlayFS redirects writes to the root filesystem into a temporary area in RAM and discards them at reboot or power-off. It can reduce writes to the SD card in write-heavy use and prevent runtime changes and temporary files from carrying over to the next boot. After an unexpected power loss, the protected root filesystem returns to its startup state.

For a pedalboard installation where power may be switched off without entering a shutdown command, we recommend enabling OverlayFS to protect the root filesystem. The OS and AIFPB programs are not normally rewritten during use, which helps the system return to a bootable state after power loss. For a fixed installation, you can also enable boot partition write protection in `raspi-config`; use `raspi-config` to switch OverlayFS in that case. OverlayFS is not a backup and does not protect against SD card or hardware failure. It also cannot protect writes in progress to persistent USB storage or a separate data partition; those files can still be damaged or lose recent changes if power is removed during a write. See the [official Raspberry Pi explanation](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system).

### Operation choices

You only need to partition the SD card when you want a persistent data area on that same card, outside the OverlayFS. AIFPB supports these operating choices:

| Operation | Protection and persistence | Difficulty |
| --- | --- | --- |
| Default, immediately after `install.sh` | OverlayFS is off. The root filesystem, AIFPB settings, and assets are saved to the SD card normally | Basic |
| OverlayFS only | Root changes are discarded at reboot. You can edit presets or add NAM / IR files while running, but those changes will not survive reboot | Basic |
| OverlayFS + USB storage (recommended for pedalboard use) | Root is protected. AIFPB settings, presets, and NAM / IR files placed on USB storage survive reboot after configuring the mount and AIFPB paths | Intermediate |
| Partitioned SD card + OverlayFS | Root is protected. AIFPB settings, presets, and NAM / IR files placed on a separate partition survive reboot. Requires pre-boot setup and partition work | Advanced |

Here, “protected” means changes to the root filesystem do not survive reboot. Boot partition write protection is a separate setting. You can enable it separately in `raspi-config`, including when using OverlayFS alone. Keep it disabled if you use `aif-pedalboard-overlay-mode on/off`, because those commands need to write to the boot partition.

If you will not change presets or add models, OverlayFS alone can be used. If you want preset changes and added NAM / IR files to survive reboot, use USB storage or a separate SD card partition. When writing to persistent storage, shut down normally whenever practical.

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

If power is removed while persistent storage is being written, the file being written may be damaged. Presets are therefore stored as small JSON files, one per preset number, limiting damage to a single preset. Writes complete a temporary file before replacing the target, and readers validate file format and contents. Each preset keeps its previous known-good copy on persistent storage; the initial presets in the protected area are the final recovery source. Those initial presets do not include the latest user changes, so important settings and presets should also be backed up to separate media.

An existing `~/.config/aif-pedalboard/board.json` is migrated to per-number files on first startup and removed after the migrated files are validated. If migration fails, the original file remains so the migration can be retried. A damaged preset is restored from its previous copy; if that copy is also unusable, AIFPB restores the protected initial preset for that number. This does not protect against failure of the persistent storage or the entire SD card.

### Before enabling OverlayFS

`install.sh` does not enable OverlayFS or change SD card partitions automatically. It runs while booted from the SD card, so it cannot safely shrink the active root partition offline. The split between OS and data storage also depends on SD card capacity and the models/IRs the user wants to store.

### Split the SD card before first boot

Raspberry Pi Imager does not have a partition editor, but you can stop the root partition from auto-expanding and split the card from a Linux computer before the first boot. Trixie's first-boot root expansion is triggered by the standalone `resize` argument in the boot `cmdline.txt`. Removing that argument before first boot suppresses the automatic partition expansion. See the [Trixie expansion code](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early) and a [maintainer-tested example](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103).

1. Write Trixie Lite with Raspberry Pi Imager and set the required Customisation values. Before booting the Pi, inspect the SD card's boot volume. Confirm that `user-data` contains the expected hostname and other settings. If the values are absent, resolve the Imager customisation write before partitioning.
2. On the Mac, open `cmdline.txt` in the boot volume and remove only the standalone word `resize`. Keep the file on one line and leave `root=...` and all other arguments unchanged. The boot volume name varies by system. If `resize` is not present, stop rather than guessing which other argument to edit.
3. Connect the SD card to a Linux computer and launch [GParted](https://gparted.org/). Identify the card by capacity and device name, select the SD card, and unmount its boot and root partitions if mounted.
4. Leave the small FAT boot partition unchanged. Select the large ext4 root partition and use **Partition > Resize/Move** to set the desired OS capacity. Reserve enough room for the OS, AIFPB, and updates. Create a new ext4 partition in the unallocated space after root and label it `AIFPB_DATA`. Do not move the root partition's start.
5. Review the target disk and pending changes before applying; partition changes can cause data loss or make the system unbootable. Confirm that boot, root, and data partitions appear, then safely eject the SD card. See the [GParted Resize/Move instructions](https://gparted.org/display-doc.php?lang=&name=help-manual).
6. Return the card to the Pi and boot it for the first time. Verify the selected hostname, user, network, and SSH settings. If the hostname remains `raspberrypi` or no settings were applied, investigate the Imager/Trixie first-boot configuration. Raspberry Pi Connect is not required. Check the new data partition UUID with:

   ```sh
   lsblk -f
   ```

7. On the Pi, create a mount point and add an `/etc/fstab` entry using the new partition's UUID. Replace `<UUID>` with the value shown by `lsblk -f`.

   ```sh
   sudo mkdir -p /srv/aif-pedalboard
   sudoedit /etc/fstab
   ```

   Add this line:

   ```fstab
   UUID=<UUID>  /srv/aif-pedalboard  ext4  defaults  0  2
   ```

   Save the file and verify the mount:

   ```sh
   sudo mount -a
   findmnt /srv/aif-pedalboard
   df -h /srv/aif-pedalboard
   ```

   If the mount fails, keep OverlayFS disabled and correct the UUID or filesystem type in `/etc/fstab`. Only place AIFPB data on this partition after `mount -a` succeeds and `findmnt` shows the new data partition.

8. Run `install.sh` and copy the settings and assets you want to keep from `~/.config/aif-pedalboard/` and/or `/var/lib/aif-pedalboard/assets/` to the persistent partition. Connect the original paths to those locations with bind mounts or symlinks and make sure they are mounted before AIFPB user services start. If you change the asset path, update `AIFPB_ASSET_DIR` in `audio-interface.env`.
9. Reboot with OverlayFS disabled and verify settings, presets, models, and IRs can be read and written. Then enable OverlayFS and reboot again to verify the data remains available.
10. Open Raspberry Pi OS configuration and select `4 Performance Options > P2 Overlay File System` to enable Overlay File System. This menu lets you choose root OverlayFS and boot partition write protection separately. Leave boot partition write protection disabled if you plan to use `aif-pedalboard-overlay-mode on/off`. If you enable boot protection, use `raspi-config` to switch OverlayFS as well. Reboot to apply the settings.

If you do not plan to configure persistent storage, leave OverlayFS disabled. The installer does not choose a partition size or move user data because those choices depend on the SD card and the files to preserve. For USB storage, identify its existing filesystem and device ID, configure a stable UUID-based `/etc/fstab` mount, and follow steps 8–10 above.

For a simple setup without persistent storage, run `aif-pedalboard-overlay-mode off` and reboot before making settings or asset changes you want to keep. Enable OverlayFS again after those changes.

Check the status with:

```sh
aif-pedalboard-overlay-mode status
```

The `aif-pedalboard-overlay-mode on` and `off` commands modify `/boot/firmware/cmdline.txt`. They cannot do so while the boot partition is write-protected, and they do not change the boot protection setting itself. If you keep boot protection enabled, use `raspi-config` at `4 Performance Options > P2 Overlay File System` to switch root OverlayFS. If you use the helper with boot protection disabled, the boot files are not protected from accidental changes. Boot protection can be disabled temporarily for firmware or boot configuration updates, then enabled again.

In an interactive terminal, the helper asks whether to reboot. Changes take effect after reboot. Before updating packages or code, turn root OverlayFS off and reboot. If boot protection is enabled, also disable it in `raspi-config` before updating boot files. Restore the protection settings after the update according to the selected operation method.

If OverlayFS is enabled without a persistent data mount, changes in RAM are lost even after an unexpected power loss. Keep a separate backup of important presets and assets.

## References

- [Raspberry Pi Imager documentation](https://www.raspberrypi.com/documentation/computers/imager.html)
- [Raspberry Pi OS documentation](https://www.raspberrypi.com/documentation/computers/os.html)
- [Carla INSTALL.md](https://github.com/falkTX/Carla/blob/main/INSTALL.md)
- Debian Trixie packages: [libjack-jackd2-dev](https://packages.debian.org/trixie/libjack-jackd2-dev), [lv2-dev](https://packages.debian.org/trixie/lv2-dev), and [lilv-utils](https://packages.debian.org/trixie/lilv-utils)
