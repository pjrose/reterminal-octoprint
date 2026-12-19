# Working on this reTerminal

This is the public rebuild kit for the original CM4 reTerminal and a Prusa
i3 MK3S+. Start with [station observations](station/README.md#what-has-been-verified)
and [recovery](recovery/README.md). The installer alone does not recreate the
paired station. Treat observations as dated evidence. Check the running host
before changing it.

- Keep raw images, OctoPrint ZIPs, slicer data, logs, private network details,
  keys, browser profiles and generated configuration outside this checkout.
  Review staged paths and content before publishing. Use the maintained
  helpers here instead of older standalone repair scripts.
- Check printer state before any restart. During a print, leave OctoPrint,
  serial, power and the OS alone. Camera diagnostics require no printer access.
- The desktop user owns the Wayland session, Chromium profile, display timer
  and camera. The system service runs as `rt-octoprint` under
  `/var/lib/reterminal-octo`. Preserve those separate identities.
- The kiosk opens Layer1 on loopback port 5000 and gets video from loopback
  port 8080. LAN viewers use Caddy and an OctoPrint session. Check each path
  independently. Keep authenticated access on both snapshot and stream.
- The Home live preview patches Layer1. Undo it before updating the plugin.
  After a change, **More → System → Reload Screen** fixed stutter on the
  physical screen in the December 2026 setup. Try that before re-pairing.
  Run `py station/remote.py user@octoprint.local display check` with Home
  visible for read-only diagnostics. See [camera recovery](station/README.md#keep-the-newest-frame-during-printing).
- Use [Rev E](stand/RevE/README.md) for current parts. The historical CAD
  variants and fit checks are intentional. Rebuild generated parts from their
  matching sources.

Run `python -m unittest discover -s tests -v` and `git diff --check`.
Linux CI also checks Caddy, symlink behavior and printable geometry. Report
hardware verification separately from automated tests.
