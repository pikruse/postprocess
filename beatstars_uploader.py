# beatstars_uploader.py
"""Publish a beat to BeatStars by driving BeatStars Studio in Chrome.

BeatStars has no public upload API, so this automates the same clicks you'd
make in studio.beatstars.com, using a dedicated Chrome profile that stays
logged in (auth/beatstars-profile in the app's data folder, see src/app.py).

First run / when the login expires:
    python beatstars_uploader.py --login        # log in once in the window

You log in yourself, in a plain Chrome window that nothing automates. The app only watches which
page it's on, and keeps BeatStars' cookies once Studio is open.

Manual upload:
    python beatstars_uploader.py --upload "NightDrive.mp3" --title NightDrive --bpm 140 --key Am

What it fills: the master mp3, title, BPM, key and visibility. Everything
else (genres, moods, instruments, tags, license prices) is left to
BeatStars' own autofill and your account defaults, same as uploading by hand.

Uploads run in a real Chrome that's started in the background (window-less,
then a minimized off-screen window), so nothing pops up or steals focus.
BeatStars refuses headless Chrome, and we don't disguise it as anything else.

This depends on BeatStars' page layout, so a redesign on their side can break
it — failures save a screenshot next to the app's log for debugging.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from http.client import HTTPException
from urllib.parse import urlparse
from urllib.request import urlopen

from src import app
from src.system import MAC, QUIET, WINDOWS

PROFILE = str(app.AUTH / "beatstars-profile")
# Part of Studio's login can be in *session* cookies, which Chrome drops on close, so we keep the
# cookies ourselves. The file is only there while they hold a login, as far as we know.
STATE = os.path.join(os.path.dirname(PROFILE), "beatstars-cookies.json")
LOGIN_COOKIE = re.compile(r"(?i)token$|session|auth")          # access_token and refresh_token, today
STILL_GOOD = 12 * 3600                                         # no need to ask Studio again this soon
STUDIO = "https://studio.beatstars.com"
TRACKS = f"{STUDIO}/content/tracks/uploaded"
SHOP = "www.beatstars.com"

# One Chrome per profile at a time (the GUI's login button vs. the worker)
_profile_lock = threading.Lock()


class BeatStarsError(Exception):
    pass


class BeatStarsLoginRequired(BeatStarsError):
    def __init__(self, why="BeatStars needs you to log in again. Connect it, then press Retry"):
        super().__init__(why)


class BeatStarsCancelled(BeatStarsError):
    pass


# ── Audio prep ───────────────────────────────────────────────

def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _probe_audio(path):
    """(codec, sample_rate, kbps) of the first audio stream, best effort."""
    out = subprocess.run([_ffmpeg(), "-hide_banner", "-i", path],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", **QUIET).stderr
    m = re.search(r"Audio: (\w+).*?(\d+) Hz.*?(\d+) kb/s", out)
    if not m:
        return None, None, None
    return m.group(1), int(m.group(2)), int(m.group(3))


def prepare_mp3(path, title, log=print):
    """BeatStars only accepts 320 kbps / 44.1 kHz mp3 (or wav). Returns a path
    that qualifies, transcoding into a temp file when needed. The temp file is
    named after the title because BeatStars pre-fills the title from it."""
    codec, rate, kbps = _probe_audio(path)
    if codec == "mp3" and rate == 44100 and kbps and kbps >= 320:
        return path, None
    log(f"  BeatStars needs 320 kbps mp3 — converting ({codec}, {rate} Hz, {kbps} kb/s)")
    tmpdir = tempfile.mkdtemp(prefix="bs-upload-")
    safe = re.sub(r"[^\w\- ]+", "", title).strip() or "beat"
    out = os.path.join(tmpdir, f"{safe}.mp3")
    subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", path,
                    "-vn", "-ar", "44100", "-ac", "2", "-b:a", "320k", out], check=True, **QUIET)
    return out, tmpdir


# ── Key mapping ──────────────────────────────────────────────

_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_FLAT_OF = {"C#": "D", "D#": "E", "F#": "G", "G#": "A", "A#": "B"}
_NAME = {"C": "C", "D": "D", "E": "E", "F": "F", "G": "G", "A": "A", "B": "B"}


def key_option_values(key):
    """"C#m" → ["C_SHARP_MINOR", "D_FLAT_MINOR"] (BeatStars' <select> values;
    it only lists one spelling for some keys, so try both)."""
    m = re.fullmatch(r"\s*([A-Ga-g])([#♯b♭]?)\s*(m|min|minor|maj|major|M)?\s*", key or "")
    if not m:
        return []
    letter, acc, mode = m.group(1).upper(), m.group(2), m.group(3) or ""
    mode = "MINOR" if mode in ("m", "min", "minor") else "MAJOR"
    if acc in ("#", "♯"):
        sharp = letter + "#"
        out = [f"{letter}_SHARP_{mode}"]
        if sharp in _FLAT_OF:
            out.append(f"{_FLAT_OF[sharp]}_FLAT_{mode}")
        return out
    if acc in ("b", "♭"):
        out = [f"{letter}_FLAT_{mode}"]
        idx = (_NOTES.index(letter) - 1) % 12
        if "#" in _NOTES[idx]:
            out.append(f"{_NOTES[idx][0]}_SHARP_{mode}")
        return out
    return [f"{letter}_{mode}"]


# ── Browser helpers ──────────────────────────────────────────

CHROME_APP = "Google Chrome"
# Every Chrome on this profile needs these, or they couldn't read each other's cookies
_FLAGS = [f"--user-data-dir={PROFILE}", "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check", "--password-store=basic",
          "--use-mock-keychain", "--disable-sync", "--hide-crash-restore-bubble"]
# Chrome flags Playwright normally adds that matter for uploads: keep automation
# visible to the site (we don't hide that it's automated) and don't throttle
# a window that's minimized/off-screen.
_BG_FLAGS = ["--enable-automation", "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
             "--disable-backgrounding-occluded-windows"]
_procs = {}   # id(ctx) -> how to shut that Chrome down


def _free_port():
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _connect(p, port, seconds=15):
    """Attach to the Chrome we started, over its localhost-only DevTools port."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            return p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        except Exception:                        # it isn't up yet
            time.sleep(0.25)
    raise BeatStarsError("couldn't start Chrome in the background")


