# Gross Beat presets

Turns Gross Beat presets from FL Studio (`.fst`) into banks (`.fxb`) for the Gross Beat plugin, so you can use them in Ableton or any other
program that runs it.

1. Open the **Presets** tab and drop a folder, a zip or single `.fst` files.
2. Under **Presets go**, choose **Into Gross Beat banks (.fxb)**.
3. Click **Save as .fxb**. They land in your Downloads folder, unless you type another one.
4. In the plugin, click the menu in the bar at the bottom, choose **Load VST preset/bank** and pick a bank.

- **Every preset is a bank of its own,** because the plugin holds one at a time: 36 time slots, 36 volume slots and its settings.
- **Mixer presets** work too. Each Gross Beat in them becomes a bank, and the other effects are left out.
- **Repeats** and presets for other plugins are left out, so you can drop a whole kit folder.
- **Your `.fst` files** aren't changed.

## Good to know

You need your own registered copy of the Gross Beat VST from [Image-Line](https://www.image-line.com/vst-downloads), which is for Windows. The
trial version doesn't load banks that it can't tell came from a registered copy, and PostProcess doesn't claim that they did.

Image-Line doesn't document this format. PostProcess follows how the plugin itself reads it. If a bank doesn't open, please
[report it](https://github.com/pikruse/postprocess/issues).
