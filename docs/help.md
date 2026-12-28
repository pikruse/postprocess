# Help

New here? Click **Guide** at the top of the window for the steps of the tab you're in.

## YouTube

### Access blocked

*"Access blocked: … has not completed the Google verification process"*

Your Google project is in testing, and Google doesn't know you're allowed in. Nothing is wrong with your account, and you don't need to get
anything verified. Click **Cancel** in PostProcess, then do one of these:

- **Best:** [set up a new project](accounts.md#set-it-up), which takes about 5 minutes. It's for your account only, so Google never blocks it.
- **Quickest:** add yourself to the old one. Open [Audience](https://console.cloud.google.com/auth/audience) in Google Cloud, choose your
  project, click **Add users** under **Test users**, and add the Google account your channel is on. Then sign in again. Google signs you
  out every 7 days this way.

### Other things

- **`client_user_mismatch`:** you chose another Google account than the one that made the project.
  [Here's what to do](accounts.md#your-channel-is-on-another-google-account).
- **"Google hasn't verified this app":** it's your own project, so that's fine. Click **Advanced**, then the link to your app. If you
  see a **Continue** button, click that.
- **You have to sign in every week:** your project is in testing. [Set up a new one](accounts.md#if-you-set-it-up-before).
- **"YouTube's API is off in your Google project":** open the link in the message, click **Enable**, wait a minute and try again.
- **You closed the browser tab:** click **Open the page again** in PostProcess.
- **The thumbnail isn't the one PostProcess made:** YouTube only allows that on [phone-verified channels](https://www.youtube.com/verify).

## BeatStars

- **"The Chrome window was closed before you were logged in":** click **Connect BeatStars** again, and leave the window open after you
  log in. It closes by itself.
- **It said Connected, but uploads failed:** older versions could say that too early. [Update](install.md#update), then log in once more.
- **"BeatStars needs you to log in again":** click **Connect BeatStars**, then **Retry** on the beat. The video isn't rendered again.
- **An upload fails:** BeatStars may have changed its site. There's a screenshot next to the log. Please
  [report it](https://github.com/pikruse/postprocess/issues).

## Buffer

- **"CERTIFICATE_VERIFY_FAILED":** that was a bug in the Mac app. [Update](install.md#update) to 1.1.0-beta.2 or newer.
- **"Buffer doesn't accept this API key":** copy the whole key again, or
  [create a new one](https://publish.buffer.com/settings/api). A key that worked before stays saved until a new one works.
- **"Couldn't reach Buffer":** check your internet connection, then click **Refresh from Buffer** in the **Reels** tab.

## Everything else

- **The window doesn't open:** look at the end of the log, listed below.
- **"macOS blocked access":** turn the folder on for PostProcess in **System Settings → Privacy & Security → Files and Folders**.
- **Light or dark:** the window follows your computer. **Settings → Appearance** keeps it one way.
- **A converted project misses samples:** see [Ableton ↔ FL](projects.md).

Still stuck? [Open an issue](https://github.com/pikruse/postprocess/issues) and paste the end of the log. Check it first for names or links
you'd rather keep private.

## Your files and logins

PostProcess has no account and no server of its own, and it doesn't track you. Files only go to the services you connect.

| What | Mac | Windows |
|---|---|---|
| Settings and logins | `~/Library/Application Support/PostProcess` | `%LOCALAPPDATA%\PostProcess` |
| Videos | `~/Movies/PostProcess` | `Videos\PostProcess` |
| Backups of ShaperBox's library | `shaperbox`, in the folder above | `shaperbox`, in the folder above |
| Converted projects | `~/Downloads` | `Downloads` |
| Log | `~/Library/Logs/PostProcess.log` | `%LOCALAPPDATA%\PostProcess\PostProcess.log` |

**Do not share the first folder with anyone.** Your logins, your Google client file and your Buffer key are in it. Only your own user account
can read it. If you did share it, [do this now](accounts.md#you-shared-a-file). To start over, quit PostProcess and delete the folder.
