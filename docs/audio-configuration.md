# Audio Interface and Global Configuration

[日本語](audio-configuration-ja.md) | English

## Current behavior

Connect the intended USB Audio Interface before running `install.sh`. The installer scans ALSA for full-duplex cards and writes `~/.config/aif-pedalboard/audio-interface.env`. If multiple candidates are present, it asks which one to use.

The current system does not automatically adapt to an interface being unplugged or replaced. It reads the configured ALSA card ID and JACK settings. In the Web UI, assign each detected capture and playback channel to a function. Input1 is required; Input2 is optional. Main output can be mono or stereo. A Loop SEND and its matching RETURN must both be assigned. The current audio engine supports two mono Loops; additional channels can remain unused. Playback can also be assigned to Input1 Bypass, Input2 Bypass, or Input1 + Input2 Bypass. These direct monitor routes stay connected even when the preset input mode is Mute. Defaults select Main Output (Mono) and Loop1 for 2-in/2-out and 4-in/2-out interfaces. For 4-in/4-out and larger interfaces, defaults select stereo main output and mono Loop1 and Loop2, leaving extra channels unused.

At startup, AIFPB creates a default channel assignment when the configured interface changes. If a saved assignment has no Input1 or no valid Main Output, AIFPB restores the default assignment for the detected channel counts. Check **AIF Channel Assignments** in the Web UI if JACK ports exist but there is no audio.

## Change the AIF after installation

1. Stop the AIFPB engine before disconnecting the current device:

   ```sh
   systemctl --user stop aif-pedalboard.service
   ```

2. Connect the replacement AIF and check that ALSA sees it:

   ```sh
   cat /proc/asound/cards
   ```

3. Regenerate the audio interface settings. The helper selects the only full-duplex card, or prompts when there are several. `--force` backs up the current settings next to the file before replacing them and keeps the existing asset directory:

   ```sh
   aif-pedalboard-configure-audio-interface --force
   ```

4. Review `~/.config/aif-pedalboard/audio-interface.env`. If needed, adjust sample rate, buffer size, periods, or asset root.
5. Restart the engine and the TUI so both services read the updated file:

   ```sh
   systemctl --user restart aif-pedalboard.service
   sudo systemctl restart "aif-pedalboard-display@$(id -un).service"
   ```

This procedure updates the device ID and JACK parameters. When the configured ALSA card ID changes, AIFPB creates a default channel assignment for the detected channel counts. Review it in the Web UI hamburger menu's **AIF Channel Assignments** page and adjust the supported input, output, and SEND/RETURN functions as needed. It does not add support for more than two mono Loops or change the TUI layout.

## Global settings direction

Hardware and display options should be global settings, separate from per-preset effect choices and knob values. A future Web UI settings page should cover:

- Audio device selection, connection status, sample rate, buffer size, and period count.
- Configurable input and output counts and modes such as mono, stereo, and effect/bypass.
- Configurable SEND/RETURN channel pairs and loop counts.
- Configurable effect and loop counts, with validation against the available AIF channels and Carla ports.
- Adaptive TUI layout selection for terminal sizes beyond the existing rows/columns override.

The system should re-detect devices at startup and report a missing or changed device. It should not silently switch to an arbitrary interface when several are attached. A settings page can offer a confirmed replacement and show which routes will be available. Hot-plug recovery can be added after the initial device-selection flow is reliable.

The signal-chain editor should distinguish **Add pedal** from **Add splitter**. A pedal is a serial effect or external SEND/RETURN node. A splitter creates parallel branches that can contain other pedals or external effects and then merge with an adjustable mix. The current external Loop has a continuous dry/RETURN blend, but it is not yet a general parallel-routing facility.

## TUI layout direction

The current TUI uses a 100 by 30 character layout for an 800×480 display. **TUI Display Settings** can disable the display service or override its terminal rows and columns; custom dimensions are applied when the service starts. Adaptive layouts for different terminal sizes remain future work. A compact layout for terminals below 100×30 should show the active preset, input/output mode, and a short effects chain. When the configured number of effects or loops exceeds the available width, the UI should wrap, paginate, or scroll instead of drawing outside its frame.

Support for more than two mono Loops, hot-plug behavior, and responsive TUI layouts remain design goals. The Web UI now assigns supported functions to detected physical channels, while the number and type of supported processing blocks remain fixed.
