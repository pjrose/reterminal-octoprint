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
SNAPSHOT = "/webcam/snapshot.jpg"
MODULE = "/plugin/layer1/static/js/util.js"
CONFIG = Path("/etc/caddy/Caddyfile")
START = "    # BEGIN reTerminal IMX477 v1"
END = "    # END reTerminal IMX477 v1"
LAYER_START = "    # BEGIN reTerminal Layer1 LAN v1"
LAYER_END = "    # END reTerminal Layer1 LAN v1"
SHORTCUT = """    @rtLayerEntry path /layer1 /layer1/
    rewrite @rtLayerEntry /plugin/layer1/
"""

# Only Caddy clients load this module. Port 5000 keeps the upstream Layer1
# files and local camera URLs, even without a network connection or login cookie.
LAN_MODULE = """export * from './util.js?rt_original=1';
import { deepMerge as merge } from './util.js?rt_original=1';
export function deepMerge(base, overrides) {
  const config = merge(base, overrides);
  const cam = config?.webcam;
  if (cam?.snapshot === 'http://127.0.0.1:8080/snapshot.jpg') cam.snapshot = '/webcam/snapshot.jpg';
  if (cam?.stream === 'http://127.0.0.1:8080/stream.mjpg') cam.stream = '/webcam/stream.mjpg';
  return config;
}"""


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
    require(LAYER_START not in config and LAYER_END not in config,
            "Run webcam undo-layer1 before changing the underlying webcam route.")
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


def layer1_config(config, remove=False):
    """Add a snapshot with the stream's existing LAN and session restrictions."""
    require(config.count(START) == config.count(END) == 1,
            "Expected the managed IMX477 stream. No changes made.")
    before, rest = config.split(START)
    stream, after = rest.split(END + "\n", 1)
    require(before.count("http://octoprint.local {") == 1 and
            stream.count("@octoCameraOffLan not remote_ip ") == 1 and
            "@octoCameraBadMethod not method GET" in stream and
            "route " + STREAM + " {" in stream and "forward_auth 127.0.0.1:5000 {" in stream,
            "Unrecognized stream policy. No changes made.")
    headers = "".join(line + "\n" for line in stream.splitlines()
                      if re.match(r"^ +header_up (X-(Forwarded-|Scheme|Script-Name)|Host )", line, re.I)
                      and "127.0.0.1:8080" not in line)
    block = f"""{LAYER_START}
    route {SNAPSHOT} {{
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
        rewrite * /snapshot.jpg?
        reverse_proxy 127.0.0.1:8080 {{
            header_up Host 127.0.0.1:8080
            header_up -Cookie
            header_up -Authorization
            header_up -X-Api-Key
            header_down -Set-Cookie
        }}
    }}
    @rtLayerUtil {{
        path {MODULE}
        not query rt_original=1
    }}
    route @rtLayerUtil {{
        header Content-Type text/javascript
        header Cache-Control no-store
        respond `{LAN_MODULE}` 200
    }}
{LAYER_END}
"""
    if LAYER_START in config or LAYER_END in config:
        require(config.count(LAYER_START) == config.count(LAYER_END) == 1 and after.startswith(block),
                "Layer1 LAN block was modified. Left unchanged.")
        after = after[len(block):]
    require(all(item not in before + stream + after for item in (SNAPSHOT, MODULE, "@rtLayerUtil")),
            "Existing Layer1 or snapshot override. Left unchanged.")
    return before + START + stream + END + "\n" + ("" if remove else block) + after


def shortcut_config(config, remove=False):
    # Layer1 redirects from its own entry point to static/index.html. Let it do
    # that so relative assets and ../config resolve under the plugin's path.
    marker = "http://octoprint.local {\n"
    require(config.count(marker) == 1 and "reverse_proxy 127.0.0.1:5000" in config,
            "Expected the OctoPrint proxy on octoprint.local.")
    head, body = config.split(marker)
    if SHORTCUT in body:
        require(SHORTCUT in body.split("\n}", 1)[0], "Unexpected Layer1 shortcut location.")
        body = body.replace(SHORTCUT, "", 1)
    require("@rtLayerEntry" not in body and not re.search(r"(?m)(?:^|\s)/layer1(?:/|\s|\*|$)", body),
            "Existing custom /layer1 route. Left unchanged.")
    return head + marker + ("" if remove else SHORTCUT) + body


