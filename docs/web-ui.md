# Web UI User Guide

The AIF Pedalboard Web UI lets you select presets, operate effects, and configure the audio loops. Open `http://<Pi hostname>.local:8080/` or the Pi's IP address from a browser on the same LAN.

## Reading the screen

The status at the top shows `ONLINE` when a preset is active. `WAITING` means the UI has not received preset state yet, such as during startup. If it stays on `WAITING`, check the JACK and Carla services.

The board shows the signal path from inputs through effects to the outputs. The preset list is on the right; on narrow screens, open it with `☰ Presets`. The active preset is highlighted.

## Selecting a preset

Select a preset by name from the list. Each preset shows the input mode:

- `EFFECT`: send the signal through the effect chain.
- `BYPASS`: route the signal to the output without the effect chain.
- `MUTE`: mute the input.

When both inputs are set to `EFFECT`, they feed the same effect chain.

## Operating effects

Press an effect card to toggle it on or off. Press its gear button to open its settings. When the effect is available, settings can be auditioned on the active preset. `Bypass for comparison` temporarily bypasses the effect for A/B comparison.

Use `Model` and `Cab IR` to select the NAM model and cabinet impulse response. The NAM folder list filters the model choices. Open the hamburger menu and choose **Assets and FX management** to upload a `.nam` file or a WAV Cab IR from the browser. Files are stored in the configured `AIFPB_ASSET_DIR` under `NeuralAmpModels/` or `CabIR/`; existing filenames are not overwritten. You can still copy reverb IR files to `ReverbImpulseFiles/` manually. The installer makes the ToobAmp factory `Modern UK 001.wav` IR available.

The asset and FX management dialog also lists compatible LV2 effects already installed on the Pi. Choose one and select **Add FX to Carla** to register it in the Carla project. Carla restarts briefly, then the plugin appears in the preset editor's FX slots. This action registers an installed plugin; it does not download or install plugin packages. With OverlayFS enabled, store uploaded assets on persistent storage if they must survive reboot.

When TooB Tuner, TooB One-Button Looper, or TooB 4Looper is selected and enabled in the current preset, the status panel displays the tuner's detected note and pitch offset, or the looper record/play state and loop position. The monitor is hidden when the plugin is not selected or is off. Values come from Carla's OSC parameter notifications. These monitors do not replace the plugin's audio or MIDI routing.

Open the hamburger menu to reach asset and FX management, **AIF Channel Assignments**, **MIDI Settings**, or **TUI Display Settings**. MIDI Settings selects which MIDI channels AIFPB accepts Program Change messages from; all 16 channels are enabled by default. It also lets you route a detected MIDI controller output to a Carla MIDI input, such as the MIDI input on TooB One-Button Looper. The Program Change channel filter applies only to preset selection; MIDI routes pass all messages from their selected source. The ALSA-to-JACK bridge exposes hardware MIDI ports automatically, and saved routes reconnect when JACK or Carla restarts. Saving a changed Program Change channel selection restarts the MIDI service; saving a route applies it automatically. TUI Display Settings can enable or disable the on-device display and select automatic or custom terminal rows and columns. Saving changed TUI settings automatically restarts the display service. Assign a function to each detected physical capture and playback channel. `Input1` is required; choose either `Main Output (Mono)` or both `Main Output (L)` and `(R)`. Each Loop SEND needs its matching RETURN, and the current audio engine supports up to two mono Loops. Other detected channels can remain unused. Playback assignments also include `Input1 Bypass`, `Input2 Bypass`, and `Input1 + Input2 Bypass`. These are direct monitor outputs that remain connected even when the preset input mode is `Mute`. Defaults use a mono main output and Loop1 on 2-in/2-out and 4-in/2-out interfaces; 4-in/4-out and larger interfaces use stereo main output and mono Loop1 and Loop2, with extra channels unused. Saving a changed map restarts the audio engine and Carla. On a narrow screen, use `‹` and `›` beside the current preset to select the previous or next registered preset. Enable **Show ±10 preset buttons** in the menu to display `«` and `»`, which move ten registered presets at a time. This display preference is saved in the browser.

The gear button on a loop card configures CH3 or CH4:

- `Insert`: send audio out and use the signal returned to the input.
- `Parallel Mix`: blend the original signal with the RETURN signal. 0% is original only; 100% is RETURN only.
- `Send + Thru`: send audio out while passing the original signal onward.
- `Invert return phase`: invert the RETURN signal's phase. This option is unavailable in `Send + Thru` mode.

## Editing and saving presets

Press the gear button at the top of the board to open the editor. Choose a saved preset with `Copy from` to copy its entire settings into the draft and temporarily apply its sound. The destination preset number stays unchanged. Changing only the destination number does not block source selection. The current preset shows `*` in the list when its live settings differ from the saved preset. If you change the source while the draft has unsaved edits, the UI asks before discarding them. Then set the preset number and name, input modes, model, Cab IR, FX1–FX3, effect order, and each effect's on/off state. Use `← Next` and `Previous →` on the effect cards to change their order. FX3 stays last.

Supported changes can be auditioned immediately. `Back` restores the previous sound and exits without saving. `Save and apply` saves and applies the changes. Saving to another number creates a copy; selecting a number already in use asks before overwriting it.

In an effect settings dialog, adjust parameters with sliders or number fields. The ↺ button resets an item to its default. Supported effects also let you save named pedal settings, load them later, or delete them.

## Preloading presets

Open `Preload presets` to choose which presets load at startup. Check the presets you want, then use ↑/↓ to set priority. Up to twelve distinct NAM models and twelve distinct Cab IRs can be preloaded. Loaded presets show `Loaded`.

- `Save only` saves the priority list. It takes effect at the next Carla start or reload.
- `Save and reload` saves the list and reloads Carla. Audio stops for a few seconds during the reload.

## Appendix: TUI and the local display

Pressing `q` in the on-device TUI exits only the display program and leaves tty2 blank. Starting the service switches to tty2 automatically and shows the TUI again. To restart it over SSH, run:

```sh
sudo systemctl start "aif-pedalboard-display@$(id -un).service"
```

To return tty2 to a login prompt after exiting the TUI, run:

```sh
sudo systemctl start getty@tty2.service
```

The regular login terminal remains on tty1. Press `Ctrl` + `Alt` + `F1` on the device keyboard to switch to tty1.

The audio and Web UI services keep running after the TUI exits.

For switching to standard Carla or PiPedal and for remote Carla GUI access, see the [operation guide](advanced-operation.md).
