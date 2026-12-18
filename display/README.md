# Optional 30-minute screen timer

The timer runs in the desktop user's Wayland session. It uses `swayidle` and `wlopm` to power down the built-in DSI panel after 1,800 seconds of inactivity and wake it on input. It leaves OctoPrint running. A print in progress does not reset the idle timer.

Start with the desktop logged in. Check for `/usr/bin/swayidle` and `/usr/bin/wlopm`. If either is missing, install the packages on the Pi with `sudo apt install swayidle wlopm`.

**From Windows** — Keep [reTerminal-Display.cmd](reTerminal-Display.cmd) and [timer.py](timer.py) in the same folder. Run the CMD file, enter the desktop user's SSH destination in the form `user@hostname` or `user@IPv4` and select **I** to install or **U** to undo. This requires Windows OpenSSH and SSH access to the reTerminal.

**On the reTerminal** — Run the following from the repository root as the desktop user without sudo.

```sh
python3 display/timer.py install
```

To remove the timer, run `python3 display/timer.py undo`. The timer checks for a single DSI output and rejects conflicting output timers. It manages two files in the desktop account.

- `~/.local/bin/reterminal-30min`
- `~/.config/autostart/reterminal-30min.desktop`

Check the session log at `$XDG_RUNTIME_DIR/reterminal-30min.log`. Test with the printer idle. Wait 30 minutes, wake the panel and verify again after signing out and back in.
