# AIF Pedalboard

[日本語](README.ja.md) | English

AIF Pedalboard (AIFPB) uses a USB Audio Interface (AIF) and Carla running on a Raspberry Pi to provide a multi-effects pedalboard for guitar and bass. When the AIF supports multiple channels, its inputs and outputs can be used as SEND/RETURN connections to add external effects to an effects loop. Carla's Patchbay allows the effects order to be rearranged freely. This repository aims to document a reproducible setup, starting with a clean Raspberry Pi OS installation.

The currently confirmed setup is:

- [Native Instruments] Komplete Audio 6 (Mk1) + Raspberry Pi 4 Model B Rev 1.2 (4 GB)

## Project status

This repository is under active development. Setup automation and support for configurable audio hardware and asset locations are being developed. The current implementation is an initial development baseline and is not yet a general-purpose installation.

## Planned direction

- Keep application code, DSP source, service templates, setup automation, and documentation in this repository.
- Keep user presets and imported models/impulse responses in configurable data directories outside the source tree.
- Make audio device, channel, sample rate, buffer, and asset paths configurable.
- Extend support to audio interfaces beyond the currently confirmed Komplete Audio 6 (Mk1) setup.
- Support clean setup on additional Raspberry Pi generations, including Raspberry Pi 5.
- Treat PiPedal as optional. AIFPB should not depend on PiPedal's directory layout.
- Document manual setup first, then automate stable steps and verify them on a separate clean Raspberry Pi installation.
