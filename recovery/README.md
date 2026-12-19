# Back up and restore a reTerminal

Use two independent backups. The public repository contains only the rebuild instructions, code and print assets. Keep **all backups, inventories and checksums outside the checkout** on private, encrypted storage. An eMMC image can contain SSH host keys, Wi-Fi credentials, app keys, pairing state and deleted data.

| Goal | Use | Limit |
| --- | --- | --- |
| Recover settings or migrate to a different Pi | OctoPrint Backup & Restore plus a fresh OS for that board | The ZIP excludes the OS, kiosk profile, Caddy and Docker. Plugin versions can change during restore. |
| Recover this dedicated station without opening the case | [SSH capture and Windows rebuild](#network-image-from-windows) | File-based copy with a maintenance window. The OS stays live. Test a restore on spare hardware. |
| Replace an original CM4 reTerminal | Verified offline image of the whole eMMC user disk | Destination must have at least as many bytes as the source. A nominal capacity alone is insufficient. |
| Operate a second station alongside the first | Fresh install with separate machine and application identities | A raw duplicate would reuse credentials, host keys, browser pairing and the mDNS name. |

## Routine backup

From PowerShell at the repo root, use `py .\recovery\backup.py user@octoprint.local "$HOME\Backups\OctoPrint"` with the printer idle. Replace the account and host with the ones you already use for SSH. The helper uses the [OctoPrint 2.0.3 backup command](https://github.com/OctoPrint/OctoPrint/blob/2.0.3/src/octoprint/plugins/backup/__init__.py) under the service account. It verifies the source SHA-256, all ZIP entries and the presence of settings and accounts. It requests no extra exclusions. The temporary ZIP needs free space on the Pi.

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

### Network image from Windows

Use this on the dedicated station described in this project. It requires Windows OpenSSH with the host key already verified, Python 3.11+, a working default WSL 2 Debian or Ubuntu distribution with GNU tar and e2fsprogs, and existing noninteractive sudo rights on the Pi. A normal SSH password prompt is fine. Keep passwords out of command arguments. If sudo requires a terminal, use the UI for the ZIP and the offline image method below. Do not loosen sudo or SSH policy.

1. Save any work on the reTerminal. Finish printing, let the machine cool and unplug the printer USB cable. Keep the reTerminal powered and connected to the LAN. Wired Ethernet is preferable. Suspend updates and keep the PC awake.
2. Use a trusted PC and source. The build unpacks your own archive as root inside WSL. Keep both WSL and the backup on encrypted storage. Allow at least four times the eMMC capacity across the Windows and WSL drives for scratch space and output.
3. Run the following from the repo root. Type `idle` when ready for the touchscreen session and print services to close. Use `--skip-zip` only if you already have a verified standalone backup.

```powershell
py .\recovery\image.py user@octoprint.local "$HOME\Backups\OctoPrint"
```

The tool saves a separate OctoPrint ZIP first. It checks the original two-partition eMMC layout, then temporarily stops active OctoPrint, display manager, Docker socket, Docker and containerd units. This ends the graphical session. It refuses other running Docker containers. It requests a restart of the previously active units in cleanup, with a 90-minute systemd timer as fallback. If interrupted, check the services and screen before reconnecting the printer. A capture exceeding the timer is invalid.

The PC receives the original MBR and FAT boot area in `boot.bin` and a compressed GNU tar copy of the root filesystem in `root.tar.gz`. `layout.json` records root size, label, UUID and hashes. The copy retains numeric IDs, ACLs, extended attributes and hard links. It excludes other mounts, volatile files, logs and active swap. Avoid installations and configuration changes during the copy. The operating system continues to run, so this cannot guarantee a single point in time. Use the offline option for an exact clone.

WSL creates a new ext4 file with the original root identity, runs read-only `e2fsck` and checks for the OctoPrint configuration. The PC reads the final gzip file back to verify boot data, root UUID, length and SHA-256. Use **reTerminal.img.gz** for recovery. The image ends at the end of the root partition. Files ending in `.partial` are incomplete. Keep the whole directory private. If only the WSL build failed, use `py .\recovery\image.py --rebuild "<your capture directory>"` after moving aside any partial image. Never run this on a third-party archive.

For recovery, decompress to `.img` and write the whole image to a compatible replacement using verified imaging software. Skip OS customization. Follow the restore test below. Neither archive checks nor filesystem checks establish bootability.

#### Retry a large transfer

If the previous `root.tar.gz` or `root.tar.gz.partial` is a complete gzip stream, use the following command for a fresh capture. This is useful when tar reports a change near the end of a copy. A gzip integrity check alone cannot establish that every source file was read successfully. Keep the separate OctoPrint ZIP.

```powershell
py .\recovery\retry.py user@octoprint.local "<your previous capture directory>"
```

Use the same printer and desktop precautions as for the first capture. The PC first decompresses the archive to private temporary storage, requiring additional space for the uncompressed files. Wait for the SSH prompt. The Pi reads the boot area and creates a new tar stream. Matching blocks are copied from the private local cache. New data travels over SSH. The PC compares the entire reconstructed tar stream and the decompressed readback with the Pi's new SHA-256, then runs the usual image build. The new directory is beside the old one. The earlier files stay untouched. For truncated gzip data, run the original capture command instead.

### Preferred for this hardware — USB mass storage

1. Finish printing, let the hot end and bed cool, shut down cleanly and disconnect the printer. Follow [Seeed's switch instructions](https://wiki.seeedstudio.com/flash_different_os_to_emmc/) and use [rpiboot – Mass Storage Gadget](https://www.raspberrypi.com/documentation/computers/compute-module.html) as in the [flash guide](../setup/README.md).
2. Dismiss any Windows prompt to initialize, repair or format a volume. Identify the entire eMMC by model and exact byte count. Disconnect other removable drives to reduce ambiguity. The drive for the small FAT boot partition alone is insufficient.
3. Use a read-capable build of [USBImager](https://bztsrc.gitlab.io/usbimager/). Select the eMMC and choose **Read** for capture. Keep the image on an encrypted local disk. **Write erases the selected target.** Keep the source away from the PC when restoring a replacement.
4. Record the source byte count, date, hardware revision and repository commit. Compute the saved file's SHA-256 with `Get-FileHash -Algorithm SHA256 -LiteralPath <path>`. Verify it after copying. A checksum detects a changed file, but only a successful restore tests bootability.
5. Return the switch to normal and reassemble with the heatsink fitted before booting.

### Raw SSH capture from an independent rescue system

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
