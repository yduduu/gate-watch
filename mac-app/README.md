# Gate Watch for Mac

A Mac window and menu-bar light around `gate_watch.py`, guarded by Peewee, our family's poodle. It also serves a small page for the family's phones.

![The Mac app with the gate closed and open](../docs/images/mac-app.png)

The camera pictures above are drawn for this page. They are not from a real camera.

## What it adds

- The gate on screen slides with the real one, and the sky follows the time of day.
- **Watch live** streams for one minute, then stops by itself to save mobile data. You can switch lens, take a photo or record up to three minutes.
- Today's openings are drawn as a fence. A missing picket means the gate was open.
- **Watch with the lid closed** keeps the Mac awake. It ends at 20% battery, or after ten minutes away from the home network without a charger.
- English and Chinese, chosen separately for the window and for the Telegram alerts.
- Every sound is synthesised by `sounds.py`. Nothing is recorded or borrowed.

## Build it

First set up `gate_watch.py` as the main README explains, with its virtual environment in a folder called `venv`. Then, with the Python version you use there:

```bash
pip install pillow
pip download -d wheels --only-binary=:all: pyobjc-framework-Cocoa pyobjc-framework-WebKit segno
python build.py wheels
```

Move `dist/Gate Watch.app` next to `gate_watch.py` and open it. The app isn't signed or notarised, so macOS asks you to confirm it the first time.

## The phone page

<img src="../docs/images/phone-page.png" alt="The phone page" width="260">

Turn on **Page for the family's phones** in Settings, scan the code, and add the page to the Home Screen.

- It is reachable only inside your own [Tailscale](https://tailscale.com) network. Tailscale Serve passes the calls to a server that listens on `127.0.0.1`.
- The address holds a random key. Without it, every path answers 404. **New link** replaces it.
- It is read-only. Nothing on it can change a setting.
- If the Mac doesn't answer, it says so. It never keeps showing an old "closed".

If your tailnet has its own access rules, allow TCP port 8765 to the Mac. Without that rule the phone waits and then shows a blank page.

## Tests

```bash
pip install pytest segno
pytest tests
```

The live-view tests use the simulated camera and need `ffmpeg`. The layout test needs the built app, Playwright and Chrome, and is skipped without the first two.

## Pictures

Peewee, the toys and the gate were made with Gemini from my own photos, then cut out and lit for each time of day. The street is drawn by `street.py` and is not our home.
