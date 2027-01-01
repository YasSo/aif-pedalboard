# OverlayFS operation and storage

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

The installer uses `/srv/aif-pedalboard` as persistent storage when it is mounted during installation. Set `AIFPB_DATA_DIR` to another mounted USB or data filesystem to use a different location. Without a mounted data filesystem, the installer uses the normal root-filesystem paths below.

The repository's default paths are:

| AIFPB contents | Path | With standard OverlayFS enabled |
| --- | --- | --- |
| Application code and DSP executable | `/usr/local/lib/aif-pedalboard/` | Protected; turn OverlayFS off and reboot before updating |
| Shared Carla template | `/usr/local/share/aif-pedalboard/` | Protected |
| User settings, Carla project, and presets | `~/.config/aif-pedalboard/` (or `<data mount>/config/` when configured) | Protected without a data mount; persistent when stored on the mounted data filesystem |
| NAM, additional Cab IR, and reverb IR files | `/var/lib/aif-pedalboard/assets/` (or `<data mount>/assets/` when configured) | Protected without a data mount; persistent when stored on the mounted data filesystem |
| Helper commands | `~/bin/` | Protected |
| OS and systemd settings | `/etc/` and other paths on root | Protected |
| Boot files | `/boot/firmware/` | Separate setting; enabling boot partition write protection prevents edits |

Without a mounted data filesystem, AIFPB settings and audio assets remain on the root filesystem. With OverlayFS enabled, their changes are discarded at reboot.

### Share NAM and IR files with PiPedal

The installer shares the `NeuralAmpModels`, `CabIR`, and `ReverbImpulseFiles` directories between AIFPB and PiPedal. PiPedal's corresponding paths under `/var/pipedal/audio_uploads/` link to AIFPB's asset directory. Existing PiPedal files are copied into the shared directories, and the original directories are retained with an `.aif-pedalboard-backup` suffix. The Pi user is added to PiPedal's upload group when that group is available so both applications can read and write shared files; reboot after installation to apply the new group membership.

With OverlayFS disabled and no data mount, the shared files are stored on the root filesystem and survive normal reboots. With OverlayFS enabled and no data mount, file changes are temporary and are discarded at reboot. For persistent shared files, mount a writable USB or data partition before installation. The default data mount is `/srv/aif-pedalboard`; for another mount, run `AIFPB_DATA_DIR=/path/to/mount sh install.sh`. The installer places AIFPB settings and shared assets under the mounted filesystem and points both applications at the shared assets.

LV2 plugin binaries are not stored in the shared asset directory. Install or update plugin packages with OverlayFS disabled, then reboot. AIFPB's Carla project and preset configuration are stored with the AIFPB settings, so they persist when the settings directory is on the data mount.

If power is removed while persistent storage is being written, the file being written may be damaged. Presets are therefore stored as small JSON files, one per preset number, limiting damage to a single preset. Writes complete a temporary file before replacing the target, and readers validate file format and contents. Each preset keeps its previous known-good copy on persistent storage; the initial presets in the protected area are the final recovery source. Those initial presets do not include the latest user changes, so important settings and presets should also be backed up to separate media.

An existing `~/.config/aif-pedalboard/board.json` is migrated to per-number files on first startup and removed after the migrated files are validated. If migration fails, the original file remains so the migration can be retried. A damaged preset is restored from its previous copy; if that copy is also unusable, AIFPB restores the protected initial preset for that number. This does not protect against failure of the persistent storage or the entire SD card.

### Before enabling OverlayFS

`install.sh` does not enable OverlayFS or change SD card partitions automatically. It runs while booted from the SD card, so it cannot safely shrink the active root partition offline. The split between OS and data storage also depends on SD card capacity and the models/IRs the user wants to store.

### Split the SD card before first boot

Raspberry Pi Imager does not have a partition editor, but you can stop the root partition from auto-expanding and split the card from a Linux computer before the first boot. Trixie's first-boot root expansion is triggered by the standalone `resize` argument in the boot `cmdline.txt`. Removing that argument before first boot suppresses the automatic partition expansion. See the [Trixie expansion code](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early) and a [maintainer-tested example](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103).

