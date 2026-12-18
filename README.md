# OctoPrint on the Seeed reTerminal

A standalone print station for the original **5-inch CM4 reTerminal** and a USB-connected Prusa i3 MK3S series printer. The reTerminal runs OctoPrint locally, opens Layer1 on its touchscreen and sits on a 63° printed stand. The stand carries the Pi-side Arducam B0282 board so the camera can sit by the printer.

[Install OctoPrint and Layer1](setup/README.md) · [Print and assemble the stand](stand/README.md) · [Set up display sleep](display/README.md) · [Repair kiosk startup and shutdown](maintenance/README.md)

## Rev D · Aligned39

![Rear of the 63° stand with the camera cable exiting toward USB-C](stand/Aligned39.png)

Viewed from behind, the HDMI-shaped jack points **right toward USB-C**. The board and case slots line up. The latch faces the case. Check your actual adapter and cable before printing the full stand.

| What you need | Download | Contents |
| --- | --- | --- |
| Check the board and plug fit first | [Check-Aligned39.3mf](stand/PrusaSlicer/Check-Aligned39.3mf) | Four PCB posts and two case mounting points |
| Reuse your Rev B or C feet | [Bridge-Aligned39.3mf](stand/PrusaSlicer/Bridge-Aligned39.3mf) | Bridge only |
| Build a complete stand | [Stand-Aligned39.3mf](stand/PrusaSlicer/Stand-Aligned39.3mf) | Bridge and two feet |

See [Rev D assembly and clearances](stand/README.md) for fasteners and print settings. The [latest successful build](https://github.com/pjrose/reterminal-octoprint/actions/workflows/stand.yml) provides the printable STEP, STL and 3MF files under **Artifacts → print-parts**. GitHub requires sign-in for artifacts. The 3MF links above stay available after the artifact expires.

## Earlier Rev C · Left-facing jack

Measure the 15-pin ribbon **from tip to tip**. Start with the small test piece. Only print the full plate if the board sits flat, the latch closes, and the cable has slack.

| Ribbon | Fit check | Full plate | Modeled slack |
| --- | --- | --- | ---: |
| 60 mm | [Check Direct60](stand/PrusaSlicer/Check-Direct60.3mf) | [Stand Direct60](stand/PrusaSlicer/Stand-Direct60.3mf) | 1.4 mm |
| 50.8 mm (2 in) | [Check Direct51](stand/PrusaSlicer/Check-Direct51.3mf) | [Stand Direct51](stand/PrusaSlicer/Stand-Direct51.3mf) | 0.5 mm |

Use the [Rev C routing guide](stand/README.md#rev-c) for these two plates only.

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

If the reTerminal opens the desktop after a hostname change or **More → System → Shut Down** fails in Layer1, start with the [read-only checks](maintenance/README.md). The two repairs are independent and optional.

## Verification

Run `python -m unittest discover -s tests -v` from the repository root with Python 3.11 or later. The tests check the embedded first-boot installer, image rejection, display timer behavior with simulated processes, and the contents of all seven print plates. The [CAD build](.github/workflows/stand.yml) also verifies solid geometry, mesh connectivity, dimensions, volumes and bed placement.