def _launch(p, hidden):
    """A real (headed) Chrome on the BeatStars profile — Studio refuses
    headless ones.

    hidden=True: Chrome starts without a window and without coming to the front,
    so it never steals focus or keystrokes. Its window is then parked off-screen
    and minimized; Playwright attaches over a localhost-only DevTools port.
    hidden=False shows a normal window."""
    os.makedirs(PROFILE, exist_ok=True)
    if hidden and (MAC or WINDOWS):
        port = _free_port()
        # --no-startup-window: Chrome activates itself when its first window
        # appears, even under `open -g`. Starting window-less and creating the
        # window over DevTools as a *background* window avoids that entirely.
        _start_chrome([f"--remote-debugging-port={port}", "--no-startup-window",
                       "--window-position=-3000,-3000", "--window-size=1400,950", *_BG_FLAGS])
        try:
            browser = _connect(p, port)
        except BeatStarsError:
            _kill_profile_chrome()
            raise
        ctx = browser.contexts[0]
        try:
            bcdp = browser.new_browser_cdp_session()
            with ctx.expect_page() as new_page:
                target = bcdp.send("Target.createTarget", {
                    "url": "about:blank", "newWindow": True, "background": True})
            new_page.value
            win = bcdp.send("Browser.getWindowForTarget", {"targetId": target["targetId"]})["windowId"]
            bcdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {
                "left": -3000, "top": -3000, "width": 1400, "height": 950}})
            bcdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "minimized"}})
        except Exception:
            if not ctx.pages:
                _procs[id(ctx)] = browser
                _close(ctx)
                raise BeatStarsError("couldn't open a background Chrome window")
        _procs[id(ctx)] = browser
    else:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, args=["--window-size=1400,950"],
            viewport={"width": 1400, "height": 950})
    _restore_login(ctx)
    return ctx


