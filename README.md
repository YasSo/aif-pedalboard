# AIF Pedalboard

AIF Pedalboard (AIFPB) uses a USB Audio Interface (AIF) and Carla running on a Raspberry Pi to provide a multi-effects pedalboard for guitar and bass. When the AIF supports multiple channels, its inputs and outputs can be used as SEND/RETURN connections to add external effects to an effects loop. Carla's Patchbay allows the effects order to be rearranged freely. This repository aims to document a reproducible setup, starting with a clean Raspberry Pi OS installation.

The currently confirmed setup is:

- [Native Instruments] Komplete Audio 6 (Mk1) + Raspberry Pi 4 Model B Rev 1.2 (4 GB)

## Project status

This repository is under active development. It includes an integrated installer for Raspberry Pi OS Trixie on ARM64, configurable AIF channel assignments, MIDI Program Change channel filtering and ALSA-to-JACK MIDI routing, TUI enablement and terminal-size settings, service templates, and setup guides. Dynamic loop configuration and adaptive TUI layouts remain in development.

## On-device display

`display.py` targets a 100-column by 30-row terminal on an 800×480 px display. On larger terminals, the 100×30-cell display is centered. **TUI Display Settings** can enable or disable the display and set the terminal size. A simplified layout for smaller terminals remains in development.

## Installation

For Raspberry Pi OS Trixie setup, cloning the repository, and running the integrated installer, see the [Trixie installation guide](docs/install-trixie.md).

For the control page, see the [Web UI user guide](docs/web-ui.md).

For initial AIF selection, changing an interface, and the planned global configuration options, see [Audio Interface and Global Configuration](docs/audio-configuration.md).

For switching between AIFPB, Carla, and PiPedal, and for remote Carla GUI access, see the [operation guide](docs/advanced-operation.md).

```sh
git clone --branch main https://github.com/YasSo/aif-pedalboard.git
cd ~/aif-pedalboard
sh install.sh
```

## Convenience tools

The `install.sh` script in the repository root is the integrated installer. It installs the system environment and user helper commands.

```sh
sh install.sh
```

## Install into the user environment

`packaging/install-user.sh` installs the development and audio packages required on Trixie. If Carla is not installed, it adds the KXStudio repository, checks the package candidate, and installs Carla. It caches and installs the official ARM64 PiPedal `.deb`. It then installs the application under `/usr/local/lib/aif-pedalboard/` and configures settings and NAM / IR storage. When a persistent filesystem such as `/srv/aif-pedalboard` is mounted, settings and assets are stored there and shared with PiPedal's NAM / IR upload folders. Otherwise, the root filesystem is used. PiPedal's `pipedald.service` is stopped and disabled to prevent audio-device conflicts. You can also run this installer by itself:

```sh
sh packaging/install-user.sh
```

The installer requires administrator privileges. Connect the full-duplex ALSA audio interface before running it. Existing settings and assets are preserved; the generated audio-interface settings are backed up when replaced.

`packaging/install-tools.sh` installs the helper commands from `packaging/tools/` into `~/bin/`.

| Command | Purpose |
| --- | --- |
| `aif-pedalboard-overlay-mode` | Show or change the overlayroot boot setting. It asks whether to reboot after changing `on` or `off`. |
| `aif-pedalboard-carla-headless` | Run the Carla project by itself while AIFPB's JACK services are stopped. |
| `aif-pedalboard-loop` | Control the board's external effects loops. |
| `aif-pedalboard-preset` | Manage board presets. |
| `aif-pedalboard-fx` | Inspect, add, or restore LV2 FX definitions in the Carla project. |
| `aif-pedalboard-configure-audio-interface` | Generate `audio-interface.env` from connected full-duplex ALSA cards. |

The initial Carla template is installed at `/usr/local/share/aif-pedalboard/default-jack2.carxp`; the project used at runtime is in `~/.config/aif-pedalboard/default-jack2.carxp`. Set `AIFPB_CARLA_PROJECT` to use a different project. `aif-pedalboard-carla-headless` and `aif-pedalboard-fx` also read the user's `audio-interface.env`. `aif-pedalboard-fx` edits the project and restarts Carla, so save the project before making changes.

To generate only the audio settings, connect a USB audio interface and run `aif-pedalboard-configure-audio-interface`. The default output is `~/.config/aif-pedalboard/audio-interface.env`. Existing files are kept unless `--force` is used; replacing a file saves a timestamped backup first and preserves the current asset directory.

For AIF replacement steps and current channel-mapping constraints, see [Audio Interface and Global Configuration](docs/audio-configuration.md).

The Web UI accepts the active host name, its fully qualified name, `<hostname>.local`, and local IP addresses. To allow additional names, set a comma-separated list such as `AIFPB_ALLOWED_HOSTS=alias.local,192.168.1.20` in `~/.config/aif-pedalboard/audio-interface.env`. Browser update POST requests still require a same-origin check.
