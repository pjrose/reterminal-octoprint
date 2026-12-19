# Layer1 startup and power-off

These helpers target an existing, paired 5-inch CM4 reTerminal running the [repo installer](../setup/README.md), a Wayland desktop and the dedicated `rt-octoprint` service account. They leave OctoPrint running. Start with the read-only check, then use only the repair you need.

## Check the station

Use the **desktop account** on the Pi. From a PC, run these commands in the repository root. Replace `user@host` with the desktop login and the current hostname or IP. Pick a fresh directory name if `reterminal-maint` exists. Verify the SSH host key if prompted.

```sh
scp -r maintenance user@host:reterminal-maint
ssh user@host 'cd reterminal-maint && python3 -I check.py'
```

[check.py](check.py) prints status flags and matching error categories. It reads no credentials. A redirect from the OctoPrint home page can be a normal login redirect. Look for **Layer1 200** and **Wayland True**. If the plugin page is unavailable, check `systemctl status octoprint` and the Layer1 plugin first. Without Wayland, sign in to the graphical desktop.

## Restore the paired screen

A hostname change can strand Chromium's `SingletonLock` under the previous computer name. When the profile exists, the kiosk is stopped and the check reports `different-hostname`, confirm that this is the same Pi with a local profile. Replace `reterminal` below with the **old** hostname without the .local suffix.

```sh
ssh user@host 'cd reterminal-maint && python3 -I kiosk.py install --previous-host reterminal'
```

Omit `--previous-host reterminal` for a normal install without a hostname change. [kiosk.py](kiosk.py) checks ownership, local filesystem type and running Chromium processes before moving old-host singleton links into an `old-host-*` directory inside the existing profile. It preserves pairing and site data. Never remove a live lock or use this recovery on a shared profile.

The user autostart entry overrides the stock entry with the same filename. It waits up to five minutes for the Wayland socket and the Layer1 page, then opens Chromium at 1.75× in kiosk mode using `~/.config/octoprint-kiosk`. The existing disable marker still works. Installation also starts the kiosk in the current desktop session. Confirm the paired dashboard appears. A running browser process alone cannot confirm what is on screen.

To retry after closing the window or inspect the manual launch, run on the Pi as the desktop user

```sh
cd ~/reterminal-maint
python3 -I kiosk.py start
journalctl --user -b -u reterminal-kiosk -n 30 --no-pager
```

To restore the original system launcher for the next login, run `python3 -I kiosk.py undo` in that directory. This leaves the current browser and its profile alone.

## Handle incomplete HTTP replies and keyring prompts

The managed launcher retries a malformed HTTP status line during startup, including a transient `BadStatusLine`. Reinstall the current launcher to pick up the change. The camera is now [a separate service](../station/README.md#5-enable-the-imx477). An older standalone repair script is unnecessary.

If the dedicated kiosk profile still asks to unlock the login keyring at startup, use the following from the maintenance directory on the Pi, without sudo.

```sh
python3 -I kiosk.py install --basic-store
```

This opts **only the dedicated kiosk** into Chromium's basic password store. It weakens protection for saved browser data. Never save passwords in this profile or use it for general browsing. It leaves the desktop keyring alone. The change takes effect at the next browser launch. Check pairing again after signing out and back in. Use `python3 -I kiosk.py install` without the flag to restore normal password storage. When starting manually with `kiosk.py start`, pass the same flag if required.

## Enable shutdown from Layer1

An OctoPrint command that relies on sudo elevation fails under [NoNewPrivileges](https://man7.org/linux/man-pages/man5/systemd.exec.5.html). Keep that setting enabled. This opt-in change lets the OctoPrint service, including its plugins, power off the host even with multiple sessions open. Review installed plugins and limit OctoPrint's System permission to trusted operators.

1. Run the following from the PC. Check that it reports **Verified power-off** before changing OctoPrint.

   ```sh
   ssh -t user@host 'cd reterminal-maint && sudo python3 -I power.py install'
   ```

2. In OctoPrint open **Settings → Server → Commands**. Record the current **Shutdown system** value locally for rollback. Replace that field alone with the line below and save. Reauthenticate in OctoPrint if prompted. **Do not execute this command in a terminal. It powers off the host.**

   ```text
   /usr/bin/busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager PowerOff b false
   ```

3. Reopen Settings and verify the saved value. Keep printer firmware shutdown actions disabled. To check authorization again without powering off, use `sudo python3 -I power.py check` in the Pi's maintenance directory.
4. For a physical test, wait until the printer is idle and cool. Save work in all sessions. Use **More → System → Shut Down** on the touchscreen and confirm. Check that the Pi halts, then power it back up and verify Layer1 comes up paired.

[power.py](power.py) installs one managed [polkit rule](https://polkit.pages.freedesktop.org/polkit/polkit.8.html) under `/etc/polkit-1/rules.d/`. It checks the dedicated account, unit and privilege restriction. If unit metadata is unavailable, it checks the exact cgroup v2 path and the process privilege flag. The only grants are [logind](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html) power-off and power-off with multiple sessions. The installer checks the live service process with `pkcheck`, verifies that reboot and inhibitor override stay unauthorized, and rolls back a newly installed rule on failure. It never issues a shutdown or changes OctoPrint settings.

If authorization fails, inspect `journalctl -b -u polkit` and `systemctl show octoprint -p User -p NoNewPrivileges -p ControlGroup`. Leave the shutdown setting alone until the check passes. To undo, restore the previous command in OctoPrint and run `sudo python3 -I power.py undo` on the Pi. Custom rules are left intact.
