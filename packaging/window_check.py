# packaging/window_check.py
"""Open the app's window from the code and use its page: add a beat, cancel it halfway and retry, try to close
the window, then quit. It changes the settings of whoever runs it, so it's meant for the build machines."""
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# A 14 second kick pattern, made in the page and dropped into the list like a file
ADD_BEAT = """(() => {
  const rate = 22050, n = rate * 14, d = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at, s) => [...s].forEach((c, i) => d.setUint8(at + i, c.charCodeAt(0)));
  text(0, 'RIFF'); d.setUint32(4, 36 + n * 2, true); text(8, 'WAVEfmt '); d.setUint32(16, 16, true); d.setUint16(20, 1, true); d.setUint16(22, 1, true);
  d.setUint32(24, rate, true); d.setUint32(28, rate * 2, true); d.setUint16(32, 2, true); d.setUint16(34, 16, true); text(36, 'data'); d.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) { const s = (i % (rate / 2)) / rate; d.setInt16(44 + i * 2, 28000 * Math.exp(-6 * s) * Math.sin(2 * Math.PI * 60 * s), true); }
  addAny([new File([d.buffer], 'Window test 120.wav')]);
})()"""


def use_it(gui, window, problems):
    def until(what, test, seconds=120):
        end = time.time() + seconds
        while time.time() < end:
            if test():
                print(what, flush=True)
                return
            time.sleep(0.3)
        raise TimeoutError(what)
    try:
        until("window is ready", gui._ready.is_set)
        js = window._window.evaluate_js
        if not gui.app.page_choices().get("opts"):       # nobody has used the app here yet
            until("the first open says welcome", lambda: js("document.getElementById('guide').open"), 20)
            js("document.getElementById('guideClose').click()")
        js("document.querySelector('#accounts button:last-child').click()")
        until("an account's button opens its settings", lambda: js("document.getElementById('settings').open"), 20)
        js("document.getElementById('settingsCancel').click()")
        js(ADD_BEAT)
        until("the beat and its waveform show", lambda: js("items.length === 1 && !!items[0].wave"))
        for theme in ("light", "dark"):
            js(f"openSettings(); document.querySelector('#themes input[value={theme}]').click(); settingsForm.requestSubmit()")
            until(f"{theme} mode is kept", lambda: (gui.app.page_choices().get("opts") or {}).get("theme") == theme and not js("settings.open"), 30)
            assert js("document.documentElement.classList.contains('dark')") == (theme == "dark"), f"the page isn't {theme}"
            if window.system.MAC:                       # the whole app is, title bar included, so WebKit says so too
                until(f"the window is {theme} too", lambda: js("systemDark.matches") == (theme == "dark"), 10)
            elif window.system.WINDOWS:
                until(f"the title bar is {theme} too", lambda: window._window.native.is_dark_theme() == (theme == "dark"), 10)
        js("document.querySelector('#schemes input[value=ocean]').click(); document.getElementById('skip').checked = true; document.getElementById('start').click()")
        until("it renders", lambda: js("items[0].status").startswith("rendering"))
        assert gui.app.page_choices()["opts"]["scheme"] == "ocean", "the page's choices aren't kept"
        js("[...items[0].node.querySelectorAll('button')].find(b => b.textContent === 'Cancel').click()")
        until("cancel stops it", lambda: js("items[0].status") == "cancelled", 30)
        assert not list(gui.app.RENDERS.glob("Window_test*")), "a cancelled render left its video behind"
        js("[...items[0].node.querySelectorAll('button')].find(b => b.textContent === 'Retry').click()")
        until("retry renders it again", lambda: js("items[0].status").startswith("rendering"))
        assert window._window.events.closing.set(), "the window closed in the middle of a render"
        until("closing asks first", lambda: js("document.getElementById('quitting').open"))
        js("document.getElementById('quitNow').click()")
        until("it quits", gui._stop.is_set)
    except Exception as e:
        problems.append(e)
        gui._quit()


def main():
    import gui
    from src import window
    problems = []
    sys.argv = ["gui.py", "--port", "8799"]
    threading.Thread(target=use_it, args=(gui, window, problems), daemon=True).start()
    gui.main()
    if problems:
        if os.environ.get("GITHUB_ACTIONS"):           # on the run's own page, next to the failed step
            print(f"::error title=Window check::{problems[0]!r}", flush=True)
        raise SystemExit(f"FAILED: {problems[0]!r}")
    assert not list(gui.app.RENDERS.glob("Window_test*")), "a cancelled render left its video behind"
    print("ALL FINE")


if __name__ == "__main__":              # render workers import this file again
    main()
