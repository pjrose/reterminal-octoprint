# OctoPrint on the Seeed reTerminal

A standalone print station for the original **5-inch CM4 reTerminal** and a USB-connected Prusa i3 MK3S series printer. The reTerminal runs OctoPrint locally, opens Layer1 on its touchscreen and sits on a 63° printed stand. The stand carries the Pi-side Arducam B0282 board so the camera can sit by the printer.

## Build or recover a station

1. [Build the Seeed image, flash eMMC and pair Layer1](setup/README.md).
2. [Configure the MK3S+, plugins, Caddy and IMX477](station/README.md). The base installer stops before these steps.
3. [Configure the kiosk and shutdown](maintenance/README.md) and [enable 30-minute display sleep](display/README.md).
4. Optionally [install PancakeSlicer](station/SLICER.md) under `/slicer/`.
5. [Back up OctoPrint and build a recovery image over SSH or USB](recovery/README.md).

For an existing station, start with the [read-only checks](maintenance/README.md#check-the-station). The [verification table](station/README.md#what-has-been-verified) distinguishes past hardware observations from checks still needed after a rebuild.

## Rev E · Current stand

![Rev E stand with the B0282 board mounted behind the display and cable pointing toward USB-C](stand/RevE/Low-E-show.png)

Measure the narrow dimension of the plug housing. Print the fit check first. Both versions align the two ribbon slots and point the camera jack toward USB-C. Existing feet can be reused.

| Plug housing | Fit check | Bridge only | Bridge and two feet |
| --- | --- | --- | --- |
| Up to 12.8 mm | [Check Low-E](stand/PrusaSlicer/RevE/Check-Low-E.3mf) | [Bridge Low-E](stand/PrusaSlicer/RevE/Bridge-Low-E.3mf) | [Stand Low-E](stand/PrusaSlicer/RevE/Stand-Low-E.3mf) |
| Up to 15.0 mm | [Check TallPlug-E](stand/PrusaSlicer/RevE/Check-TallPlug-E.3mf) | [Bridge TallPlug-E](stand/PrusaSlicer/RevE/Bridge-TallPlug-E.3mf) | [Stand TallPlug-E](stand/PrusaSlicer/RevE/Stand-TallPlug-E.3mf) |

See [Rev E assembly, reference STEP models and CAD sources](stand/RevE/README.md) for fasteners, plug envelope assumptions and clearances. Use the [print-parts build artifact](https://github.com/pjrose/reterminal-octoprint/actions/workflows/stand.yml) for individual STEP and STL files.

## Earlier Rev D · Aligned39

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
| Camera | 15-pin CSI0 → short flex → B0282 adapter pair → IMX477. Full-field 2×2 binning, 640 × 480 MJPEG at a target of 30 fps, authenticated Caddy route and optional [live Layer1 Home preview](station/README.md#keep-the-newest-frame-during-printing). |
| Browser | `http://octoprint.local/` over a trusted LAN. Loopback access for the kiosk stays on port 5000. |
| Optional slicer | ARM64 PancakeSlicer under `/slicer/` with an internal Docker network and a per-application key |

**The adapter link carries CSI. Never connect it to an HDMI display or video source.**

Follow the [image build and pairing guide](setup/README.md). Configure the printer profile, camera stream and slicer connection separately. Disk images, printer backups, Wi-Fi credentials, API keys and client pairings stay local.

If the reTerminal opens the desktop after a hostname change or **More → System → Shut Down** fails in Layer1, start with the [read-only checks](maintenance/README.md). The two repairs are independent and optional.

## Verification

Run `python -m unittest discover -s tests -v` from the repository root with Python 3.11 or later. The tests cover the installer, timer, kiosk, permissions, camera frames, proxy rollback, pairing and 13 print plates. The [Linux build](.github/workflows/stand.yml) validates Caddy configurations and rebuilds and checks CAD geometry. These automated checks do not operate a physical printer.