def check_shortcut():
    canonical = status("/plugin/layer1/")
    require(canonical in (200, 301, 302, 303, 307, 308, 401, 403) and
            all(status(p) == canonical for p in ("/layer1", "/layer1/")) and
            status("/plugin/layer1/static/index.html") == 200,
            "Layer1 shortcut check failed.")
    print("PASS   Both /layer1 and /layer1/ reach the Layer1 entry point.")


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


def module_source(path):
    client = HTTPConnection("127.0.0.1", 80, timeout=6)
    try:
        client.request("GET", path, headers={"Host": HOST})
        with client.getresponse() as res:
            require(res.status == 200 and "javascript" in res.getheader("Content-Type", ""),
                    "Layer1 JavaScript unavailable.")
            return res.read(500000).decode()
    finally:
        client.close()


def check_layer1(active):
    original = module_source(MODULE + "?rt_original=1")
    require("export function deepMerge(" in original and
            "deepMerge(defaults," in module_source("/plugin/layer1/static/js/app.js"),
            "Unexpected Layer1 version. Check the upstream settings loader.")
    require(module_source(MODULE).strip() == (LAN_MODULE if active else original).strip(),
            "Unexpected Layer1 module served by Caddy.")
    if active:
        require(status(SNAPSHOT, "HEAD") == 405 and
                all(status(p) in (401, 403) for p in (SNAPSHOT, SNAPSHOT + "?_=1")),
                "Snapshot access check failed.")
        print("PASS   Layer1 uses relative URLs on the LAN. Anonymous snapshots denied.")


def verify_config(config):
    verify()
    if LAYER_START.encode() in config:
        check_layer1(True)
    if SHORTCUT.encode() in config:
        check_shortcut()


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
    original = CONFIG.read_bytes()
    undo = action in ("undo", "undo-layer1", "undo-shortcut")
    shortcut = action in ("shortcut", "undo-shortcut")
    if not undo and not shortcut:
        camera_check()
        require(status("/api/version") in (401, 403),
                "OctoPrint did not deny anonymous status access. Caddyfile left alone.")
        if action == "check":
            return verify_config(original)
    layer = action in ("layer1", "undo-layer1")
    if shortcut:
        new = shortcut_config(original.decode(), remove=undo).encode()
    elif layer:
        new = layer1_config(original.decode(), remove=action == "undo-layer1").encode()
        if not undo and original != new:
            verify()
            check_layer1(False)
    else:
        allowed = "" if undo else networks(json.loads(sp.check_output(["ip", "-j", "addr", "show"])), lan)
        new = edited(original.decode(), allowed, undo).encode()
    if original == new:
        print("No Caddyfile changes needed.")
        if shortcut:
            return None if undo else check_shortcut()
        return None if undo else verify_config(new)
    prefix = "Caddyfile.before-shortcut-" if shortcut else "Caddyfile.before-camera-"
    dest = CONFIG.parent / (prefix + time.strftime("%Y%m%d-%H%M%S"))
    os.umask(0o077)
    with dest.open("xb") as file:
        file.write(original)
    print("Backup", dest)
    replace(new, original)
    try:
        run("systemctl", "reload", "caddy", timeout=25)
        if shortcut and not undo:
            check_shortcut()
        elif not undo:
            verify_config(new)
    except BaseException:
        print("Restoring the original Caddyfile.")
        replace(original, new)
        run("systemctl", "reload", "caddy", timeout=25)
        raise
    if shortcut:
        print("Layer1 shortcut removed." if undo else "Open http://octoprint.local/layer1")
    elif layer:
        print("Reload http://octoprint.local/plugin/layer1/ in your signed-in OctoPrint browser.")
    else:
        print("Camera route removed." if undo else "Ready to test at http://octoprint.local/#control")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", "undo", "layer1", "undo-layer1",
                                           "shortcut", "undo-shortcut"))
    parser.add_argument("--lan", help="Connected private IPv4 subnet in CIDR notation, required for install")
    try:
        args = parser.parse_args()
        on_pi(args.action, args.lan)
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("Stopped. " + str(exc))
