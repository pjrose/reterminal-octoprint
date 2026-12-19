#!/usr/bin/env python3
"""Configure the authenticated Caddy stream for a local IMX477."""
import argparse
from http.client import HTTPConnection
from ipaddress import ip_interface, ip_network
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess as sp
import sys
import tempfile
import time

HOST = "octoprint.local"
STREAM = "/webcam/stream.mjpg"
CONFIG = Path("/etc/caddy/Caddyfile")
START = "    # BEGIN reTerminal IMX477 v1"
END = "    # END reTerminal IMX477 v1"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def run(*args, **kwargs):
    return sp.run(args, check=True, **kwargs)


def networks(devices, requested):
    require(requested, "Specify the LAN subnet with --lan. Check ip -br addr.")
    net = ip_network(requested, strict=True)
    private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    require(net.version == 4 and net.prefixlen >= 16 and
            any(net.subnet_of(ip_network(s)) for s in private),
            "Use a private IPv4 LAN subnet of /16 or narrower.")
    for dev in devices:
        if "UP" not in dev.get("flags", []) or dev.get("ifname", "").startswith(("br-", "docker", "veth")):
            continue
        for a in dev.get("addr_info", []):
            if a.get("family") == "inet" and a.get("scope") == "global":
                if ip_interface(f"{a['local']}/{a['prefixlen']}").network == net:
                    return f"127.0.0.1 ::1 {net}"
    raise RuntimeError("Subnet does not match an active interface on this station.")


def edited(config, allowed, undo=False):
    # Refuse to replace an unfamiliar or conflicting site. Preserve the printer proxy.
    require("# BEGIN reTerminal PancakeSlicer" not in config,
            "Disable the slicer route first so its LAN policy cannot go stale.")
    if START in config or END in config:
        require(config.count(START) == config.count(END) == 1, "Check the camera markers.")
        before, rest = config.split(START)
        block, after = rest.split(END + "\n")
        require("route " + STREAM in block and "forward_auth 127.0.0.1:5000" in block,
                "The managed camera block was edited.")
        config = before + after
    if undo:
        return config
    site = list(re.finditer(r"(?m)^[ \t]*http://octoprint\.local[ \t]*\{[ \t]*\n", config))
    require(len(site) == 1, "Expected one http://octoprint.local site in Caddyfile.")
    pos = site[0].end()
    body = config[pos:].split("\n}", 1)[0]
    proxy = re.search(r"(?m)^\s*reverse_proxy\s+127\.0\.0\.1:5000[ \t]*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", body)
    require(proxy and "/webcam" not in body and "octoCamera" not in body,
            "Existing webcam route or unexpected OctoPrint proxy. Left unchanged.")
    # Match the same forwarding headers as the existing UI for session cookie scope.
    headers = "".join("            " + line.strip() + "\n" for line in proxy[1].splitlines()
                      if re.match(r"^\s*header_up\s+(X-(?:Forwarded-(?:Host|Proto|Port|For)|Scheme|Script-Name)|Host)\s+", line, re.I))
    part = f"""{START}
    @octoCameraOffLan not remote_ip {allowed}
    @octoCameraBadMethod not method GET
    route {STREAM} {{
        respond @octoCameraOffLan 403
        respond @octoCameraBadMethod 405
        forward_auth 127.0.0.1:5000 {{
            uri /api/version?
            header_up -If-None-Match
            header_up -If-Modified-Since
            header_up -Range
            header_up -Authorization
            header_up -X-Api-Key
{headers}        }}
        rewrite * /stream.mjpg?
        reverse_proxy 127.0.0.1:8080 {{
            header_up Host 127.0.0.1:8080
            header_up -Cookie
            header_up -Authorization
            header_up -X-Api-Key
            header_down -Set-Cookie
            flush_interval 20ms
        }}
    }}
{END}
"""
    return config[:pos] + part + config[pos:]


def check_jpeg(data):
    require(len(data) > 128 and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"),
            "Invalid camera frame.")


