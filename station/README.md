# Configure the print station

Start with the [Seeed image and pairing guide](../setup/README.md). These steps complete the installation on the **original 5-inch CM4 reTerminal** with the USB-connected Original Prusa i3 MK3S+. Run only the sections you need. Leave the printer idle for restarts. Keep it disconnected during a rebuild until you have checked the profile and serial settings.

## What has been verified

| Component | Evidence from the reference setup | Verify after deployment |
| --- | --- | --- |
| Host | Debian GNU/Linux 13 (trixie), kernel `6.12.62+rpt-rpi-v8` on December 19, 2026. | Check the running kernel, display and touch input. |
| OctoPrint and Layer1 | OctoPrint 2.0.3 was active. Layer1 0.2.4 was installed and the paired touchscreen displayed video. | Sign in, power-cycle while idle and confirm the dashboard comes back paired. |
| Printer and plugins | The MK3S+ profile and AVRDUDE path test were previously reported working. The latest package check found Firmware Updater 1.16.0 and CancelObject 0.6.4. | Check the fitted nozzle, USB port, enabled plugins and matching firmware profile. |
| LAN access | Caddy and Avahi were active. Caddy previously served the dashboard at `http://octoprint.local/`. | Test login, live status updates and name resolution from a second device. |
| Kiosk and power | The 30-minute timer autostart file was present. Startup previously recovered after a hostname change. The power-off permission check passed with reboot and inhibitor override denied. | Test cold start, keyring behavior, display sleep and wake, and shutdown when idle and cool. |
| IMX477 | The sensor was detected at index 0 and the user service `layer1-imx477` was active. | Verify two live frames, touchscreen video and the authenticated browser stream. |
| PancakeSlicer | Docker was active and the `pancakeslicer` container was running. | [Check the image](SLICER.md#identify-the-running-image), test the saved OctoPrint connection and slice a small model on ARM64. |

The December 19 inventory also found FileCheck, FirmwareCheck and PiSupport at `2025.7.23` and octoprint-plugin-tool at `0.1.1`. Use these versions for comparison. The original package filter skipped names outside the `OctoPrint` prefix, including [Bed Level Visualizer](https://github.com/jneilliii/OctoPrint-BedLevelVisualizer/blob/master/pyproject.toml) (`Bed-Visualizer`). Use the [full package and process checks](../recovery/README.md#routine-backup) before a rebuild.

This is a rebuild guide. The Caddy example is a minimal equivalent configuration. The repository does not contain a dump of a live station, its browser profile or a private backup.

## 1. Name and connect the station

The managed proxy helpers expect hostname `octoprint` and site `octoprint.local`. Use this name on only one machine per LAN. Choose it **before pairing** on a new install. If needed, use the hostname option in `sudo raspi-config`, reboot when idle and verify `hostname`. The [kiosk guide](../maintenance/README.md) covers an old hostname lock. For a second station, adapt the name and proxy checks together before using the helpers.

On the Pi, check `systemctl is-active avahi-daemon octoprint`. Verify `http://octoprint.local:5000/` from a PC. If the LAN address works but the name fails, check mDNS support on the client and whether both devices share the same network segment. Do not forward the station's ports to the internet.

For the commands below, work in a checkout on the Pi as the graphical desktop user. Alternatively, copy the needed directories from the repository root on the PC. Replace `user` with the desktop login, verify the SSH host key, and use a fresh destination.

```sh
ssh user@octoprint.local 'mkdir -m 700 reterminal-setup'
scp -r station maintenance display user@octoprint.local:reterminal-setup/
ssh user@octoprint.local
cd ~/reterminal-setup
```

## 2. Restore the printer profile and plugins

In **Settings → Printer Profiles** select the MK3S+ profile. For a new profile use a rectangular 250 × 210 × 210 mm build volume, lower-left origin, heated bed and one direct-drive extruder. The recovered profile reference used a 0.4 mm nozzle. Confirm the actual nozzle before slicing. Start with port and baud rate set to **AUTO** in Serial Connector. Verify the connection and reported temperatures before enabling automatic connection. Avoid long Bowden load and unload presets on this direct-drive printer.

The installer gives the service account serial access through `dialout`. For the optional components, install the required packages on the Pi.

```sh
sudo apt update
sudo apt install avrdude caddy python3-picamera2
command -v avrdude
```

Use **Settings → Plugin Manager → Get More** for the following additional plugins. Restart OctoPrint while idle if prompted.

| Plugin | Configuration |
| --- | --- |
| [Firmware Updater](https://plugins.octoprint.org/plugins/firmwareupdater/) | Use AVRDUDE, test the executable path (normally `/usr/bin/avrdude`) and select the profile matching the actual Prusa board. Verify the profile independently before any flash. No firmware is bundled or flashed. |
| [Bed Level Visualizer](https://plugins.octoprint.org/plugins/bedlevelvisualizer/) | Configure only a probing sequence supported by the installed firmware. No custom probing script was recovered. |
| [CancelObject](https://plugins.octoprint.org/plugins/cancelobject/) | Enable object labels in the slicer. Verify a multi-object G-code file shows separate objects before printing. |

Layer1 comes from the base installer. Use **Application Keys** to check its pairing. The camera below runs as the desktop user, so granting the OctoPrint account direct camera access is unnecessary for that service. In PrusaSlicer, choose **OctoPrint** as the physical printer host, enter the station URL, create a separate app key locally and use **Test**. Keep exported physical printer presets private.

## 3. Kiosk, sleep and power

Run `python3 -I maintenance/check.py` before changing an existing desktop. On a paired installation use `python3 -I maintenance/kiosk.py install` to install the launcher that waits for Wayland and retries incomplete HTTP replies. The [kiosk and power guide](../maintenance/README.md) covers the optional keyring workaround, stale locks, safe permission check and exact OctoPrint shutdown command. Use the [display timer](../display/README.md) for 30-minute DSI sleep. The timer controls the display independently of printing.

## 4. Serve the dashboard without a port number

Use the [Caddyfile example](Caddyfile.example) only on a fresh installation with the packaged default site. Check `/etc/caddy/Caddyfile` first. If a working proxy or custom sites already exist, keep them and review the example side by side. **Never overwrite an existing camera or slicer route with the base example.**

```sh
sudo caddy validate --config station/Caddyfile.example --adapter caddyfile
sudo cp -an /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-station
sudo install -o root -g root -m 0644 station/Caddyfile.example /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

Check `http://octoprint.local/` in a browser. The template uses HTTP on a trusted private LAN. HTTP provides no encryption. Restrict network access to trusted clients. The installer still exposes OctoPrint on TCP 5000, so Caddy's route policies alone do not restrict that port. The optional slicer needs access from its private Docker bridge. For remote use, prefer an authenticated private network. To roll back the fresh-site change, restore the saved Caddyfile and reload Caddy.

### Short address for Layer1

From the PC, run `py .\station\remote.py user@octoprint.local webcam shortcut` against the existing OctoPrint Caddy site. This works independently of the camera. Sign in to OctoPrint and open [octoprint.local/layer1](http://octoprint.local/layer1). Caddy rewrites both `/layer1` and `/layer1/` to `/plugin/layer1/` through the existing OctoPrint proxy. Layer1 redirects to its normal page at `/plugin/layer1/static/index.html` so assets and settings resolve correctly. The browser keeps its existing pairing. Use `webcam undo-shortcut` to remove only the alias.

## 5. Enable the IMX477

With power disconnected, connect the short 15-pin flex to CSI0. Follow the [Rev E instructions](../stand/RevE/README.md). The Pi-side B0282 latch and jack face the case, with the jack pointing toward USB-C. The two adapters transport CSI over an HDMI cable. Never plug that cable into an HDMI video device.

Check `rpicam-hello --list-cameras` before starting a streamer. If camera 0 already reports `imx477`, leave the boot configuration alone. Otherwise verify the ribbon and CSI0 port, then follow the [Compute Module camera instructions](https://www.raspberrypi.com/documentation/computers/compute-module.html) and the [HQ camera guide](https://www.raspberrypi.com/documentation/accessories/high-quality-camera.html). For manual configuration of this single camera, back up the active boot configuration, disable camera auto-detection and use `dtoverlay=imx477,cam0` once. Preserve the Seeed display and touch overlays. Reboot and repeat detection. Resolve any other process using the sensor or TCP 8080 first.

```sh
python3 -I station/camera.py install
python3 -I station/camera.py verify
systemctl --user status layer1-imx477 --no-pager
ip -4 route show scope link
```

The service starts with the desktop user and binds only to `127.0.0.1:8080`. It requests the full-field IMX477 2028 x 1520 12-bit binned mode and scales to 640 x 480 MJPEG at a target of 30 fps. Set Classic Webcam's aspect ratio to 4:3. Select the connected private IPv4 subnet for your Wi-Fi or Ethernet interface from the route output. Substitute it for the example below. Do not use a Docker network.

```sh
sudo python3 -I station/webcam.py install --lan 10.90.91.0/24
sudo python3 -I station/webcam.py check
```

| Settings panel | Stream | Snapshot |
| --- | --- | --- |
| Layer1 Touch UI → Webcam, on the reTerminal | `http://127.0.0.1:8080/stream.mjpg` | `http://127.0.0.1:8080/snapshot.jpg` |
| Classic Webcam, through Caddy | `/webcam/stream.mjpg` | `http://127.0.0.1:8080/snapshot.jpg` |

Enable the camera in Layer1. Open **Control** through Caddy while signed in. The stream URL must return 401 or 403 in a private browser window. The snapshot is fetched on the Pi. Port 5000 bypasses Caddy and cannot serve the relative stream URL. IPv6 clients need an IPv4 connection to use the example's LAN policy. The local service also needs an active desktop login.

### Keep the newest frame during printing

Stock Layer1 Home polls still images at most once per second. For live Home video on the touchscreen and in paired LAN browsers, run this from the PC against the running camera installed by this project.

```powershell
py .\station\remote.py user@octoprint.local camera live
```

This runs `camera repair` as the desktop user followed by `home install` as the plugin owner. The second step saves the original Home module outside the web root in `/var/lib/reterminal-octo/layer1-home.before-live.js`, patches the installed plugin and checks the served bytes. If that check fails it rolls back the module, leaving the verified camera running. Reload Layer1 on each screen. The live preview stops while the tab is hidden, the model is selected or the full-screen camera is open. Other webcam URLs retain the original snapshot behavior. Use `home undo` to restore stock Home before upgrading Layer1. Updates can replace the module. Check compatibility before reapplying to a new version.

The camera service keeps one latest JPEG, limits the socket send buffer and writes the multipart delimiter immediately after each frame. A slow viewer skips ahead when the socket is writable again. The hardware encoder targets 2 Mb/s. Each LAN viewer has a separate 375,000 byte/s (3 Mb/s) ceiling. Local kiosk video is unpaced. TCP, Caddy and browsers can still buffer data. To measure actual delay during a print, compare a running stopwatch in the camera view with the same stopwatch in person.

The route checks the OctoPrint session at `/api/version`, restricts the stream to GET and removes cookies and API credentials before proxying frames. A failed validation or post-reload access check stops the install or restores the prior Caddyfile. Keep the automatic backups on the Pi private.

### Check stuttering on the physical screen

If Control and the PC preview are smooth but the reTerminal still shows a sequence of still pictures after an update, tap **More → System → Reload Screen** on the reTerminal. This reloads the running page without unpairing the display. Check Home again before changing the camera or display driver.

Keep the reTerminal awake with Home showing the camera. Run `py .\station\remote.py user@octoprint.local display check` on the PC. This samples six seconds of CPU use, local camera connections, display mode, graphics devices and throttling as the desktop user. It runs from standard input without installing anything or restarting a service. The reported CPU percentages are per core. The socket totals include Caddy clients. A DRM device open in Chromium indicates access to that device, but does not prove acceleration of a particular operation.

### OctoPrint works but Layer1 falls back to 3D

When Home switches back to **3D** or **Model** and full screen says **Camera stream unavailable**, check the Layer1 URLs above. The kiosk loads from `http://127.0.0.1:5000` and requests images on port 8080. [Chromium's same-site resource check](https://chromium.googlesource.com/chromium/src/+/HEAD/services/network/public/cpp/cross_origin_resource_policy.cc) excludes IP addresses across origins. A plain HTTP check can still retrieve both images. The current service permits embedding for same-site image requests with the local kiosk origin as the referrer. The loopback binding, host check and rejection of cross-site requests remain in place.

From the repository root on the PC, update an existing, running camera installed by this project or the original standalone repair tool.

```powershell
py .\station\remote.py user@octoprint.local camera repair
```

The equivalent command on the Pi is `python3 -I station/camera.py repair`. It checks the existing script and unit, briefly restarts only the camera during an upgrade and restores the old script if the check fails. Running it again verifies the new service without restarting it. The check reads one JPEG and samples up to 46 MJPEG frames each for the kiosk and LAN delivery modes. The minimum passing rates are 15 and 10 fps respectively. Both are measured on the Pi before Caddy and the network. No pictures are saved.

Close the full-screen error and tap the small **3D** or **Model** badge on Home to retry the snapshot. Tap the photo for live video. If the old video stopped on the PC, click **Refresh webcam view** on OctoPrint's Control tab. No re-pairing or reboot is needed.

### Show the camera in Layer1 on another computer

Opening [Layer1 on the LAN](http://octoprint.local/plugin/layer1/) starts a separate screen with its own pairing and layout. Layer1 assigns the camera URLs directly to image elements. A loopback URL therefore points to the computer running that browser. Keep the settings in the table above for the independent Pi kiosk.

Once the authenticated stream works on [OctoPrint Control](http://octoprint.local/#control), run the following from the repository root on the PC.

```powershell
py .\station\remote.py user@octoprint.local webcam layer1
```

This backs up and reloads Caddy. Only browsers using `http://octoprint.local/` get the additional Layer1 JavaScript module. It imports the upstream utilities, maps the two known local camera URLs to `/webcam/snapshot.jpg` and `/webcam/stream.mjpg` when Layer1 merges its settings, and leaves other camera addresses alone. The module depends on the pinned Layer1 version's `deepMerge` export. Neither the plugin files nor the camera settings are edited. The kiosk still opens port 5000 directly and can use the camera without LAN access.

Sign in to OctoPrint on the same browser and hostname, then reload Layer1. The session cookie authorizes both image requests. Pairing the screen alone does not provide this cookie. If the session expires, sign in again. Test the Home preview and **More → Camera**. If the model is showing, tap its small badge to switch back to the camera.

Re-run the command to verify compatibility after an update. Use `webcam undo-layer1` before removing the base webcam route or to remove only this extension. This leaves the original authenticated stream, kiosk and slicer in place.

## 6. Optional local slicing

See [PancakeSlicer setup and rollback](SLICER.md). Disable its route before changing the webcam network policy. To remove the webcam, restore the previous UI URLs, run `sudo python3 -I station/webcam.py undo` and then `python3 -I station/camera.py undo`.

## Windows shortcut

With a previously verified SSH host key, [remote.py](remote.py) transfers the selected helper over OpenSSH and runs it under the appropriate account. It accepts the same actions as the Pi scripts. Example checks from the repository root in PowerShell follow.

```powershell
py .\station\remote.py user@octoprint.local camera verify
py .\station\remote.py user@octoprint.local webcam check
py .\station\remote.py user@octoprint.local slicer check
```

Run the last command only if the slicer is installed. SSH or sudo may prompt. Supply credentials only at the system prompt. The tool uses a private temporary file and removes it on normal exit. For recovery planning see [Backups and imaging](../recovery/README.md).
