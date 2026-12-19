"""Read-only reTerminal checks. Run as the desktop user, locally or over SSH."""
import http.client
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import urllib.request


def output(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=8,
                              errors="replace").stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def page(path):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:5000" + path, timeout=5) as r:
            return r.status if r.geturl().endswith(path) else "redirect"
    except (OSError, http.client.HTTPException) as exc:
        return getattr(exc, "code", "unavailable")


def profile_lock(path):
    if not path.is_symlink():
        return "none"
    host, _, pid = os.readlink(path).rpartition("-")
    if host != socket.gethostname():
        return "different-hostname"
    if not pid.isdecimal() or not (Path("/proc") / pid).exists():
        return "stale"
    return "process-present"


def desktop():
    home = Path.home()
    cfg = home / ".config"
    run = Path("/run/user") / str(os.getuid())
    profile = cfg / "octoprint-kiosk"
    commands = output("ps", "-u", str(os.getuid()), "-o", "args=").splitlines()
    processes = [line for line in commands if "chromium" in line and
                 "--user-data-dir=" + str(profile) in line and "--type=" not in line]
    print("Kiosk running:", bool(processes), "profile:", profile.is_dir(),
          "lock:", profile_lock(profile / "SingletonLock"))
    wayland = any(stat.S_ISSOCK(p.stat().st_mode) for p in run.glob("wayland-*")
                  if p.exists())
    print("Wayland:", wayland, "Chromium:", bool(shutil.which("chromium")),
          "disabled:", (cfg / "disable-octo-kiosk").exists())
    entry = "autostart/reterminal-octo.desktop"
    print("Startup system/user:", (Path("/etc/xdg") / entry).is_file(),
          (cfg / entry).is_file(), "installer ready:",
          Path("/var/lib/reterminal-octo-installed").is_file())
    log = output("journalctl", "--user", "-b", "-n", "1800", "--no-pager",
                 "-o", "cat").lower()
    markers = ("singleton", "profile appears", "another computer", "no display",
               "failed to connect to wayland", "reterminal-octo", "octoprint-kiosk")
    print("Session log matches:", ", ".join(m for m in markers if m in log) or "none")


def main():
    print(output("systemctl", "show", "octoprint.service", "-p", "ActiveState",
                 "-p", "User", "-p", "NoNewPrivileges") or "Service status unavailable")
    print("OctoPrint:", page("/"), "Layer1:", page("/plugin/layer1/static/index.html"))
    print("Polkit:", output("systemctl", "is-active", "polkit") or "unknown",
          "busctl:", bool(shutil.which("busctl")))
    desktop()


if __name__ == "__main__":
    main()
