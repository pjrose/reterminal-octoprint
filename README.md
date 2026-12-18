# OctoPrint on the Seeed reTerminal

A standalone print station for the original **5-inch CM4 reTerminal** and a USB-connected Prusa i3 MK3S series printer. The reTerminal runs OctoPrint locally, opens Layer1 on its touchscreen and sits on a 63° printed stand. The stand carries the Pi-side Arducam B0282 board so the camera can sit by the printer.

[Install OctoPrint and Layer1](setup/README.md) · [Print and assemble the stand](stand/README.md) · [Set up display sleep](display/README.md)

## Choose the Rev C print

Measure the 15-pin ribbon **from tip to tip**. Start with the small test piece. Only print the full plate if the board sits flat, the latch closes, and the cable has slack.

| Ribbon | Fit check | Full plate | Modeled slack |
| --- | --- | --- | ---: |
| 60 mm | [Check Direct60](stand/PrusaSlicer/Check-Direct60.3mf) | [Stand Direct60](stand/PrusaSlicer/Stand-Direct60.3mf) | 1.4 mm |
| 50.8 mm (2 in) | [Check Direct51](stand/PrusaSlicer/Check-Direct51.3mf) | [Stand Direct51](stand/PrusaSlicer/Stand-Direct51.3mf) | 0.5 mm |

Each full plate contains one bridge and two feet. Set **PETG, 0.20 mm layers, five perimeters and 35% gyroid** in your slicer. The 3MFs contain the part geometry and layout. The [assembly instructions](stand/README.md) cover fastener lengths, cable orientation and the dry fit. The physical fit still needs verification.

[Download the Rev C STEP, STL and 3MF bundle](https://github.com/pjrose/reterminal-octoprint/actions/runs/50219620478/artifacts/17191513719) while available. GitHub requires sign-in for build artifacts. The [CadQuery source](stand/Source/) can regenerate every part after that download expires.

## Station setup

| Component | Configuration |
| --- | --- |
| Base image | Seeed reTerminal arm64 v1.1.8 with the original display and touch settings |
| Print server | OctoPrint 2.0.3 on port 5000, running under a dedicated systemd account |
| Touchscreen | [Layer1](https://github.com/tushgaurav/layer1/tree/2e5bfcdc515cef78693eaa226718f0ea2ef11cbd) in Chromium kiosk mode, 1.75× scale |
| Optional display timer | Turns off the DSI panel after 30 minutes of inactivity and wakes it on input. The print service keeps running. |
| Camera | 15-pin CSI0 → short flex → B0282 adapter pair linked by an HDMI cable → compatible CSI camera |

**The adapter link carries CSI. Never connect it to an HDMI display or video source.**

Follow the [image build and pairing guide](setup/README.md). Configure the printer profile, camera stream and slicer connection separately. Disk images, printer backups, Wi-Fi credentials, API keys and client pairings stay local.

## Verification

Run `python -m unittest discover -s tests -v` from the repository root with Python 3.11 or later. The tests check the embedded first-boot installer, image rejection, display timer behavior with simulated processes, and the contents of the four print plates. The [CAD build](.github/workflows/stand.yml) also verifies solid geometry, mesh connectivity, dimensions, volumes and bed placement.
