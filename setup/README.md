# Install OctoPrint and Layer1 on the reTerminal

Use the original 5-inch CM4 reTerminal with eMMC. Leave the printer disconnected during setup. Back up any existing OctoPrint installation and files you need before flashing.

## Build an image on Windows

Use Python 3.11 or later and allow at least 8 GB of free space. Download the **2026-01-09 reTerminal-arm64** image from [Seeed's image table](https://github.com/Seeed-Studio/pi-gen-expand). Save `Raspbian-reTerminal-arm64-v1.1.8.tar.xz` in Downloads. Leave it compressed.

The build sets the Wi-Fi country to **US** and the timezone to **America/Chicago**. For other regions, edit the destination country in both the replacement and read-back check in [prepare.py](prepare.py) and set the timezone in `config()` before building.

From the repository root in PowerShell, run

```powershell
py .\setup\prepare.py
```

To use another download location, pass the full path to the compressed file as the first argument. The script decompresses the image, checks the original SHA-256 and patches the existing FAT allocations for `user-data` and `cmdline.txt`. It embeds [setup.py](setup.py) and verifies the boot files. It writes `setup/reTerminal-OctoPrint.img` and refuses to overwrite an existing build or incomplete output.

<details>
<summary>Reference SHA-256 values</summary>

| File | SHA-256 |
| --- | --- |
| Seeed download | `39e6cf445c744ee17c2d800a43db1eddb5a6416fadf8bc7432c0b66022af21e5` |
| Decompressed vendor image | `e7f4d3749672fae8af4193bfa98d6180e060e4505c712c5203f91e705c07df0d` |
| Custom image built with CPython 3.14.6 on Windows | `da47b32008b9adb3b0407c0b030ac9bb45271a692e4fe44be93c33b7c4217a97` |

The vendor image must match exactly. Python and zlib versions may produce different gzip streams for the same embedded installer, so the final image hash can vary. Use `Get-FileHash .\setup\reTerminal-OctoPrint.img` in PowerShell.

</details>

## Flash eMMC

**Writing the image erases the selected drive.** Check its identity and capacity before writing. Dismiss any Windows format prompts.

1. Shut down, disconnect power and follow [Seeed's illustrated instructions](https://wiki.seeedstudio.com/reTerminal/) to set the CM4 switch to USB boot. The switch is accessible after removing the back and heatsink.
2. Run [rpiboot](https://github.com/raspberrypi/usbboot) in Mass Storage Gadget mode. Connect a USB data cable and wait for the eMMC device, typically `mmcblk0`.
3. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), choose Raspberry Pi 4 or skip model filtering. Choose **Use custom**, select the generated image, and select the whole eMMC device. Skip OS customization to preserve cloud-init.
4. Write and verify. Disconnect power, restore the normal boot switch position, refit the heatsink and cover, then power on.

## Pair the touchscreen

1. Complete the desktop wizard if shown. Change any factory password immediately with `passwd`. The vendor image enables SSH. Use a trusted LAN and keep port 5000 off the public internet.
2. Connect Wi-Fi from the desktop or plug in Ethernet. The first-boot service waits for internet access, installs dependencies, creates a virtual environment and starts OctoPrint. Allow several minutes. Failed setup attempts retry after three minutes.
3. Open [http://reterminal.local:5000/](http://reterminal.local:5000/) from a PC. If you renamed the host, use its new name. If name resolution fails, run `hostname -I` on the Pi and open its LAN address on port 5000.
4. Finish the OctoPrint wizard, create your administrator account, and set the printer profile to match the machine. Approve the pairing request from your own Layer1 screen. If the kiosk has not appeared, sign out of the desktop and back in after setup finishes.
5. Follow the [station configuration guide](../station/README.md) for the MK3S+ profile, USB, plugins, Caddy, camera and optional slicer. The installer does not restore a backup, pair a client or select a camera sensor.

Use the existing DSI desktop. Skip Layer1's separate SPI display installer. The kiosk loads `http://127.0.0.1:5000/plugin/layer1/static/index.html`. Press **Alt+F4** to close Chromium for the session. OctoPrint keeps running.

## Troubleshooting

```sh
cloud-init status --long
sudo journalctl -u reterminal-setup -b -n 80 --no-pager
sudo systemctl status octoprint --no-pager
sudo journalctl -u octoprint -b -n 50 --no-pager
```

An inactive setup unit is normal after successful installation. On a fresh Seeed image where cloud-init never registered the service, copy `setup.py` to the device and run `sudo python3 setup.py` in that folder. A completed installation is marked by `/var/lib/reterminal-octo-installed`.

OctoPrint runs as `rt-octoprint` with serial access through `dialout`. Its data lives in `/var/lib/reterminal-octo/.octoprint`. Use OctoPrint's backup tool before updates. Restart the service only while the printer is idle. This setup gives the service no privileged OS shutdown command.

For a desktop with no Layer1 window after renaming the Pi, or a shutdown command that fails under `NoNewPrivileges=yes`, use the [kiosk and power-off repair guide](../maintenance/README.md). It covers the local profile lock, a Wayland startup check and an optional polkit rule.

To launch the screen manually, run `python3 /usr/local/sbin/reterminal-octo screen` from a terminal in the logged-in desktop session. Check for an existing kiosk or a disable marker first.

To disable kiosk startup for the current desktop account, run

```sh
mkdir -p ~/.config
touch ~/.config/disable-octo-kiosk
```

To re-enable it, run `rm -f ~/.config/disable-octo-kiosk` and sign back in. For screen sleep use the [optional timer](../display/README.md).
