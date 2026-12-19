# Back up and restore a reTerminal

Use two independent backups. The public repository contains only the rebuild instructions, code and print assets. Keep **all backups, inventories and checksums outside the checkout** on private, encrypted storage. An eMMC image can contain SSH host keys, Wi-Fi credentials, app keys, pairing state and deleted data.

| Goal | Use | Limit |
| --- | --- | --- |
| Recover settings or migrate to a different Pi | OctoPrint Backup & Restore plus a fresh OS for that board | The ZIP excludes the OS, kiosk profile, Caddy and Docker. Plugin versions can change during restore. |
| Replace an original CM4 reTerminal | Verified offline image of the whole eMMC user disk | Destination must have at least as many bytes as the source. A nominal capacity alone is insufficient. |
| Operate a second station alongside the first | Fresh install with separate machine and application identities | A raw duplicate would reuse credentials, host keys, browser pairing and the mDNS name. |

## Routine backup

While idle, create a backup in **OctoPrint → Settings → Backup & Restore**. Review upload and timelapse exclusions and download the ZIP to the PC. The [OctoPrint backup plugin](https://docs.octoprint.org/en/main/bundledplugins/backup.html) does not include previously generated backups. Record versions separately before upgrades. The following read-only checks run on the Pi.

```sh
uname -r
cat /etc/os-release
for unit in octoprint caddy avahi-daemon docker
do
    printf '%s ' "$unit"
    systemctl is-active "$unit"
done
systemctl --user is-active layer1-imx477
sudo -u rt-octoprint /var/lib/reterminal-octo/venv/bin/python -I -m pip --disable-pip-version-check list --format=freeze
```

Keep the full package list. A prefix filter would omit plugins such as `Bed-Visualizer`. Compare it with the [reference station](../station/README.md#what-has-been-verified) and check which plugins are enabled in Plugin Manager. Docker is optional if you do not use the slicer.

Run these checks as the desktop user while the kiosk is open. They print only the status of the optional [basic password store](../maintenance/README.md#handle-incomplete-http-replies-and-keyring-prompts) and [display timer](../display/README.md). The launcher contains the basic-store flag even when disabled. An autostart file alone cannot confirm that the timer started.

```sh
if pgrep -u "$(id -u)" -f 'chromium.* --password-store=basic .*--user-data-dir=[^ ]*/\.config/octoprint-kiosk( |$)' >/dev/null
then
    echo "Kiosk basic password store detected"
else
    echo "No running kiosk with the basic password store detected"
fi
if pgrep -u "$(id -u)" -f '^/usr/bin/swayidle -C /dev/null -w timeout 1800 /usr/bin/wlopm --off DSI-' >/dev/null
then
    echo "30-minute display timer running"
else
    echo "No matching 30-minute display timer detected"
fi
```

If installed, [record the slicer image](../station/SLICER.md#identify-the-running-image) and preserve its named volume separately while the container is stopped. OctoPrint's ZIP cannot restore that volume. Keep any modified Caddy sites, boot overlay settings and other local overrides private. Back up before updating firmware, plugins or the operating system.

## Full recovery image

### Preferred for this hardware — USB mass storage

1. Finish printing, let the hot end and bed cool, shut down cleanly and disconnect the printer. Follow [Seeed's switch instructions](https://wiki.seeedstudio.com/flash_different_os_to_emmc/) and use [rpiboot – Mass Storage Gadget](https://www.raspberrypi.com/documentation/computers/compute-module.html) as in the [flash guide](../setup/README.md).
2. Dismiss any Windows prompt to initialize, repair or format a volume. Identify the entire eMMC by model and exact byte count. Disconnect other removable drives to reduce ambiguity. The drive for the small FAT boot partition alone is insufficient.
3. Use a read-capable build of [USBImager](https://bztsrc.gitlab.io/usbimager/). Select the eMMC and choose **Read** for capture. Keep the image on an encrypted local disk. **Write erases the selected target.** Keep the source away from the PC when restoring a replacement.
4. Record the source byte count, date, hardware revision and repository commit. Compute the saved file's SHA-256 with `Get-FileHash -Algorithm SHA256 -LiteralPath <path>`. Verify it after copying. A checksum detects a changed file, but only a successful restore tests bootability.
5. Return the switch to normal and reassemble with the heatsink fitted before booting.

### SSH directly to a Windows PC

[OpenSSH](https://man.openbsd.org/ssh.1) can transport binary output with `ssh -T`. This avoids a second image on the Pi. It still needs an independent boot environment for a consistent raw capture. [Live filesystem changes](https://www.fsarchiver.org/live-backup/) can mix data from different times in one copy. Stopping OctoPrint alone leaves the operating system writing to the eMMC.

- First establish that this CM4 can boot a separate trusted rescue system with network access and SSH. Verify the rescue host key separately. An ordinary SSH session into the running installation does not meet this condition. If an independent boot is unavailable, use the USB method.
- In the rescue system, inspect `findmnt /`, `lsblk -b -o NAME,TYPE,SIZE,MODEL,MOUNTPOINTS` and `swapon --show`. Identify the eMMC by hardware and capacity, independent of device numbering. Require every source partition to be unmounted, with no active swap or other writers. Read the whole user disk including its partition table. Exclude separate boot and RPMB devices.
- Use a binary-safe receiver on the PC, for example Python opening a new private file in binary mode and reading SSH stdout. Keep diagnostics on stderr. Avoid a terminal, interactive sudo prompt in the data path, text pipelines and writes back to the source. Compression can happen on the PC. Use a temporary filename and reject interrupted transfers, nonzero exit codes or any short read.
- Compare the received uncompressed byte count and SHA-256 with the offline source. Verify compression integrity if used. Rename the file only after validation. Keep a second encrypted copy offline. Do not weaken SSH or grant permanent elevated access to automate this.

This is a capture plan. No rescue boot, image capture or restore is performed by the installation scripts.

## Restore test

Use a spare compatible unit and a destination at least as large as the source. Keep the original offline and the printer unplugged. Check the archive hash first, restore the image to the whole destination with write verification enabled, and return the switch to its normal position. A larger replacement may need a separate filesystem expansion.

On an isolated network, verify boot, DSI touch, Layer1 startup and pairing, name resolution, authenticated dashboard and camera, anonymous access denial, and the optional slicer. Test display sleep and wake. Verify OctoPrint serial settings and the correct printer profile before reconnecting USB. Test power-off only with the printer idle and cool. Record the outcome next to the private backup.

For a parallel deployment, provision a distinct hostname, [machine ID](https://www.freedesktop.org/software/systemd/man/latest/machine-id.html), SSH host keys and new client keys. Review auto-connect and any device-specific automations before use. For other Pi models install their supported OS first, restore the OctoPrint ZIP and adapt the display and camera configuration. The reTerminal image builder targets a specific Seeed image.
