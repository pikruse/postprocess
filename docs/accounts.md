# Connect your accounts

Rendering videos and converting projects work without any account. Connect only what you use:

- [YouTube](#youtube), to upload beats
- [BeatStars](#beatstars), to publish beats there too
- [Buffer](#buffer), to schedule reels

The top of the window shows all three. A green check means you're connected. If there's a button instead, click it to connect.

## YouTube

YouTube only lets an app upload through a Google project. You make your own, once. It's free and takes about 5 minutes.

> [!CAUTION]
> ## DO NOT SHARE THESE FILES WITH ANYONE ELSE
>
> - the **`client_secret….json`** file you download from Google
> - the **settings folder** of PostProcess, with your logins in it ([where it is](help.md#your-files-and-logins))
>
> They're as private as a password. With them, someone can post to your channel as you. Don't send them to a friend, a collaborator or
> anyone offering help, and don't put them on Discord, Google Drive or GitHub. A friend who wants to use PostProcess makes their own.
>
> Already shared one? [Do this now](#you-shared-a-file).

### Set it up

1. In your browser, sign in to the Google account your YouTube channel is on.
2. Open Google's [setup page for personal use](https://console.cloud.google.com/auth/overview/personal?clientType=desktop). If it asks for
   a project, choose **Create a new project**.
3. Keep **Desktop app** as the application type. Tick the box for the terms and click **Continue**.
4. Click **Download JSON** before you close that window. Google shows it only once.
5. In PostProcess, open **Settings**. Under YouTube, click **Choose client file** and pick the file you just downloaded.
6. Click **Sign in to YouTube**. Your browser opens. Choose the same Google account and tick both boxes: one is for uploading, the
   other lets **Continue my schedule** see your scheduled videos.
7. The first time, a page about the **YouTube Data API v3** opens. Click **Enable**. PostProcess notices within a minute or so and comes
   back to the front.

You're done, and you stay signed in. PostProcess keeps its own copy of the file, so you can delete the one in Downloads.

### If you set it up before

The old way was a project with **External** as its audience. If it works for you, keep it.

If Google says **Access blocked**, or signs you out every 7 days, that project is still in testing. Set up a new one with the steps above.
An old project can't be switched to personal use. In step 5, the button is called **Choose another file**.

### Your channel is on another Google account

A personal project only lets in the account that made it. For any other account, Google shows `client_user_mismatch`. So sign in to the
account your channel is on in step 1, or in a private window, and make the project there.

If that's not possible, make a project with **External** as the audience instead:

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com) and enable the
   [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com).
2. Open [Google Auth Platform](https://console.cloud.google.com/auth/overview). Fill in an app name and your email, and choose **External**.
3. Under [Audience](https://console.cloud.google.com/auth/audience), find **Test users**, click **Add users** and add the Google account
   your channel is on. Without this, Google says **Access blocked**.
4. Under [Clients](https://console.cloud.google.com/auth/clients), click **Create client**, choose **Desktop app** and download the JSON file.

Google signs test users out every 7 days. **Publish app**, under Audience, ends that, but since October 2026 many people find it greyed out.
Then you sign in once a week.

### You shared a file

1. Open [Clients](https://console.cloud.google.com/auth/clients) in Google Cloud, choose your project and delete the client.
2. Remove your project's app from [your Google account's connections](https://myaccount.google.com/connections).
3. If you shared the settings folder, also change your BeatStars password and [delete your Buffer key](https://publish.buffer.com/settings/api).
4. Set up YouTube again with a new file.

## BeatStars

1. Install [Google Chrome](https://www.google.com/chrome/) if you don't have it.
2. Click **Connect BeatStars** at the top of the window. A Chrome window opens.
3. Log in there, and leave the window open. It closes by itself once BeatStars Studio has let you in, and PostProcess says **Connected**.

Can't find the window? Click **Show the window** in PostProcess.

You usually only do this once. Before an upload, PostProcess checks that BeatStars still knows you, and opens the login if it doesn't.

To use another account, click **Disconnect** in the **Beats** tab first.

BeatStars has no official way for apps to upload, so PostProcess works BeatStars Studio in Chrome for you, in the background. Their
terms limit automated tools, so using this is your call. To leave it out, untick **Publish beats that have no link yet**.

## Buffer

> [!CAUTION]
> ## DO NOT SHARE THIS KEY WITH ANYONE ELSE
>
> The API key is as private as a password. With it, someone can post to your Instagram, TikTok and YouTube through your Buffer account.
> PostProcess keeps it in its [settings folder](help.md#your-files-and-logins), so don't share that folder either. A friend who wants to
> use PostProcess makes their own key.
>
> Already shared it? [Delete it at Buffer](https://publish.buffer.com/settings/api) and create a new one.

1. Make a [Buffer](https://buffer.com) account and connect TikTok, YouTube, and Instagram (a business or creator account).
2. [Create an API key](https://publish.buffer.com/settings/api).
3. In PostProcess, click **Connect Buffer**, paste the key and click **Save**. PostProcess checks with Buffer that the key works.
