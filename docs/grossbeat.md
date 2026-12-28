# Gross Beat presets

Puts Gross Beat presets (`.fst`) into Gross Beat in FL Studio, so you don't have to look for the right folder. A pack gets a section of its
own in the preset list.

1. Open the **Presets** tab and drop a folder, a zip or single `.fst` files.
2. Click **Add presets**. FL Studio can stay open, unless there are ShaperBox presets in it too.
3. In FL Studio, open Gross Beat and right-click the **preset arrows** at the top of its window. The section has the name of the pack. A
   single preset is in the list itself.

If they aren't there yet, restart FL Studio.

- **Each preset is a full bank:** 36 time slots, 36 volume slots and the settings. Opening one replaces what's in that Gross Beat.
- **Mixer presets** work too. Each Gross Beat in them becomes a preset, and the other effects are left out.
- **Repeats,** presets you already have and presets for other plugins are left out, so you can drop a whole kit folder.
- **Your own files** aren't changed, and nothing in FL Studio is overwritten. A different preset with the same name gets a number.
- **On a Mac,** allow access to your Documents folder when macOS asks. FL Studio keeps its presets there.

## To take them out again

Click **Show in Finder** (or **Show in File Explorer**) on the finished pack, and delete its folder. They're in FL Studio's
[user data folder](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/envsettings_files.htm), under
`FL Studio/Presets/Plugin presets/Effects/Gross Beat`.

## For the separate plugin

Image-Line also sold Gross Beat as a VST plugin for other programs on Windows. That one opens banks (`.fxb`), which FL Studio's own Gross Beat
can't.

1. Under **Presets go**, choose **Into .fxb banks for the separate plugin** and click **Save as .fxb**. They land in your Downloads folder,
   unless you type another one.
2. In the plugin, click the menu in the bar at the bottom, choose **Load VST preset/bank** and pick a bank.

You need your own registered copy of the [plugin](https://www.image-line.com/vst-downloads). The trial version doesn't load banks that it
can't tell came from a registered copy, and PostProcess doesn't claim that they did. Image-Line doesn't document this format. PostProcess
follows how the plugin itself reads it. If a bank doesn't open, please [report it](https://github.com/pikruse/postprocess/issues).