_chrome = None                 # Windows: the Chrome we started (a Mac finds it by its profile)


def _start_chrome(args, front=False):
    """Start Chrome on the BeatStars profile. One that a crash left behind has to go first: Chrome would hand
    our window over to it, and the port we ask for would never open."""
    global _chrome
    if _chrome_running():
        _kill_profile_chrome()
        _wait_until_closed()
    args = [*_FLAGS, *args]
    if MAC:
        started = subprocess.run(["open", *([] if front else ["-g"]), "-n", "-a", CHROME_APP, "--args", *args], capture_output=True).returncode == 0
    else:
        homes = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        exe = next((p for p in (os.path.join(h, "Google", "Chrome", "Application", "chrome.exe") for h in homes) if os.path.isfile(p)),
                   shutil.which("google-chrome"))
        _chrome = subprocess.Popen([exe, *args]) if exe else None
        started = bool(exe)
    if not started:
        raise BeatStarsError("BeatStars needs Google Chrome. Install it, then try again")


def _chrome_running():
    if MAC:
        return subprocess.run(["pgrep", "-f", f"user-data-dir={PROFILE}"], capture_output=True).returncode == 0
    return _chrome is not None and _chrome.poll() is None


def _kill_profile_chrome():
    if MAC:
        subprocess.run(["pkill", "-f", f"user-data-dir={PROFILE}"], capture_output=True)
    elif _chrome_running():
        _chrome.kill()


def _wait_until_closed(seconds=10):
    end = time.monotonic() + seconds
    while _chrome_running():
        if time.monotonic() > end:
            return False
        time.sleep(0.25)
    return True


def _close(ctx):
    """Shut down the Chrome behind ctx (whichever way it was launched)."""
    browser = _procs.pop(id(ctx), None)
    if browser is None:
        ctx.close()
        return
    _close_browser(browser)


def _close_browser(browser):
    try:
        browser.new_browser_cdp_session().send("Browser.close")
    except Exception:
        pass
    try:
        browser.close()
    except Exception:
        pass
    if not _wait_until_closed():                 # make sure it's really gone
        _kill_profile_chrome()


def _login_in(cookies):
    """The ones that say who you are, if they haven't run out."""
    return [c for c in cookies if "beatstars" in c["domain"] and LOGIN_COOKIE.search(c["name"]) and c["value"]
            and not 0 <= c["expires"] < time.time()]


def _kept_cookies():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _save_login(ctx):
    cookies = [c for c in ctx.cookies() if "beatstars" in c["domain"]]
    if _login_in(cookies):
        app.write_private(STATE, json.dumps(cookies))
    else:
        _forget_login()


def _restore_login(ctx):
    """Put back what Chrome dropped. Never over newer cookies: BeatStars renews a login now and then, and the
    old one stops working."""
    key = lambda c: (c["name"], c["domain"], c["path"])
    there = {key(c): c["expires"] for c in ctx.cookies()}
    ours = [c for c in _kept_cookies() if c["expires"] > there.get(key(c), -2) and not 0 <= c["expires"] < time.time()]
    try:
        ctx.add_cookies(ours)
    except Exception:                            # Studio then asks for a login
        pass


def connected():
    """Are you logged in, as far as we know? BeatStars can still have ended it: check() finds that out."""
    return bool(_login_in(_kept_cookies()))


def tidy():
    """Older versions could keep cookies without a login in them, and then said you were connected."""
    if os.path.exists(STATE) and not connected():
        _forget_login()


