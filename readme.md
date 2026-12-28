# PostProcess

PostProcess does what comes after the beat is made. It's a free desktop app for Mac and Windows.

- **Beats:** makes a video that moves with your beat, and uploads or schedules it to YouTube and BeatStars.
- **Reels:** schedules vertical videos to Instagram, TikTok and YouTube Shorts.
- **Ableton ↔ FL:** turns an Ableton Live project into an FL Studio one, or the other way around.
- **Presets:** sorts a kit's presets into the plugins they're for: Serum, Spire, Hive, ShaperBox, Looperator, ZENOLOGY and more, or FL Studio's lists. It can also look through your kits folder and list the ones you haven't added yet.

![PostProcess rendering a beat, with two more ready to upload](docs/beats.jpg)

PostProcess is in beta. It works, but you may run into bugs. [Tell me about them](https://github.com/pikruse/postprocess/issues).

## Download

| Your computer | Download |
|---|---|
| Mac with an M-series chip | [PostProcess-apple-silicon.pkg](https://github.com/pikruse/postprocess/releases/download/v1.1.0-beta.3/PostProcess-apple-silicon.pkg) |
| Mac with an Intel chip | [PostProcess-intel.pkg](https://github.com/pikruse/postprocess/releases/download/v1.1.0-beta.3/PostProcess-intel.pkg) |
| Windows 10 or 11 | [PostProcess-Setup.exe](https://github.com/pikruse/postprocess/releases/download/v1.1.0-beta.3/PostProcess-Setup.exe) |

PostProcess used to be called Runout. [Coming from Runout](docs/install.md#coming-from-runout) says how to switch. Your logins come along.

Macs need macOS 13.5 or newer. To see which chip yours has, choose **About This Mac** in the Apple menu. Every version is on the
[releases page](https://github.com/pikruse/postprocess/releases).

Your computer warns you the first time, because PostProcess isn't signed with a paid certificate:

- **Mac:** click **Done** in the warning. Then open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
- **Windows:** click **More info**, then **Run anyway**.

[More about installing, updating and removing](docs/install.md)

## Your first beat

1. Name the file like `NightDrive 140 pk.mp3`, so PostProcess knows the name, BPM and producer.
2. Drop it in the window.
3. Click **Render 1 beat**. The video lands in `Movies/PostProcess` on a Mac, or `Videos\PostProcess` on Windows.

This works without any account.

<a name="youtube"></a>
To upload as well, [connect YouTube, BeatStars or Buffer](docs/accounts.md). You only need the ones you use.

## Guides

- [Connect your accounts](docs/accounts.md)
- [Beats](docs/beats.md): scheduling, titles, tags, BeatStars, and what's in the video
- [Reels](docs/reels.md): captions, trial reels, ManyChat and Buffer's limits
- [Ableton ↔ FL](docs/projects.md): what carries over and what doesn't
- [Presets](docs/presets.md): which plugins work, and where their presets go
- [ShaperBox presets](docs/shaperbox.md): add them to ShaperBox, or save them as .fxp or .vstpreset
- [Gross Beat presets](docs/grossbeat.md): add them to Gross Beat in FL Studio, or save them as banks for the separate plugin
- [Help](docs/help.md): when something goes wrong, and where your files and logins are
- [For developers](docs/developers.md): run it from the code, use the command line, make a release

## License

Copyright 2026 Peter Kruse. PostProcess is free software under the [GNU General Public License v3](LICENSE), without a warranty.
The installers include [other people's work](docs/developers.md#other-peoples-work), each under its own license.

PostProcess isn't connected to Ableton, Image-Line, BeatStars, Buffer, Google, Instagram, TikTok or Cableguys.
