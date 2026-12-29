# Presets

Puts presets into the plugins they're for, so you don't have to look for the right folder. Drop a whole kit: PostProcess reads each file to
see which plugin it's for.

1. Open the **Presets** tab and drop a folder, a zip or single files.
2. If there are ShaperBox presets in it, close your music programs. The rest can go in while they're open.
3. Click **Add presets**. The finished pack tells you where to find them.

A pack gets a folder with its name, wherever its presets go. Repeats and presets you already have are left out. Nothing is overwritten.

## Find the ones you haven't added yet

Have a folder with all your kits? PostProcess can look through it and list every preset that isn't in its plugin yet.

1. In the **Presets** tab, click **Choose folder** and pick it. For a hundred kits it takes about ten seconds.
2. Pick what you want: everything, a plugin, a pack or single presets. The search goes through names, packs and plugins, and **By pack** sorts
   the list by kit.
3. Click **Add presets**.

- **Nothing is changed** while it looks, and your kits stay as they are. It looks in the zips too.
- **Next time,** click **Find presets**. It remembers the folder, and only lists what's new.
- **Each folder in it counts as a pack.** Its presets get a folder with that name in the plugin.
- **"New" goes by what's in a preset,** not by its name. A preset you renamed isn't new, and one that's in five kits is listed once.
- **Mixer presets** are listed as whole tracks. The Gross Beat, ShaperBox, Looperator and Effectrix in them are listed by themselves too.

## Where they go

If it can, PostProcess puts a preset into the plugin's **own library**. Ableton, FL Studio and every other program show it then.

| Plugin | Files | Into |
|---|---|---|
| Serum | `.fst`, `.fxp`, `.SerumPreset` | its library. If you have Serum 2, that one's: it opens Serum 1 presets too |
| ShaperBox 3 | `.fst`, `.fxp`, `.vstpreset` | its library, see [ShaperBox presets](shaperbox.md) |
| Spire 1.5 | `.fst`, `.spf2` | your workspace folder. Presets from Spire 1.0 and 1.1 become 1.5 ones |
| Hive and other u-he plugins | `.fst`, `.h2p` | your presets |
| Looperator | `.sbL` | its library |
| Effectrix 2 | `.sbe2` | its library |
| ZENOLOGY | `.bin` banks | its banks |
| autochroma | `.impreset` | its library |
| Nexus | `.fst`, `.fxp` | its User presets, with a folder for each pack. Only on a Mac, see below |

**Any other `.fst`** goes into FL Studio's list for that plugin, or into its mixer or channel presets. That includes `.fst` files for ZENOLOGY,
Looperator and Effectrix, because those can't be turned into the plugin's own files. They only work in FL Studio.
In FL Studio, open the plugin and right-click the preset arrows at the top of its window, or look under **Plugin presets** in the browser.

From a **mixer preset**, PostProcess takes out Gross Beat, ShaperBox, Looperator and Effectrix, so you can use each one by itself. If there's none of
them in it, the whole track goes into FL Studio's mixer presets.

## Nexus

Only Nexus can turn an `.fst` into one of its own presets, so PostProcess starts your Nexus in the background, without a window, and lets it do that.
It takes a second or two for each preset.

- **You need a Mac and the VST2 version of Nexus.** Without them, the presets go into FL Studio's list.
- **Presets without sound are left out.** PostProcess plays a few notes of each. If you don't have the expansion a preset needs, or only its presets and
  not its sounds, nothing is heard. Install it in reFX Cloud and add the pack again.
- **They're under User in Nexus,** with a folder for each pack. If Nexus was open, restart your music program to see them.
- **Nexus crashes when you play a preset?** That also happens when the sounds of its expansion are missing, most of all with the first preset you load.
  Install the expansion again in reFX Cloud, with its sounds.

## Good to know

- **A plugin has to be opened once** before PostProcess can find its library.
- **"FL Studio hasn't found this plugin on this computer"** means the preset is in FL's list, but only works once you have the plugin. If you do have it,
  run **Find installed plugins** in FL Studio's plugin manager.
- **Effectrix 1 presets** don't become Effectrix 2 ones. They need Effectrix 1.
- **On a Mac,** allow access to your Documents folder when macOS asks. FL Studio, Spire and Looperator keep their presets there.
- **Undo** takes out the last batch, except for presets you've changed since. Click it again for the one before.

None of these companies document how their libraries work, so PostProcess goes by the files themselves. Try a small pack first and listen to a few
presets. If one sounds wrong or doesn't show up, please [report it](https://github.com/pikruse/postprocess/issues).
