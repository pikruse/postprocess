# ShaperBox presets

Puts ShaperBox presets into ShaperBox itself, so you can use them in Ableton or any other program. It reads `.fst` (FL Studio), `.fxp` and
`.vstpreset` files.

1. Open the **Presets** tab and drop a folder, a zip or single files.
2. Close Ableton, FL Studio and other music programs. ShaperBox's library can't be changed while it may be open.
3. Click **Add presets**. [Gross Beat presets](grossbeat.md) in the same folder go into FL Studio.
4. Open ShaperBox and look under **MY PRESETS**.

Try a small pack first and listen to a few presets before you add hundreds.

- **Repeats** are left out, and so are presets you already have. A different preset with the same name gets a number.
- **"No ShaperBox preset inside"** means the file is empty, belongs to another plugin, or is from the first ShaperBox.
- **Undo** takes out the last batch. Click it again for the one before.
- **Backups** of the library's list are made before every change. The last 10 are in the `shaperbox` folder next to
  [your settings](help.md#your-files-and-logins).
- **Cloud:** new presets are queued like ones you save yourself, so ShaperBox may sync them to your Cableguys account. Undo can't
  promise to remove them there.

## As files

Choose **Into .fxp files** or **Into .vstpreset files** to get one file per preset, in the same folders as the originals. Load an `.fxp` in
ShaperBox with **Load FXP**. A `.vstpreset` is for programs that open VST3 presets.
This changes nothing in ShaperBox, and works while your music program is open.

## Good to know

You need your own copy of ShaperBox 3, opened at least once. Cableguys doesn't document how the library works, so an update could change
it. PostProcess checks for that, and then stops without changing anything. Adding presets has been tried with ShaperBox on Windows, not yet
on a Mac.