def camera_check():
    for path in ("/snapshot.jpg", "/stream.mjpg"):
        client = HTTPConnection("127.0.0.1", 8080, timeout=6)
        try:
            client.request("GET", path)
            with client.getresponse() as res:
                require(res.status == 200, f"Camera {path} returned {res.status}.")
                kind = res.getheader("Content-Type", "")
                if path == "/snapshot.jpg":
                    require(kind.startswith("image/jpeg"), "Snapshot is not JPEG.")
                    check_jpeg(res.read(4000000))
                    continue
                require(kind.startswith("multipart/x-mixed-replace"), "Expected MJPEG.")
                for _ in range(2):
                    require(res.readline(128).strip() == b"--frame"
                            and res.readline(128).strip() == b"Content-Type: image/jpeg",
                            "Unexpected stream frame.")
                    size = int(res.readline(128).split(b":")[1])
                    require(128 < size < 4000000 and res.readline(4) == b"\r\n",
                            "Unexpected frame size.")
                    check_jpeg(res.read(size))
                    require(res.read(2) == b"\r\n", "Incomplete webcam frame.")
        finally:
            client.close()
    print("PASS   JPEG snapshot and two MJPEG frames from the IMX477")


def status(path, method="GET"):
    client = HTTPConnection("127.0.0.1", 80, timeout=6)
    try:
        client.request(method, path, headers={"Host": HOST})
        with client.getresponse() as res:
            return res.status
    finally:
        client.close()


def verify():
    require(status("/") in (200, 301, 302, 303, 307, 308), "OctoPrint homepage unavailable.")
    require(status(STREAM, "HEAD") == 405, "Caddy camera route is missing.")
    require(status(STREAM) in (401, 403), "Anonymous stream check failed.")
    print("PASS   Caddy route loaded, anonymous stream denied, OctoPrint responds")


def replace(data, previous):
    info = CONFIG.stat()
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as f:
        path = Path(f.name)
        f.write(data)
    try:
        os.chown(path, info.st_uid, info.st_gid)
        path.chmod(stat.S_IMODE(info.st_mode))
        run("caddy", "validate", "--config", str(path), "--adapter", "caddyfile",
            cwd=CONFIG.parent, timeout=20, capture_output=True)
        require(CONFIG.read_bytes() == previous, "Caddyfile changed during validation.")
        os.replace(path, CONFIG)
    finally:
        path.unlink(missing_ok=True)


def on_pi(action, lan=None):
    require(os.geteuid() == 0 and socket.gethostname().lower() == "octoprint",
            "Run with sudo on the octoprint Pi.")
    require(CONFIG.is_file() and not CONFIG.is_symlink() and CONFIG.stat().st_uid == 0,
            "Expected a root-owned regular Caddyfile.")
    run("systemctl", "is-active", "--quiet", "caddy")
    undo = action == "undo"
    if not undo:
        camera_check()
        require(status("/api/version") in (401, 403),
                "OctoPrint did not deny anonymous status access. Caddyfile left alone.")
        if action == "check":
            return verify()
    original = CONFIG.read_bytes()
    allowed = "" if undo else networks(json.loads(sp.check_output(["ip", "-j", "addr", "show"])), lan)
    new = edited(original.decode(), allowed, undo).encode()
    if original == new:
        print("No Caddyfile changes needed.")
        return None if undo else verify()
    dest = CONFIG.parent / ("Caddyfile.before-camera-" + time.strftime("%Y%m%d-%H%M%S"))
    os.umask(0o077)
    with dest.open("xb") as file:
        file.write(original)
    print("Backup", dest)
    replace(new, original)
    try:
        run("systemctl", "reload", "caddy", timeout=25)
        if not undo:
            verify()
    except BaseException:
        print("Restoring the original Caddyfile.")
        replace(original, new)
        run("systemctl", "reload", "caddy", timeout=25)
        raise
    print("Camera route removed." if undo else "Ready to test at http://octoprint.local/#control")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", "undo"))
    parser.add_argument("--lan", help="Connected private IPv4 subnet in CIDR notation, required for install")
    try:
        args = parser.parse_args()
        on_pi(args.action, args.lan)
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("Stopped. " + str(exc))
