# Install, update, remove

Download the file for your computer from the [front page](../readme.md#download). PostProcess is free and isn't signed with a paid
Apple or Microsoft certificate. That's why your computer warns you the first time.

## Mac

1. Double-click the `.pkg` file. macOS says it couldn't check it for malware. Click **Done**, not Move to Trash.
2. Open **System Settings → Privacy & Security** and scroll down to the message about PostProcess. Click **Open Anyway**.
3. Enter your password, then follow the installer.
4. Open **PostProcess** from Applications. This time there's no warning.

macOS may ask whether PostProcess can use a folder. Click **Allow**, or PostProcess can't read or save there.

## Windows

1. If your browser holds the download back, choose **Keep**.
2. Double-click `PostProcess-Setup.exe`. When "Windows protected your PC" shows, click **More info**, then **Run anyway**.
3. Follow the installer. You don't need an administrator password.
4. Open **PostProcess** from the Start menu.

If PostProcess says WebView2 is missing, install it from the page that opens, then start PostProcess again. Windows 11 has it built in.

## Update

Quit PostProcess and install the newer version over the old one. Your settings and logins stay.

Versions with "beta" in their name are marked **Pre-release** on the [releases page](https://github.com/pikruse/postprocess/releases).
They have the newest fixes and get less testing.

## Remove

- **Mac:** drag PostProcess from Applications to the Trash.
- **Windows:** **Settings → Apps → Installed apps → PostProcess → Uninstall**.

Your settings and logins stay behind. [Help](help.md#your-files-and-logins) says where they are.

## Coming from Runout

PostProcess is Runout's new name. Quit Runout, then install and open PostProcess. The first time, it brings over your logins, settings,
waiting reels and learned plugins. Don't open Runout again after that.

- **Mac:** drag Runout from Applications to the Trash. macOS may ask about folders again.
- **Windows:** the installer removes Runout.

Videos you already made stay in the `Runout` folder in Movies or Videos. New ones go in `PostProcess`, next to it.

## Coming from Beat Uploader

That was the first name. Quit Beat Uploader, then open PostProcess. The first time, it brings over the same things, and opens one browser
tab to fetch the choices you made on the old page.

If something is missing, run `PostProcess.command` from the old project folder once. The old `.env` file isn't read anymore.