1. Write Trixie Lite with Raspberry Pi Imager and set the required Customisation values. Do not boot the Pi yet.
2. On macOS, open `/Volumes/bootfs/cmdline.txt`. On Windows, open `cmdline.txt` in the boot volume shown in File Explorer; it is commonly labeled `bootfs` and assigned a drive letter such as `E:`. On Linux, use the mounted boot volume's path. Remove only the standalone word `resize`. Keep the file on one line and leave `root=...` and all other arguments unchanged. If `resize` is not present, stop rather than guessing which other argument to edit.
3. Connect the SD card to a Linux computer and launch [GParted](https://gparted.org/). A Linux virtual machine can also be used, such as Linux running in UTM on macOS or WSL on Windows, as long as the SD card reader is passed through to the virtual environment and the guest can access the card as a block device. In GParted, use the device selector in the upper-right corner. For example, if the SD card is 32 GB and appears as `/dev/sdb`, select that device and confirm its capacity before making changes. The device name can differ (`/dev/sdX` or `/dev/mmcblkX`); never assume the example name is correct. Unmount the card's boot and root partitions if they are mounted.
4. Leave the small FAT boot partition unchanged. Select the large ext4 root partition and choose **Partition > Resize/Move**. For example, on a 32 GB card you might leave about 16 GiB for root (OS, AIFPB, and future updates), leaving the remaining space for data. In the resize dialog, keep the root partition's start position unchanged and reduce its end position to leave unallocated space after it. Then select that unallocated space, choose **New**, create an ext4 partition using the remaining space, and set its label to `AIFPB_DATA`. These sizes are examples; choose a root size that leaves room for the OS, AIFPB, updates, and packages you plan to install.

#### Command-line example (Linux)

The following example uses `lsblk`, `parted`, and `resize2fs` instead of GParted. Run the shell blocks in the same terminal so the variables remain set. Device names are examples: identify the SD card by its removable-device model and capacity, then substitute the actual paths. Never copy `/dev/sdX` literally or assume the card is `/dev/sdb`.

```sh
sudo lsblk -e7 -o NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,MODEL,TRAN,MOUNTPOINTS
```

For example, a USB card reader might appear as a 29.7G disk `/dev/sdb`, with `/dev/sdb1` as a 512M `vfat` `bootfs` partition and `/dev/sdb2` as an `ext4` root partition. A built-in reader may use a name such as `/dev/mmcblk0` and partitions such as `/dev/mmcblk0p1` and `/dev/mmcblk0p2`. Confirm the disk capacity and both partition filesystems before proceeding. Set all four variables below to match the output; this example assumes root is partition 2 and the new data partition will be partition 3:

```sh
DISK=/dev/sdb
BOOT_PART=/dev/sdb1
ROOT_PART=/dev/sdb2
ROOT_NUM=2
DATA_PART=/dev/sdb3
sudo parted "$DISK" unit GiB print free
```

Check that `ROOT_PART` is the large ext4 partition and that it currently ends before the example 16 GiB boundary. If it already extends past that point, do not use the commands below as written: shrinking an ext4 filesystem requires a different order. If `MOUNTPOINTS` in the `lsblk` output is non-empty, unmount the mounted partition(s). The command below assumes both are mounted; if only one is mounted, pass only that path, and skip `umount` if neither is mounted. Then check the root filesystem:

```sh
# Example when both partitions are mounted; adjust the paths as described above.
sudo umount "$BOOT_PART" "$ROOT_PART"
sudo e2fsck -f "$ROOT_PART"
```

The following `parted` commands change the partition table immediately; there is no later Apply step. Recheck `DISK`, `ROOT_NUM`, and the printed free space before running them. They extend root to the example end position and create the data partition in the remaining space. Keep the root partition's start position unchanged:

```sh
sudo parted --script "$DISK" unit GiB resizepart "$ROOT_NUM" 16GiB
sudo parted --script "$DISK" unit GiB mkpart primary ext4 16GiB 100%
sudo parted "$DISK" unit GiB print free
```

After verifying the printed layout shows the root partition ending at about 16 GiB and a new partition after it, grow the root filesystem and format only the new data partition:

```sh
sudo partprobe "$DISK"
sudo resize2fs "$ROOT_PART"
sudo mkfs.ext4 -L AIFPB_DATA "$DATA_PART"
sudo lsblk -f "$DISK"
```

The 16 GiB boundary and partition numbers are illustrative. Use the root partition number and paths shown by `lsblk`/`parted`, and make sure the new partition path is correct before running `mkfs.ext4`; formatting erases the selected partition.

5. Before continuing, confirm that the selected device is the SD card and that boot, root, and data partitions appear. In GParted, review the pending operations before applying them; partition changes can cause data loss or make the system unbootable. The command-line method applies changes immediately, so inspect the printed layout before safely ejecting the card. See the [GParted Resize/Move instructions](https://gparted.org/display-doc.php?lang=&name=help-manual).
6. Return the card to the Pi and boot it for the first time. Verify the selected hostname, user, network, and SSH settings. Check the new data partition UUID with:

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

   Save the file, reload systemd's generated mount units, and verify the mount:

   ```sh
   sudo systemctl daemon-reload
   sudo mount -a
   findmnt /srv/aif-pedalboard
   df -h /srv/aif-pedalboard
   ```

   If the mount fails, keep OverlayFS disabled and correct the UUID or filesystem type in `/etc/fstab`. Only place AIFPB data on this partition after `mount -a` succeeds and `findmnt` shows the new data partition.

8. With OverlayFS still disabled and `/srv/aif-pedalboard` mounted, clone the repository if you have not already done so and install AIFPB. The installer detects this mount, places settings and shared assets on it, and connects PiPedal's NAM / IR upload folders to the same asset directories:

   ```sh
   sudo apt-get update
   sudo apt-get install -y git
   if [ ! -d "$HOME/aif-pedalboard/.git" ]; then
       git clone --branch main https://github.com/YasSo/aif-pedalboard.git "$HOME/aif-pedalboard"
   fi
   cd "$HOME/aif-pedalboard"
   sh install.sh
   ```

   Existing AIFPB configuration and assets are copied without overwriting files already on the data partition. The previous settings directory is retained as `~/.config/aif-pedalboard.rootfs-backup`; PiPedal's previous upload directories are retained with an `.aif-pedalboard-backup` suffix. Confirm the mount, settings link, and shared asset link before rebooting:

   ```sh
   findmnt /srv/aif-pedalboard
   readlink -f "$HOME/.config/aif-pedalboard"
   grep '^AIFPB_ASSET_DIR=' "$HOME/.config/aif-pedalboard/audio-interface.env"
   readlink -f /var/pipedal/audio_uploads/NeuralAmpModels
   ```

   Keep OverlayFS disabled until the next step verifies the persistent paths.
9. Reboot with OverlayFS disabled and verify settings, presets, models, and IRs can be read and written. Then enable OverlayFS and reboot again to verify the data remains available.
10. Open Raspberry Pi OS configuration and select `4 Performance Options > P2 Overlay File System` to enable Overlay File System. This menu lets you choose root OverlayFS and boot partition write protection separately. Leave boot partition write protection disabled if you plan to use `aif-pedalboard-overlay-mode on/off`. If you enable boot protection, use `raspi-config` to switch OverlayFS as well. Reboot to apply the settings.

If you do not plan to configure persistent storage, leave OverlayFS disabled for normal saved changes, or enable OverlayFS to discard runtime changes at each reboot. The installer does not choose a partition size or change mounts. For USB storage, identify its existing filesystem and device ID, configure a stable UUID-based `/etc/fstab` mount, then run `AIFPB_DATA_DIR=/path/to/mount sh install.sh` while OverlayFS is disabled.

For a simple setup without persistent storage, run `aif-pedalboard-overlay-mode off` and reboot before making settings or asset changes you want to keep. Enable OverlayFS again after those changes.

Check the status with:

```sh
aif-pedalboard-overlay-mode status
```

The `aif-pedalboard-overlay-mode on` and `off` commands modify `/boot/firmware/cmdline.txt`. They cannot do so while the boot partition is write-protected, and they do not change the boot protection setting itself. If you keep boot protection enabled, use `raspi-config` at `4 Performance Options > P2 Overlay File System` to switch root OverlayFS. If you use the helper with boot protection disabled, the boot files are not protected from accidental changes. Boot protection can be disabled temporarily for firmware or boot configuration updates, then enabled again.

In an interactive terminal, the helper asks whether to reboot. Changes take effect after reboot. Before updating packages or code, turn root OverlayFS off and reboot. If boot protection is enabled, also disable it in `raspi-config` before updating boot files. Restore the protection settings after the update according to the selected operation method.

If OverlayFS is enabled without a persistent data mount, changes in RAM are lost even after an unexpected power loss. Keep a separate backup of important presets and assets.

## References

- [Raspberry Pi Overlay File System documentation](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-overlay-file-system)
- [Trixie first-boot root expansion](https://github.com/RPi-Distro/raspberrypi-sys-mods/blob/pios/trixie/initramfs-tools/scripts/local-premount/resize_early) and [tested partitioning example](https://github.com/RPi-Distro/raspberrypi-sys-mods/issues/103)
- [GParted Resize/Move instructions](https://gparted.org/display-doc.php?lang=&name=help-manual)