def check(log=print):
    """Is the login still good? Asks Studio in a hidden Chrome, unless it said so not long ago.
    Raises BeatStarsLoginRequired when you have to log in again."""
    if not connected():
        _forget_login()
        raise BeatStarsLoginRequired("BeatStars needs you to log in again")
    if time.time() - os.path.getmtime(STATE) < STILL_GOOD or not _profile_lock.acquire(blocking=False):
        return                                   # not free: a beat is going there right now, and finds out by itself
    try:
        log("  Checking your BeatStars login")
        if not _look_in_studio():
            _forget_login()
            raise BeatStarsLoginRequired("BeatStars ended your last login. Log in again")
    finally:
        _profile_lock.release()


def _look_in_studio():
    """Open Studio out of sight. If you're logged in, keep the login."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _launch(p, hidden=True)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(TRACKS, wait_until="domcontentloaded")
            if not _logged_in(page):
                return False
            _save_login(ctx)
            return connected()
        finally:
            _close(ctx)


def disconnect():
    """Forget the login, e.g. to use another account."""
    if not _profile_lock.acquire(timeout=1):
        raise BeatStarsError("A beat is going to BeatStars right now. Try again when that's done")
    try:
        _forget_login()
        shutil.rmtree(PROFILE, ignore_errors=True)
    finally:
        _profile_lock.release()


def _forget_login():
    try:
        os.remove(STATE)
    except OSError:
        pass


def _in_studio(url):
    return url.startswith(STUDIO) and "login" not in urlparse(url).path


def _logged_in(page, seconds=20):
    """Studio shows its own address for a moment before it sends you to the login, so wait for its Create Track
    button. If that never comes but the address stays, BeatStars may have renamed the button: go by the cookies."""
    button = page.locator("button:has-text('Create Track')").first
    for _ in range(seconds * 2):
        if not _in_studio(page.url):
            return False
        if button.is_visible():
            return True
        page.wait_for_timeout(500)
    return _in_studio(page.url) and bool(_login_in(page.context.cookies()))


def _close_popups(page):
    """Dismiss BeatStars' "what's new" carousel and similar dialogs."""
    for _ in range(3):
        overlay = page.locator(".cdk-overlay-container")
        text = overlay.inner_text() if overlay.count() else ""
        if not text or "Upload" in text and "Drop files" in text:
            return
        close_icon = page.locator(".cdk-overlay-container button:has(i[class*='icon-close'])")
        if close_icon.count():
            close_icon.first.click()
        elif page.locator(".cdk-overlay-backdrop").count():
            page.keyboard.press("Escape")
        else:
            return
        page.wait_for_timeout(800)


def _screenshot(page, tag):
    try:
        path = os.path.join(app.LOG.parent, f"{app.NAME}-beatstars-{tag}-{time.strftime('%Y%m%d-%H%M%S')}.png")
        page.screenshot(path=path)
        return path
    except Exception:
        return None


_GENRE_COUNT_JS = """() => {
  const lab = Array.from(document.querySelectorAll('label')).find(l => l.innerText.trim() === 'Genres');
  if (!lab) return -1;
  let box = lab;
  for (let i = 0; i < 4 && box && !box.querySelector('mat-chip-grid'); i++) box = box.parentElement;
  const grid = box && box.querySelector('mat-chip-grid');
  return grid ? grid.querySelectorAll('mat-chip-row, mat-chip').length : -1;
}"""


def _check_rejected(page):
    body = page.locator("body").inner_text()
    if "not compatible" in body:
        m = re.search(r"[^\n]*not compatible[^\n]*", body)
        raise BeatStarsError(m.group(0).strip() if m else "BeatStars rejected the audio file")
    return body


