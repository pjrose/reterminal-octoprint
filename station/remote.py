#!/usr/bin/env python3
"""Run one station helper over OpenSSH from Windows, Linux or macOS."""
import argparse
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = {
    "kiosk": HERE.parent / "maintenance/kiosk.py",
    "camera": HERE / "camera.py",
    "home": HERE / "home.py",
    "display": HERE / "display.py",
    "webcam": HERE / "webcam.py",
    "slicer": HERE / "slicer.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Desktop user@host with a verified SSH host key")
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z_][a-z0-9_.-]*@[A-Za-z0-9][A-Za-z0-9.-]*", args.target):
        parser.error("Use user@hostname or user@IPv4")
    if not args.arguments:
        parser.error("Provide an action, or --help after the helper name")
    if any(any(ord(c) < 32 for c in arg) for arg in args.arguments):
        parser.error("Invalid argument")
    ssh = ["ssh", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8",
           "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6"]
    if args.tool == "display":
        if args.arguments != ["check"]:
            parser.error("Use display check")
        return subprocess.run([*ssh, "-T", args.target, "/usr/bin/python3 -I -u -"],
                              input=TOOLS["display"].read_bytes()).returncode
    name = ".rt-helper-" + secrets.token_hex(12) + ".py"
    # Use an exclusive private upload. Kiosk install must be able to read its own source.
    live = args.tool == "camera" and args.arguments == ["live"]
    payload = TOOLS[args.tool].read_bytes()
    upload = f"umask 077; set -C; cat > {name}"
    files = name
    if live:
        # Split the two scripts on the Pi in one SSH upload.
        files += f" {name}.home"
        upload = f"umask 077; set -C; head -c {len(payload)} > {name} && cat > {name}.home"
        payload += TOOLS["home"].read_bytes()
    subprocess.run([*ssh, "-T", args.target, upload], input=payload, check=True)
    python = ["/usr/bin/python3", "-I", "-u"]
    run = [*python, name, *(["repair"] if live else args.arguments)]
    if args.tool in {"slicer", "webcam"}:
        run.insert(0, "sudo")
    command = f"trap 'rm -f -- {files}' EXIT; "
    if args.tool != "home":
        command += shlex.join(run)
    if live or args.tool == "home":
        # Open the private upload as the login user, run it as the plugin owner.
        if live:
            command += " && "
        home = ["sudo", "-u", "rt-octoprint", *python, "-", *(["install"] if live else args.arguments)]
        command += shlex.join(home) + " < " + (name + ".home" if live else name)
    return subprocess.run([*ssh, "-t", args.target, command]).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit("SSH transfer failed. " + str(exc))
