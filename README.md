# Gate Watch

I made this small project to help my family. Our gate sometimes gets left open, and the camera's app could only tell us that *something moved*. My parents needed a simpler answer: **is the gate still open?**

Gate Watch uses the V380 Pro camera we already had. It works out whether the gate is **closed**, **open a little**, **open wide** or **fully open**, and messages our family Telegram group when it has been left open.

I built it with an AI assistant (Claude). [How I worked with AI](docs/AI-WORKFLOW.md) lists [the ideas that came from me](docs/AI-WORKFLOW.md#ideas-that-came-from-me), what the AI did, and where I had to correct its direction.

![Peewee guarding the gate in the Mac app](docs/images/mac-app.png)

Peewee, our poodle, guards the gate in the [Mac app](mac-app/README.md). The camera pictures in this image are drawn, not real.

## What it does

- Recognises four gate positions from a few examples you teach it
- Stays silent for quick openings and alerts only after a set number of minutes
- Can alert immediately during chosen night hours
- Adds a picture of the gate to each "open" alert
- Has buttons for "I'm closing it", "remind me in 30 minutes" and "open on purpose, 2 hours"
- Can send one bedtime message saying whether the gate is closed
- Says when the gate is closed again and how long it was open
- Warns if the camera goes offline or the view is unclear
- Sends a daily "still running" message and answers `/status` in the Telegram group
- Can warn you when the program, computer or internet stops, using [Healthchecks.io](https://healthchecks.io)
- Answers `/photo` in the group, with two tap buttons for people who don't type commands
- Sends its messages in English or Chinese
- Learns new lighting by itself, but only from moments when it is already sure
- Can save data by taking one picture every few seconds instead of streaming
- Runs on Windows and macOS with double-click launchers
- Has a [Mac app](mac-app/README.md) with a live view, and a read-only page for the family's phones

## What the family sees

```text
🔴 Door left OPEN
   Open for 5 minutes. Now: OPEN WIDE. Please close it.

🟢 Door is CLOSED now
   At 10:42 PM. It was open for 5 minutes.

/status
✅ Running. Gate is CLOSED.
```

## How it works

```mermaid
flowchart LR
    A[V380 camera] -->|encrypted video, local network| B[Decrypt and decode]
    B --> C[Compare the gate area<br/>with taught examples]
    C --> D[Require 4 matching<br/>readings in a row]
    D --> E{Open too long,<br/>or night hours?}
    E -->|yes| F[Telegram group]
    E -->|no| G[Log only]
    F -. if Telegram fails .-> H[ntfy]
```

**Reading the camera.** My camera had RTSP and ONVIF switched off, with no setting to enable them. The program logs in on the camera's own port (8800) and decrypts the H.264 or H.265 stream directly. The protocol work comes from two open-source projects, credited below.

**Recognising the gate.** Each picture is cropped to the gate, shrunk to 96 x 96, and turned into brightness and edge patterns that ignore overall light level. The program compares these with the taught examples. If neither "open" nor "closed" is a clear match, it answers "unsure" and doesn't change the state. There is no neural network and no cloud processing.

**Avoiding false alerts.** A state counts only after four matching readings in a row, so someone walking past doesn't trigger an alert.

## Results

I tested it on one dual-lens V380 camera and a real sliding gate.

| Check | Result |
|---|---|
| Gate opened and closed at night | Each position in the logged test was recorded correctly |
| Time for Telegram to accept an alert | About 1 to 3 seconds after detection |
| Left open for 5 minutes | One alert, then one message when it closed |
| `/status` in the Telegram group | Replied with the correct gate position |
| Simulated camera formats | 5 of 5 decoded, covering H.264 and H.265 |
| Live view in the Mac app | Worked with the real camera |
| Phone page on an iPhone | Opened over Tailscale, with a new picture about every 10 seconds |
| Platforms used | macOS on Apple silicon, Windows 10 Pro |

This is two days of real-world testing, not a long-term accuracy study.

## Getting started

You need Python 3.9 or newer and a V380 camera on the same network.

**Windows:** copy `gate_watch.py` and everything in `launchers/windows` into one folder, then double-click the numbered files in order.

**macOS or Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python gate_watch.py connect     # log in to the camera
python gate_watch.py setup       # draw a box around the gate and teach it
python gate_watch.py telegram    # connect a Telegram group
python gate_watch.py settings    # choose the alert delay, night hours and bedtime check
python gate_watch.py stopalert   # optional: be told if the program stops
python gate_watch.py watch       # start watching
```

Teach it again in daylight and at night with `python gate_watch.py teach all`. The two look very different to a camera.

If `admin` is rejected as the username, check the device username in the V380 Pro app. On my camera it had to be set there first.

## Security and privacy

- Video stays on the local network. An "open" alert sends one cropped picture of the gate area to the family's Telegram group, so that picture passes through Telegram's servers. The ntfy backup gets text only.
- The camera password and bot token are stored in `door_data/config.json`. On macOS and Linux only your user account can read it. On Windows, protect the PC account itself.
- They are **not encrypted at rest**, so anyone with access to that account can read them.
- `door_data/` is in `.gitignore`. Never commit it.
- Passwords and tokens are never written to the logs.
- Only connect to cameras you own or have permission to use.

- The phone page stays inside a private Tailscale network and needs a random key in its address. See [how it is protected](mac-app/README.md#the-phone-page).

## Limits

- It depends on an unofficial protocol, so a camera update could break it.
- If the computer, power or internet fails, alerts stop. Without the optional stop alert, the missing daily message is the only sign.
- It needs new examples if the camera moves or the lighting changes a lot.
- It is a reminder for a household, not a certified security alarm.

## Tests

```bash
pip install pytest
pytest
```

The tests include a simulated V380 camera that checks the login and sends encrypted video. Those tests need `ffmpeg` and are skipped without it.

## Credits

The V380 login and decryption steps are based on two MIT-licensed projects:

- [AspirantDrago/V380Decoder](https://github.com/AspirantDrago/V380Decoder)
- [zmutclik/v380_stream](https://github.com/zmutclik/v380_stream)

Their notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). This project is not affiliated with V380 or its maker.