def _wait_processing(page, check_stop, timeout_s=180, want_genre=False):
    """Wait for BeatStars' upload processing + metadata autofill to settle:
    no "Processing metadata"/"Uploading" for 3 checks in a row (and, if
    want_genre, a genre filled in). Returns True if it settled."""
    page.wait_for_timeout(2500)
    deadline = time.time() + timeout_s
    calm = 0
    while time.time() < deadline:
        check_stop()
        body = _check_rejected(page)
        busy = "Processing metadata" in body or "Uploading" in body
        calm = 0 if busy else calm + 1
        if calm >= 3 and (not want_genre or page.evaluate(_GENRE_COUNT_JS) != 0):
            return True
        page.wait_for_timeout(1000)
    if want_genre:
        return False          # caller falls back to picking a genre itself
    raise BeatStarsError("BeatStars took too long to process the upload")


def _add_genre(page, genre):
    inp = page.locator("input[placeholder*='add genre']").first
    inp.click()
    inp.type(genre, delay=40)
    page.wait_for_timeout(1200)
    opt = page.locator(f".cdk-overlay-container [role=option]:has-text('{genre}')")
    if opt.count():
        opt.first.click()
    else:
        page.keyboard.press("Enter")
    page.wait_for_timeout(800)
    if page.evaluate(_GENRE_COUNT_JS) == 0:
        raise BeatStarsError(f"couldn't set the genre '{genre}'")


MAX_TAGS = 3   # BeatStars' limit


def _set_tags(page, tags, log=print):
    """Replace BeatStars' autofilled/default tags with ours (first 3)."""
    tags = [t.strip() for t in tags if t and t.strip()][:MAX_TAGS]
    if not tags:
        return
    grid = page.locator("label:text-is('Tags')").locator(
        "xpath=ancestor::*[.//mat-chip-grid][1]").locator("mat-chip-grid").first
    chips = grid.locator("mat-chip-row")
    for _ in range(10):                       # remove existing chips
        if not chips.count():
            break
        chips.first.locator("[aria-label='Remove']").first.click()
        page.wait_for_timeout(300)
    if chips.count():
        raise BeatStarsError("couldn't clear BeatStars' default tags")
    inp = grid.locator("input").first
    for t in tags:
        inp.click()
        inp.type(t, delay=20)
        inp.press("Enter")
        page.wait_for_timeout(300)
    got = [c.inner_text().strip() for c in chips.all()]
    if {g.lower() for g in got} != {t.lower() for t in tags}:
        log(f"  BeatStars: tags came out as {got} (wanted {tags})")


