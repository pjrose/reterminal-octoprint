"""Restore the paired reTerminal kiosk as the logged-in desktop user."""
import argparse
import http.client
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess as sp
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

HOME = Path.home()
CONFIG = HOME / ".config"
PROFILE = CONFIG / "octoprint-kiosk"
ENTRY = CONFIG / "autostart/reterminal-octo.desktop"
SCRIPT = HOME / ".local/bin/reterminal-kiosk.py"
MARK = "# reTerminal Layer1 launcher v1"
URL = "http://127.0.0.1:5000/plugin/layer1/static/index.html"


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def running():
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            args = (proc / "cmdline").read_bytes().split(b"\0")
            if (args and "chrom" in Path(os.fsdecode(args[0])).name.lower()
                    and os.fsencode("--user-data-dir=" + str(PROFILE)) in args
                    and not any(arg.startswith(b"--type=") for arg in args)):
                return True
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    return False


def recover(old_host):
    lock = PROFILE / "SingletonLock"
    if not lock.is_symlink():
        return
    previous, _, pid = os.readlink(lock).rpartition("-")
    if previous == socket.gethostname():
        return  # Chromium handles local stale PIDs itself.
    require(old_host and previous.lower() == old_host.lower() and pid.isdecimal(),
            "Different host owns this profile. Verify the old hostname before recovery.")
    fs = sp.check_output(["findmnt", "-n", "-o", "FSTYPE", "-T", str(PROFILE)],
                         text=True).strip()
    require(fs in {"ext4", "ext3", "btrfs", "xfs", "f2fs"},
            "Cannot verify the profile is on a local filesystem.")
    require(PROFILE.resolve() == PROFILE and PROFILE.stat().st_uid == os.getuid(),
            "Unexpected profile path or owner.")
    links = [PROFILE / ("Singleton" + suffix) for suffix in ("Socket", "Cookie", "Lock")]
    for item in links:
        require(not os.path.lexists(item) or
                (item.is_symlink() and item.lstat().st_uid == os.getuid()),
                "Unexpected Chromium lock file. Left it in place.")
    require(not running(), "Chromium is using this profile.")
    backup = Path(tempfile.mkdtemp(prefix="old-host-", dir=PROFILE))
    for item in links:
        if item.is_symlink():
            item.rename(backup / item.name)
    print("Moved old hostname links into", backup.name, flush=True)


def ready(env):
    runtime = Path(env["XDG_RUNTIME_DIR"])
    for sock in sorted(runtime.glob("wayland-*")):
        try:
            if not stat.S_ISSOCK(sock.stat().st_mode) or sock.stat().st_uid != os.getuid():
                continue
            env["WAYLAND_DISPLAY"] = sock.name
            with socket.socket(socket.AF_UNIX) as test:
                test.settimeout(1)
                test.connect(str(sock))
            with build_opener(ProxyHandler({})).open(URL, timeout=4) as response:
                return response.status == 200 and response.geturl() == URL
        except (OSError, http.client.HTTPException):
            continue
    return False


def launch(basic=False):
    if (CONFIG / "disable-octo-kiosk").exists() or running():
        return
    env = os.environ.copy()
    runtime = "/run/user/" + str(os.getuid())
    env.update(XDG_RUNTIME_DIR=runtime, DBUS_SESSION_BUS_ADDRESS="unix:path=" + runtime + "/bus")
    deadline = time.monotonic() + 300
    while not ready(env):
        require(time.monotonic() < deadline, "Wayland or the Layer1 page did not become ready.")
        time.sleep(3)
    if running() or (CONFIG / "disable-octo-kiosk").exists():
        return
    chromium = shutil.which("chromium")
    require(chromium, "Missing Chromium.")
    extra = ["--password-store=basic"] if basic else []
    os.execve(chromium, [chromium, "--ozone-platform=wayland", *extra, "--kiosk",
              "--noerrdialogs", "--no-first-run", "--no-default-browser-check",
              "--disable-session-crashed-bubble", "--user-data-dir=" + str(PROFILE),
              "--force-device-scale-factor=1.75", URL], env)


def managed(path):
    if os.path.lexists(path):
        require(not path.is_symlink() and path.is_file() and
                MARK in path.read_text().splitlines(), "Custom file left alone: " + str(path))


def put(path, data, mode):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(data)
    os.chmod(f.name, mode)
    os.replace(f.name, path)


def wait_for_browser():
    # The launcher can spend up to five minutes waiting for the desktop/server.
    # A first launch on eMMC can also take longer than 30 seconds.
    for second in range(330):
        time.sleep(1)
        if running():
            time.sleep(3)
            if running():
                return
        if second % 5 == 4:
            status = sp.run(["systemctl", "--user", "is-active", "--quiet",
                             "reterminal-kiosk.service"])
            if status.returncode and not running():
                raise RuntimeError("Launcher exited. Check journalctl --user -u reterminal-kiosk -b")
        if second % 30 == 29:
            print("Waiting for Wayland, Layer1 and Chromium...", flush=True)
    raise RuntimeError("Timed out waiting for Chromium. Run check.py for the latest state.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "start", "undo", "run"))
    parser.add_argument("--previous-host")
    parser.add_argument("--basic-store", action="store_true",
                        help="Only for a dedicated kiosk with no saved passwords")
    args = parser.parse_args()
    options = ["--basic-store"] if args.basic_store else []
    extra = " --basic-store" if args.basic_store else ""
    require(os.getuid() >= 1000, "Run as the desktop user without sudo.")
    if args.action == "run":
        launch(args.basic_store)
        return
    if args.action in ("install", "undo"):
        managed(ENTRY)
        managed(SCRIPT)
        if args.action == "undo":
            ENTRY.unlink(missing_ok=True)
            SCRIPT.unlink(missing_ok=True)
            print("Original system autostart restored for the next login.")
            return
    require(Path("/var/lib/reterminal-octo-installed").is_file() and PROFILE.is_dir(),
            "Existing paired installation required.")
    require(not (CONFIG / "disable-octo-kiosk").exists(), "Kiosk disabled by desktop user.")
    if not running():
        recover(args.previous_host)
    if args.action == "install":
        require(all(ch.isalnum() or ch in "/._-" for ch in str(SCRIPT)), "Unsupported home path.")
        data = Path(__file__).read_text()
        put(SCRIPT, data if data.startswith(MARK) else MARK + "\n" + data, 0o700)
        put(ENTRY, f"[Desktop Entry]\n{MARK}\nType=Application\nName=Layer1 kiosk\n"
            f"Exec=/usr/bin/python3 -I {SCRIPT} run{extra}\n", 0o600)
        print("User autostart installed. Original system entry retained.", flush=True)
    if not running():
        require(SCRIPT.is_file(), "Run install first.")
        sp.run(["systemd-run", "--user", "--collect", "--unit=reterminal-kiosk",
                "/usr/bin/python3", "-I", str(SCRIPT), "run", *options], check=True)
        wait_for_browser()
    print("Chromium active with existing profile. Verify the Layer1 screen.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, sp.CalledProcessError) as exc:
        sys.exit(str(exc))
