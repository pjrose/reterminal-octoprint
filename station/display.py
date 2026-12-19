#!/usr/bin/env python3
"""Read-only kiosk load and rendering diagnostics for the desktop user."""
import os
from pathlib import Path
import re
import subprocess
import time


def output(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace",
                              timeout=4).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def arguments(raw):
    # Some builds rewrite argv into a single space-separated process title.
    args = raw.rstrip("\0").split("\0")
    if len(args) == 1 and " --" in args[0]:
        return args[0].split()
    return args


def role(args, name=""):
    if not args:
        return ""
    binary = Path(args[0]).name
    if binary in ("labwc", "wayfire", "Xorg", "sway", "weston"):
        return binary
    if any(a.endswith("/layer1-imx477.py") for a in args):
        return "Camera"
    if not any(x in name.lower() or x in binary.lower()
               for x in ("chromium", "chrome", "firefox", "epiphany", "cog", "webkit")):
        return ""
    if "crashpad" in binary:
        return ""
    if any(x in name.lower() or x in binary.lower() for x in ("firefox", "epiphany", "cog", "webkit")):
        return "other-browser"
    default = "browser" if "--kiosk" in args or any(
        a.startswith("--user-data-dir=") for a in args) else "chromium (unclassified)"
    kind = next((a[7:] for a in args if a.startswith("--type=")), default)
    return kind if kind in ("browser", "renderer", "gpu-process", "chromium (unclassified)") else ""


def snapshot(details=False):
    result = {}
    for path in Path("/proc").glob("[0-9]*"):
        try:
            # Sandboxed Chromium processes can have a root-owned /proc directory.
            status = read(path / "status")
            match = re.search(r"^Uid:\s+([0-9]+)", status, re.MULTILINE)
            own = bool(match and int(match[1]) == os.getuid())
            args = arguments(read(path / "cmdline"))
            kind = role(args, read(path / "comm"))
            if not kind:
                continue
            if not own and kind != "browser":
                continue
            fields = read(path / "stat").rsplit(")", 1)[-1].split()
            if len(fields) < 20:
                continue
            result[(kind, path.name, fields[19])] = int(fields[11]) + int(fields[12])
            if details and kind in ("browser", "other-browser", "gpu-process", "labwc", "wayfire"):
                if kind in ("browser", "other-browser"):
                    profile = "--user-data-dir=" + str(Path.home() / ".config/octoprint-kiosk")
                    print("Desktop owner:", own, "paired profile:", profile in args,
                          "kiosk:", "--kiosk" in args,
                          "Layer1 on port 5000:", any(a.startswith(
                              "http://127.0.0.1:5000/plugin/layer1/") for a in args))
                flags = [a for a in args if re.fullmatch(
                    r"--(?:(?:use-gl|use-angle|ozone-platform|force-device-scale-factor)=[\w.-]+|"
                    r"(?:enable|disable)-(?:gpu|gpu-compositing|gpu-rasterization|software-rasterizer))", a)]
                try:
                    nodes = sorted({Path(target).name for f in (path / "fd").iterdir()
                                    if (target := os.readlink(f)).startswith("/dev/dri/")})
                    device = ",".join(nodes) or "none"
                except OSError:
                    device = "unknown"
                print(kind, "DRM:", device, *flags)
        except (OSError, ValueError, RuntimeError):
            continue
    return result


def camera_bytes():
    sockets = output("ss", "-ntHi", "state", "established", "sport", "=", ":8080")
    return [int(n) for n in re.findall(r"bytes_acked:(\d+)", sockets)]


def local_streams():
    # The browser owns the client socket. Caddy runs under a different account.
    sockets = output("ss", "-ntHp", "state", "established", "dport", "=", ":8080")
    count = sum(1 for s in sockets.splitlines() if "pid=" in s)
    closed = output("ss", "-ntH", "state", "time-wait",
                    "( sport = :8080 or dport = :8080 )")
    print("Desktop camera sockets:", count, "recently closed:", len(closed.splitlines()))


def main():
    print(output("chromium", "--version")[:100])
    print("Launcher:", (Path.home() / ".local/bin/reterminal-kiosk.py").is_file(),
          "profile lock:", (Path.home() / ".config/octoprint-kiosk/SingletonLock").is_symlink())
    print("GPU devices:", [f.name for f in Path("/dev/dri").glob("render*")
                          if os.access(f, os.R_OK | os.W_OK)])
    print("Drivers:", [m for m in ("v3d", "vc4") if Path("/sys/module", m).exists()])
    for dev in Path("/sys/class/drm").glob("card*-DSI-*"):
        print(dev.name, read(dev / "enabled"), read(dev / "modes").splitlines()[:1])
    for sock in Path("/run/user", str(os.getuid())).glob("wayland-*"):
        if sock.is_socket():
            os.environ.update(XDG_RUNTIME_DIR=str(sock.parent), WAYLAND_DISPLAY=sock.name)
            for line in output("wlopm").splitlines():
                if line.startswith("DSI-"):
                    print("Panel:", line)
            for line in output("wlr-randr").splitlines():
                if "current" in line or "Scale:" in line or "Transform:" in line:
                    print(line.strip())
            break
    print(output("vcgencmd", "measure_temp"), output("vcgencmd", "get_throttled"))
    print("Measuring 6 seconds with the Home camera visible...")
    start = snapshot(True)
    local_streams()
    before = camera_bytes()
    t = time.monotonic()
    time.sleep(6)
    end = snapshot()
    after = camera_bytes()
    local_streams()
    dt = time.monotonic() - t
    for kind in sorted({k[0] for k in end}):
        rates = [round((ticks - start[key]) * 100 / os.sysconf("SC_CLK_TCK") / dt)
                 for key, ticks in end.items() if key[0] == kind and key in start]
        print(kind, "% of one CPU:", sorted(rates, reverse=True)[:4])
    print("Camera clients (including proxy):", len(after))
    if len(before) == len(after) and after:
        print("Combined camera Mb/s:", round((sum(after)-sum(before))*8/dt/1e6, 2))
    freq = read(Path("/sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq"))
    print("CPU kHz:", freq, output("vcgencmd", "get_throttled"))


if __name__ == "__main__":
    main()