def _delete_track(page, track_num, log=print):
    """Delete a track (used to clean up a half-created draft after a failure)."""
    page.goto(TRACKS, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    _close_popups(page)
    card = page.locator(f".media-card:has(a[href*='TK{track_num}'])").first
    if not card.count():
        return False
    card.locator("button").last.click()
    page.wait_for_timeout(1000)
    page.locator(".cdk-overlay-container button:has-text('Delete')").first.click()
    page.wait_for_timeout(1200)
    # Confirm dialog: the last button whose text is exactly "Delete"
    clicked = page.evaluate("""() => {
      const bs = Array.from(document.querySelectorAll('.cdk-overlay-container button'))
        .filter(b => b.innerText.trim() === 'Delete');
      if (!bs.length) return false;
      bs[bs.length - 1].click();
      return true;
    }""")
    if not clicked:
        raise BeatStarsError(f"delete confirm button not found for TK{track_num}")
    page.wait_for_timeout(3000)
    log(f"  BeatStars: deleted track TK{track_num}")
    return True


def _master_needs_file(page):
    row = page.locator("text=Master Track (Untagged)").locator("xpath=ancestor::*[.//button][1]")
    return row.locator("button:has-text('Add')").count() > 0, row


# ── Public API ───────────────────────────────────────────────

def _tabs(port, what="url"):
    """The addresses Chrome has open. Just a look from outside: nothing touches the pages."""
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
        return [t[what] for t in json.load(r) if t["type"] == "page"]


def _show(port):
    """Bring the login window to the front."""
    try:
        for tab in _tabs(port, "id")[:1]:
            urlopen(f"http://127.0.0.1:{port}/json/activate/{tab}", timeout=5).close()
    except (OSError, ValueError, HTTPException):
        pass


def login(log=print, should_stop=None, opened=None, timeout_s=1200):
    """Open Chrome on BeatStars' login and wait until you're in. Raises when it doesn't work out.

    opened: called with a function that brings the window to the front, in case it got lost.
    """
    if not _profile_lock.acquire(timeout=1):
        raise BeatStarsError("A beat is going to BeatStars right now. Try again when that's done")
    try:
        os.makedirs(PROFILE, exist_ok=True)
        port = _free_port()
        _start_chrome([f"--remote-debugging-port={port}", "--window-size=1100,900", TRACKS], front=True)
        log("  Log in to BeatStars in the Chrome window that just opened")
        if opened:
            opened(lambda: _show(port))
        try:
            _wait_for_login(port, should_stop or (lambda: False), timeout_s, log)
        finally:
            if _chrome_running():
                _kill_profile_chrome()
        if not connected():
            raise BeatStarsError("You logged in, but BeatStars changed how it keeps a login. Update PostProcess, or report it if there's no update")
        log("  BeatStars connected")
        return True
    finally:
        _profile_lock.release()


def _wait_for_login(port, should_stop, timeout_s, log):
    start = time.monotonic()
    opened = past_login = False            # did Chrome ever show a window, and did that ever get past the login?
    away = studio_since = None
    looked = 0.0
    while time.monotonic() - start < timeout_s:
        if should_stop():
            raise BeatStarsCancelled("login cancelled")
        time.sleep(0.5)
        try:
            tabs = _tabs(port)
        except (OSError, ValueError, HTTPException):        # Chrome is still starting, busy for a moment, or gone
            tabs = None
        now = time.monotonic()
        if not tabs:
            away = away or now
            # Once says nothing: Chrome can be busy, or between two windows. On a Mac it keeps running without any
            if now - away < (30 if not opened or tabs is None and _chrome_running() else 3):
                continue
            if not opened:
                raise BeatStarsLoginRequired("Chrome didn't start. Try again")
            if _closed_after_login(port, past_login, log):
                return
            raise BeatStarsLoginRequired("The Chrome window was closed before you were logged in. Try again, and leave it open: it closes by itself")
        opened, away = True, None
        if any(_in_studio(url) for url in tabs):
            studio_since = studio_since or now
            past_login = past_login or now - studio_since > 1.5             # not just passing through to the login
            if now - studio_since > 1.5 and _keep_login(port):
                return
            continue
        studio_since = None
        # Some logins end on www.beatstars.com. Studio has to be opened once for them to count there. Not while
        # a tab is still on the login page: that would pull it away while you're typing.
        if now - looked > 5 and any(urlparse(url).netloc == SHOP for url in tabs) and not any("oauth" in url for url in tabs):
            looked, past_login = now, True
            _open_studio(port)
    raise BeatStarsLoginRequired("Nobody logged in to BeatStars for a while. Try again")


def _keep_login(port):
    """If you're really logged in, keep the login and close Chrome."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:                   # leaving this lets go of Chrome without closing it
        try:
            browser = _connect(p, port, seconds=5)
            ctx = browser.contexts[0]
            page = next((page for page in ctx.pages if _in_studio(page.url) and _logged_in(page)), None)
            if not page:
                return False
            page.wait_for_timeout(1000)            # its last cookies
            _save_login(ctx)
        except Exception:                          # the window was closed, or its page changed, while we looked
            return False
        _close_browser(browser)
        return True


def _closed_after_login(port, past_login, log):
    """You closed the window yourself. That's fine if you had just logged in, and only Studio knows."""
    from playwright.sync_api import sync_playwright
    try:
        if _chrome_running():                      # a Mac's Chrome goes on without a window, so its cookies are there
            with sync_playwright() as p:
                browser = _connect(p, port, seconds=5)
                _save_login(browser.contexts[0])
                _close_browser(browser)
        if past_login or connected():
            log("  The window was closed. Checking whether you're logged in")
            if _look_in_studio():
                return True
    except Exception as e:
        log(f"  Couldn't check: {e}")
    _forget_login()
    return False


def _open_studio(port):
    """You're on www.beatstars.com. If that's because you just logged in, go on to Studio."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            ctx = _connect(p, port, seconds=5).contexts[0]
            page = next(page for page in ctx.pages if urlparse(page.url).netloc == SHOP)
            if _login_in(ctx.cookies()):
                page.goto(TRACKS, wait_until="commit")
        except Exception:                          # closed meanwhile; the next look finds out
            pass


def upload_track(audio_path, title, bpm=None, key=None, visibility="public",
                 genre="Hip Hop", tags=None, hidden=True, log=print, should_stop=None):
    """Create and publish a BeatStars track. Returns its share link
    (https://bsta.rs/…, or the full beatstars.com/beat/… URL as a fallback).

    hidden=True: BeatStars Studio refuses logins from headless Chrome, so this
    runs a real Chrome window but keeps it minimized/off-screen and gives
    focus back to your app. hidden=False shows it (handy for debugging).
    genre: used only if BeatStars' autofill leaves Genres empty (required).
    tags:  replace BeatStars' autofilled tags with these (it keeps max 3).
    """
    from playwright.sync_api import sync_playwright

    def check_stop():
        if should_stop and should_stop():
            raise BeatStarsCancelled("BeatStars upload cancelled")

    if not connected():
        raise BeatStarsLoginRequired()
    visibility = {"public": "PUBLIC", "unlisted": "UNLISTED", "private": "PRIVATE"}.get(
        visibility, "PUBLIC")
    upload_path, tmpdir = prepare_mp3(audio_path, title, log=log)
    log(f"  BeatStars: uploading {title}")
    try:
        with _profile_lock, sync_playwright() as p:
            ctx = _launch(p, hidden=hidden)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(30000)
            track_num = None
            published = inside = False
            try:
                page.goto(TRACKS, wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                if not _logged_in(page):
                    _forget_login()
                    raise BeatStarsLoginRequired()
                inside = True
                _close_popups(page)
                check_stop()

                # Create Track → upload box. Picking the file creates the track.
                page.locator("button:has-text('Create Track')").first.click()
                page.wait_for_timeout(1500)
                _close_popups(page)
                page.locator(".cdk-overlay-container input.uppy-Dashboard-input").first \
                    .set_input_files(upload_path)
                for _ in range(240):
                    created = re.search(r"/content/tracks/(?:new|edit)/TK(\d+)", page.url)
                    if created:
                        break
                    check_stop()
                    page.wait_for_timeout(500)
                else:
                    raise BeatStarsError("BeatStars didn't take the audio file")
                track_num = created.group(1)
                log(f"  BeatStars: track TK{track_num} created, processing audio…")
                _wait_processing(page, check_stop)

                # If the first drop didn't land in the Master slot, add it there.
                needs, row = _master_needs_file(page)
                if needs:
                    row.locator("button:has-text('Add')").first.click()
                    page.wait_for_timeout(1500)
                    page.locator(".cdk-overlay-container input.uppy-Dashboard-input").first \
                        .set_input_files(upload_path)
                    _wait_processing(page, check_stop)
                    if _master_needs_file(page)[0]:
                        raise BeatStarsError("master mp3 didn't attach")
                check_stop()
                if not _wait_processing(page, check_stop, timeout_s=90, want_genre=True):
                    log(f"  BeatStars: autofill left Genres empty — using '{genre}'")
                    _add_genre(page, genre)
                check_stop()

                # Our fields (BeatStars autofills genre/moods/tags/prices)
                page.fill("#title", title[:60])
                if bpm:
                    num = re.sub(r"[^\d.]", "", str(bpm))
                    if num:
                        page.fill("input[type=number]", str(int(round(float(num)))))
                if key:
                    sel = page.locator("select:has(option[value='A_MINOR'])").first
                    values = sel.locator("option").evaluate_all("os => os.map(o => o.value)")
                    for v in key_option_values(key):
                        if v in values:
                            sel.select_option(v)
                            break
                page.locator("select:has(option[value='PRIVATE'])").first.select_option(visibility)
                if tags:
                    _set_tags(page, tags, log=log)
                check_stop()

                # The master can still be finishing server-side ("main audio
                # file is missing") — wait and retry the publish a few times.
                link = page.locator(".cdk-overlay-container input[value^='https://bsta.rs']")
                url = None
                for attempt in range(8):
                    check_stop()
                    page.locator("button:has-text('Publish track')").first.click()
                    try:
                        link.first.wait_for(timeout=10000)
                        url = link.first.get_attribute("value")
                        break
                    except Exception:
                        body = page.locator("body").inner_text()
                        if "audio file is missing" in body or "still processing" in body.lower():
                            ok_btn = page.locator("button:has-text('OK')")
                            if ok_btn.count():
                                ok_btn.first.click()
                            log("  BeatStars: audio still processing, retrying publish…")
                            page.wait_for_timeout(5000)
                            continue
                        break
                try:
                    if not url:
                        raise BeatStarsError("no share link")
                except Exception:
                    body = page.locator("body").inner_text()
                    if "Share your" in body or page.url.endswith("/uploaded"):
                        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "beat"
                        url = f"https://www.beatstars.com/beat/{slug}-{track_num}"
                    else:
                        raise BeatStarsError("Publish didn't go through (a required field may be empty)")
                published = True
                log(f"  BeatStars: published {url}")
                return url
            except BeatStarsLoginRequired:
                raise
            except Exception as e:
                shot = None if isinstance(e, BeatStarsCancelled) else _screenshot(page, "error")
                if track_num and not published:
                    try:
                        _delete_track(page, track_num, log=log)
                    except Exception:
                        log(f"  BeatStars: couldn't delete draft TK{track_num} — remove it in Studio")
                if isinstance(e, BeatStarsCancelled):
                    raise
                if isinstance(e, BeatStarsError):
                    raise BeatStarsError(f"{e}" + (f" (screenshot: {shot})" if shot else "")) from e
                raise BeatStarsError(f"BeatStars automation failed: {e.__class__.__name__}: "
                                     f"{str(e).splitlines()[0][:200]}"
                                     + (f" (screenshot: {shot})" if shot else "")) from e
            finally:
                if inside:                  # BeatStars may have renewed the login, also when the upload failed
                    try:
                        _save_login(ctx)
                    except Exception:       # Chrome is gone. What we have still counts
                        pass
                _close(ctx)
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--login", action="store_true", help="open Chrome and log in to BeatStars")
    ap.add_argument("--upload", metavar="AUDIO")
    ap.add_argument("--title")
    ap.add_argument("--bpm")
    ap.add_argument("--key")
    ap.add_argument("--visibility", default="public", choices=["public", "unlisted", "private"])
    ap.add_argument("--genre", default="Hip Hop", help="fallback genre if autofill leaves it empty")
    ap.add_argument("--show", action="store_true", help="show the Chrome window while uploading")
    a = ap.parse_args()
    if a.login:
        login()
    elif a.upload:
        print(upload_track(a.upload, a.title or os.path.splitext(os.path.basename(a.upload))[0],
                           bpm=a.bpm, key=a.key, visibility=a.visibility, genre=a.genre,
                           hidden=not a.show))
    else:
        ap.print_help()
