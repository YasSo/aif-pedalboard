# Audio Interface and Global Configuration

[日本語](audio-configuration-ja.md) | English

## Current behavior

Connect the intended USB Audio Interface before running `install.sh`. The installer scans ALSA for full-duplex cards and writes `~/.config/aif-pedalboard/audio-interface.env`. If multiple candidates are present, it asks which one to use.

The current system does not automatically adapt to an interface being unplugged or replaced. It reads the configured ALSA card ID and JACK settings. The existing board and routing code assumes two instrument inputs, stereo main output, and two external loop pairs on channels 3 and 4. A device with fewer channels may not support the current routing; extra channels are not automatically assigned.

## Change the AIF after installation

1. Stop the AIFPB engine before disconnecting the current device:

   ```sh
   systemctl --user stop aif-pedalboard.service
   ```

2. Connect the replacement AIF and check that ALSA sees it:

   ```sh
   cat /proc/asound/cards
   ```

3. Regenerate the audio interface settings. The helper selects the only full-duplex card, or prompts when there are several. `--force` backs up the current settings next to the file before replacing them:

   ```sh
   aif-pedalboard-configure-audio-interface --force
   ```

4. Review `~/.config/aif-pedalboard/audio-interface.env`. If needed, adjust sample rate, buffer size, periods, or asset root.
5. Restart the engine and the TUI so both services read the updated file:

   ```sh
   systemctl --user restart aif-pedalboard.service
   sudo systemctl restart "aif-pedalboard-display@$(id -un).service"
   ```

This procedure updates the device ID and JACK parameters. It does not change input/output counts, map SEND/RETURN jacks, resize the effects chain, or change the TUI layout. Those settings need a broader configuration feature.

## Global settings direction

Hardware and display options should be global settings, separate from per-preset effect choices and knob values. A future Web UI settings page should cover:

- Audio device selection, connection status, sample rate, buffer size, and period count.
- Number and mapping of input channels.
- Number and mapping of output channels, with explicit modes such as mono, stereo, and effect/bypass.
- SEND/RETURN channel pairs for each enabled external loop.
- Configurable effect and loop counts, with validation against the available AIF channels and Carla ports.
- TUI enablement and display layout selection.

The system should re-detect devices at startup and report a missing or changed device. It should not silently switch to an arbitrary interface when several are attached. A settings page can offer a confirmed replacement and show which routes will be available. Hot-plug recovery can be added after the initial device-selection flow is reliable.

## TUI layout direction

The current TUI assumes the 100 by 30 character layout used by an 800×480 display. Future layouts should be selected by available terminal rows and columns, not only by monitor pixel resolution. A compact layout for terminals below 100×30 should show the active preset, input/output mode, and a short effects chain. When the configured number of effects or loops exceeds the available width, the UI should wrap, paginate, or scroll instead of drawing outside its frame. The display service should also be independently configurable so headless systems can disable it.

These global settings, channel mappings, hot-plug behavior, and responsive TUI layouts are design goals; they are not implemented yet.
