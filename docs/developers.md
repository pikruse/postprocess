# For developers

## Run it from the code

You need Python 3.11 or 3.12.

```bash
git clone https://github.com/pikruse/postprocess.git
cd postprocess
pip install --require-hashes -r packaging/requirements-build.txt
pip install --no-build-isolation --require-hashes -r requirements.txt
python gui.py
```

On a Mac you can also double-click `PostProcess.command`. It shares settings with the installed app.

The window is a web view on a page that `gui.py` makes. The page talks to a small server inside the app, which only answers to your
own computer and stops when the window closes.

## From the command line

```bash
python main.py --audio beat.mp3 --title "NightDrive" --tags "trap,dark" --skip-youtube     # render a video
python -m src.daw.convert "My Project" --save-to ~/Beats                                   # convert a project
python buffer_uploader.py --channels                                                       # list Buffer channels
python beatstars_uploader.py --login                                                       # log in to BeatStars
```

`python main.py --help` lists the rest: colors, a short preview, scheduling and more.

## Make a release

**Pre-release or release?** The version number decides:

| Version | On GitHub | Use it when |
|---|---|---|
| `1.1.0-beta.1` | Pre-release | You're still finding bugs, or part of it hasn't been tried on real computers and accounts |
| `1.1.0` | Release, marked **Latest** | Someone you've never met can install and use it without your help |

Bugs in a beta? Fix them and make `1.1.0-beta.2`. When a beta holds up, release the same code as `1.1.0`.

GitHub builds all three installers on every pull request. It installs each one on a clean machine and uses it: it clicks through a beat
in the window, renders two videos, converts a project both ways, checks that it reaches Buffer and quits.

1. Set `VERSION` in `src/app.py`, and the same version in the three download links in `readme.md`. The build fails if they differ. The links
   name a version because GitHub's `releases/latest` links skip pre-releases.
2. Merge when you're ready to do the next steps too. The links only work once the release is published.
3. Push a tag with the same number: `git fetch && git tag v1.1.0-beta.1 origin/main && git push origin v1.1.0-beta.1`.
4. The installers land in a draft, which only you can see. Open [Releases](https://github.com/pikruse/postprocess/releases), click the
   pencil on the draft, then **Publish release**.
5. Each release includes `PostProcess-SHA256SUMS`; verify downloaded installers with `sha256sum -c PostProcess-SHA256SUMS`.
   GitHub also attests installer provenance; verify an installer with `gh attestation verify <installer> --repo pikruse/postprocess`.

The dependency locks in `requirements.txt` and `packaging/requirements-*.txt` are generated with `uv pip compile --generate-hashes --universal --python-version 3.11`.
Update the corresponding `.in` file and regenerate all affected locks together.

## How rendering works

- One pass computes the motion for every frame. It's cheap, because nothing is drawn yet.
- The frames are drawn in parallel, on all but one CPU core, into shared memory and streamed straight into ffmpeg. There are no files in
  between, and the audio goes in at the same time.
- Each worker gets one math thread. Without that limit they fight over the cores and rendering is about 10 times slower.
- Macs encode with the hardware encoder (VideoToolbox, 12 Mbps). It looks as good as x264 at crf 23, and the file is about 40% larger. A
  beat of 2:47 takes about 2 minutes on an M2.
- For smaller files, set `BEAT_ENCODER=x264` (slower) or `BEAT_VT_BITRATE=10M` (slightly lower quality).

## Where things are

| File | What it does |
|---|---|
| `gui.py`, `ui/` | The page, its server and the job queues. `scene.js` draws the live sphere |
| `src/app.py` | Name, version, settings, and where files are kept |
| `src/window.py`, `src/system.py` | The app's window, and what differs between macOS and Windows |
| `src/pipeline.py` | Analyze, render, upload. Shared by the window and the command line |
| `src/audio.py` | BPM, key, spectrum, kicks and drops, with librosa |
| `src/visualizer.py`, `src/render.py` | Drawing the frames and thumbnail, and rendering them in parallel |
| `src/palette.py` | One color scheme becomes the light and dark colors |
| `utils.py` | Templates for titles and descriptions |
| `youtube_uploader.py` | YouTube sign-in, upload and thumbnail |
| `beatstars_uploader.py` | Works BeatStars Studio in Chrome, with Playwright |
| `buffer_uploader.py` | Uploads videos to Buffer and schedules the posts |
| `src/daw/` | Ableton ↔ FL. Start at `convert.py` (Ableton to FL) and `fl_to_live.py` (FL to Ableton) |
| `src/presets.py` | Finds the presets in a folder, sees which plugin each is for, and puts it into that plugin's library or FL Studio's list. `packaging/presets_check.py` tests it |
| `src/nexus.py` | Has Nexus make its own presets of what FL Studio saved. Nexus runs in a process of its own: `packaging/run.py --nexus` in the app, `python -m src.nexus` otherwise |
| `src/fst.py` | Reads FL Studio's preset files, and finds FL's preset folders and the plugins it knows |
| `src/shaperbox.py` | ShaperBox presets (.fst, .fxp, .vstpreset) into ShaperBox's library, or into another format. `packaging/shaperbox_check.py` tests it |
| `src/grossbeat.py` | Gross Beat presets (.fst) into banks (.fxb) for the separate plugin. `packaging/grossbeat_check.py` tests it |
| `packaging/` | The app bundle, the installers and the checks that run on them |

In `src/daw/`, `als.py` and `als_write.py` read and write Live sets, `flp_read.py` and `flp.py` do FL projects, `wrapper.py` and `states.py`
handle plugins, and `audio.py` handles samples. `live12.xml.gz` holds empty tracks and devices saved by Live 12.

## Other people's work

The installers include these, each under its own license:

- [FFmpeg](https://ffmpeg.org) (GPL), through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg). It's a separate program that PostProcess starts
- [python-stretch](https://github.com/gregogiudici/python-stretch) and the Signalsmith Stretch in it (MIT, [license](../licenses/python-stretch.txt))
- [librosa](https://github.com/librosa/librosa) (ISC)
- [Playwright](https://github.com/microsoft/playwright-python) (Apache 2.0)
- [pywebview](https://github.com/r0x0r/pywebview) (BSD)
- [shaperbox-importer](https://github.com/PhillipAmend/shaperbox-importer) (MIT, [license](../licenses/shaperbox-importer.txt)), which `src/shaperbox.py` is based on
- [Oxanium](https://github.com/sevmeyer/oxanium) (SIL Open Font License)

These are the main ones. `requirements.txt` lists the libraries PostProcess asks for.

**Don't add a library under the GPL.** Its license doesn't go together with [PostProcess's own](../LICENSE), which is for non-commercial use.
Versions up to 1.1.0-beta.5 are under the GNU General Public License v3, and stay that way.
