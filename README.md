# AIF Pedalboard

AIF Pedalboard (AIFPB) uses a USB Audio Interface (AIF) and Carla running on a Raspberry Pi to provide a multi-effects pedalboard for guitar and bass. When the AIF supports multiple channels, its inputs and outputs can be used as SEND/RETURN connections to add external effects to an effects loop. Carla's Patchbay allows the effects order to be rearranged freely. This repository aims to document a reproducible setup, starting with a clean Raspberry Pi OS installation.

The currently confirmed setup is:

- [Native Instruments] Komplete Audio 6 (Mk1) + Raspberry Pi 4 Model B Rev 1.2 (4 GB)

## Project status

This repository is under active development. It includes an integrated installer for Raspberry Pi OS Trixie on ARM64, configurable AIF channel assignments, MIDI Program Change channel filtering, TUI enablement and terminal-size settings, service templates, and setup guides. Dynamic loop configuration and adaptive TUI layouts remain in development.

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

## Planned direction

- Keep application code, DSP source, service templates, setup automation, and documentation in this repository.
- Keep user presets and imported models/impulse responses in configurable data directories outside the source tree.
- Make audio device, channel mapping, sample rate, buffer, and asset paths configurable.
- Support clean setup on additional Raspberry Pi generations, including Raspberry Pi 5.
- AIFPB should use its own configuration and data directory layout.
- Validate the documented installer on a clean Raspberry Pi installation and record supported hardware combinations.
