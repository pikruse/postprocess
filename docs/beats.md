# Beats

1. Drop your beats anywhere in the window. mp3, wav, flac, aiff, m4a and ogg work.
2. Check each beat's BPM, producers and tags. Leave the BPM empty and PostProcess detects it. It always detects the key.
3. Set publish times, or leave them empty to publish right away.
4. Click **Upload**. If you aren't signed in yet, that comes first. Then you can leave it running.

Name files like `NightDrive 140 pk.mp3` and PostProcess fills in the name, BPM and producer.

## While it runs

- Beats are done one at a time. You can minimize PostProcess. Your computer stays awake, and you get a notification for each beat.
- **Cancel** stops one beat, and **Cancel all** stops everything in the list. A half-finished upload never shows up on YouTube, and
  a half-made BeatStars track is deleted. A beat that was already published on BeatStars stays there, and PostProcess tells you.
- **Retry** starts a cancelled or failed beat again. A finished video isn't rendered twice.
- If you close the window too early, PostProcess asks first.

## Schedule

- Set **First beat** and **Days between**, then click **Apply to all beats**.
- Drag a beat by the dots next to its name to change the order. Once all of them have a publish time, the times stay in place and
  the beats move through them. With beats that have no time yet, each one keeps its own.
- **Post first beat now** sends the top beat in the list right away. If the others have no publish times yet, they're set to follow,
  spaced by **Days between**. They stay in the list until you click **Upload**.
- **Continue my schedule** starts after your last scheduled YouTube video, at the same time of day.
- Scheduled beats upload as private. YouTube publishes them at their time, also when your computer is off.

## Titles, tags and producers

- PostProcess writes the YouTube title until you edit it.
- **Tags for every beat** fills in all of them, and you can change single beats. The box starts empty each time you open PostProcess.
- Separate producers with commas. `pk, frankii` becomes "prod pk and frankii".
- Your name, socials, email and hashtags for the description are in **Settings**.

## BeatStars

- Beats without a link are published on BeatStars first, and the new link goes into the YouTube description.
- PostProcess fills in title, BPM, key and tags. Genre, moods and prices come from your BeatStars account.
- BeatStars needs 320 kbps mp3s, so PostProcess converts other files.
- To use links you already have, copy them all, one per line, and paste them into the first beat's link box. They fill in from top
  to bottom.

## The video

![A video in its calm intro and in the drop](video.jpg)

- PostProcess finds the intro, drops and breakdowns. Drops change the look exactly on a kick.
- The bar along the bottom shows the whole beat, so viewers see the next drop coming.
- **Show prompts** adds three short lines: the purchase link after the first drop, a question for the comments in the breakdown,
  and "Subscribe" at the end. Beats under 45 seconds get none.
- The thumbnail is a frame from the drop with the beat's name. YouTube only accepts it on
  [phone-verified channels](https://www.youtube.com/verify).
- **Render only, don't upload** keeps the video on your computer, in `Movies/PostProcess` on a Mac and `Videos\PostProcess` on Windows.
