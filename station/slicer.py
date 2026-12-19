#!/usr/bin/env python3
"""Manage the optional local PancakeSlicer service on an ARM64 reTerminal."""
import argparse
from ipaddress import ip_network
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote


SITE = "octoprint.local"
PAGE = "http://" + SITE + "/slicer/"
VERSION = "0.5.15"
CONTAINER = "pancakeslicer"
NET = "reterminal-pancake"
DATA = NET + "-data"
KEY = "local.reterminal.pancake"
LABEL = KEY + "=v1"
SUBNET, GATEWAY, APP = "172.29.186.0/29", "172.29.186.1", "172.29.186.2"
BASE = "http://" + GATEWAY + ":5000"
CONFIG = Path("/etc/caddy/Caddyfile")
BEGIN = "    # BEGIN reTerminal PancakeSlicer v1"
END = "    # END reTerminal PancakeSlicer v1"
ROUTE = f"""{BEGIN}
    redir /slicer /slicer/ 302
    route /slicer/* {{
        respond @octoCameraOffLan 403
        forward_auth 127.0.0.1:5000 {{
            uri /api/access/groups?
            header_up X-Scheme http
            header_up -If-None-Match
            header_up -If-Modified-Since
            header_up -Range
            header_up -Authorization
            header_up -X-Api-Key
        }}
        reverse_proxy {APP}:6868 {{
            header_up -Cookie
            header_up -Authorization
            header_up -X-Api-Key
            header_down -Set-Cookie
            flush_interval 20ms
        }}
    }}
{END}
"""

def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def run(*args, capture=False, **kw):
    result = sp.run(args, text=True, stdout=sp.PIPE if capture else None, check=True, **kw)
    return result.stdout.strip() if capture else None

def inspect(kind, name):
    r = sp.run(["docker", kind, "inspect", name], capture_output=True, text=True, timeout=20)
    if r.returncode:
        need("no such" in r.stderr.lower() or "not found" in r.stderr.lower(),
             "Docker cannot inspect " + name)
        return None
    obj = json.loads(r.stdout)[0]
    labels = (obj["Config"] if kind == "container" else obj).get("Labels") or {}
    need(labels.get(KEY) == "v1", "Unmanaged Docker object left alone: " + name)
    return obj

def container(install):
    existing = inspect("container", CONTAINER)
    if not existing:
        need(install, "Run install first.")
        need(shutil.disk_usage("/var/lib").free >= 3 * 1024**3, "Under 3 GiB free.")
        print("Pulling the official ARM64 image for PancakeSlicer " + VERSION)
        for repo in ["ghcr.io/zimengxiong/pancakeslicer", "docker.io/zimengxiong/pancakeslicer"]:
            image = repo + ":" + VERSION
            if sp.run(["docker", "pull", "-q", "--platform", "linux/arm64", image]).returncode == 0:
                break
        else:
            raise RuntimeError("Neither official registry supplied the pinned ARM64 image.")
        info = json.loads(run("docker", "image", "inspect", image, capture=True))[0]
        need(info["Architecture"] == "arm64" and info["Os"] == "linux" and
             info["Config"]["User"].split(":")[0] == "65532", "Unexpected image.")
        if not inspect("network", NET):
            run("docker", "network", "create", "--driver", "bridge", "--internal",
                "--subnet", SUBNET, "--gateway", GATEWAY, "--label", LABEL, NET)
        if not inspect("volume", DATA):
            run("docker", "volume", "create", "--label", LABEL, DATA)
    net = inspect("network", NET)
    need(net and net["Internal"] and net["Driver"] == "bridge" and
         any(i.get("Subnet") == SUBNET and i.get("Gateway") == GATEWAY
             for i in net["IPAM"]["Config"]), "Unexpected network configuration.")
    need(inspect("volume", DATA), "Persistent volume missing.")
    if not existing:
        flags = ["--memory=2g", "--cpus=2", "--cpu-shares=256"]
        support = json.loads(run("docker", "info", "--format", "{{json .}}", capture=True))
        if support.get("CpuCfsQuota") is False or support.get("CPUCfsQuota") is False:
            flags = ["--memory=2g", "--cpuset-cpus=2,3"]
        run("docker", "run", "-d", "--name", CONTAINER, "--label", LABEL,
            "--restart", "unless-stopped", "--network", NET, "--ip", APP,
            "--mount", "type=volume,source=" + DATA + ",target=/data",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--log-opt", "max-size=5m", "--log-opt", "max-file=2", *flags,
            "-e", "ORCA_WEB_MAX_JOBS=1", "-e", "ORCA_WEB_BASE_PATH=/slicer",
            "-e", "ORCA_WEB_ALLOWED_HOSTS=" + SITE,
            "-e", "ORCA_WEB_PRINTER_NETWORK=" + GATEWAY + "/32",
            "-e", "PANCAKE_STAGE_CACHE_MAX_MB=256", info["Id"])
    elif not existing["State"]["Running"] and install:
        run("docker", "start", CONTAINER)
    info = inspect("container", CONTAINER)
    need(info and info["State"]["Running"], "Container is stopped.")
    hc = info["HostConfig"]
    need(info["Config"]["User"].split(":")[0] == "65532" and
         "ALL" in (hc.get("CapDrop") or []) and not hc.get("Privileged") and
         "no-new-privileges:true" in (hc.get("SecurityOpt") or []) and
         not hc["PortBindings"] and hc["NetworkMode"] == NET and
         set(info["NetworkSettings"]["Networks"]) == {NET} and
         info["NetworkSettings"]["Networks"][NET]["IPAddress"] == APP and
         any(v.get("Name") == DATA and v["Destination"] == "/data" for v in info["Mounts"]),
         "Unexpected container configuration.")
    print("Container limits:", hc["Memory"] // 1048576, "MiB,",
          hc["NanoCpus"] / 1e9 or hc["CpusetCpus"], "CPUs. No published port.")

def request(ip, port, path, method="GET", data=None, headers=None, timeout=12, read=True):
    c = http.client.HTTPConnection(ip, port, timeout=timeout)
    hdr = dict(headers or {})
    payload = None
    if data is not None:
        payload = json.dumps(data).encode()
        hdr["Content-Type"] = "application/json"
    try:
        c.request(method, path, payload, hdr)
        with c.getresponse() as res:
            return res.status, res.read(16000000) if read else b""
    finally:
        c.close()

def app(path, data=None, method=None):
    code, raw = request(APP, 6868, "/slicer/api/" + path,
                        method or ("POST" if data is not None else "GET"), data,
                        {"Host": SITE}, timeout=50)
    if code not in (200, 201):
        raise RuntimeError(f"PancakeSlicer request returned HTTP {code}.")
    return json.loads(raw)

def web(path, method="GET"):
    return request("127.0.0.1", 80, path, method, headers={"Host": SITE}, read=False)[0]

def health():
    for i in range(60):
        try:
            h = app("healthz")
            if h.get("status") == "ok" and h.get("artifact_state") == "qualified":
                need(h["max_concurrency"] == 1, "Unexpected job limit.")
                break
        except (OSError, http.client.HTTPException, RuntimeError):
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Engine not ready. Inspect docker logs pancakeslicer --tail 20 on the Pi.")
    code, page = request(APP, 6868, "/slicer/", headers={"Host": SITE})
    need(code == 200 and b"<html" in page.lower(), "Web client not available.")
    need(request(GATEWAY, 5000, "/api/version", read=False)[0] in (401, 403),
         "The Docker gateway could not reach protected OctoPrint.")
    print("PASS   Native engine qualified, UI available, one concurrent slice.")

def new_id():
    return "profile:" + secrets.token_hex(12)

def printer(create):
    # Use the installed engine's own flattened catalog and starter process records.
    lib = app("library")
    doc = lib["document"]
    model = "Prusa MK3S"
    def match(p):
        return (not p.get("archived") and p["model"] == model and
                len(p["nozzles"]) == 1 and float(p["nozzles"][0]["diameter"]) == 0.4)
    hits = [p for p in doc["printers"] if match(p)]
    if not hits and create:
        need(not doc["printers"], "There are other profiles. Select the MK3S 0.4 in the UI first.")
        choices = app("catalog/printers")["printers"]
        m = next((p for p in choices if p["id"] == model), None)
        need(m, "MK3S profile missing in engine catalog.")
        variants = app("catalog/printers/" + quote(model))["variants"]
        options = [v for v in variants if float(v["nozzle"]) == 0.4 and v.get("default")]
        need(len(options) == 1 and options[0].get("extruders", 1) == 1, "Check MK3S nozzle variant.")
        if not doc.get("processes"):
            doc["processes"] = [x["record"] for x in app("print-catalog")]
        process = next((p["id"] for p in doc["processes"] if p["id"] == "profile:starter-everyday"), "")
        filament = ""
        if not doc["filaments"]:
            names = {p["id"] for p in app("catalog/filaments")["filaments"]}
            for name in ("Generic PLA", "Generic PLA @Prusa", "Prusament PLA"):
                if name in names:
                    filament = new_id()
                    doc["filaments"].append(dict(id=filament, revision=0, name=name.split(" @")[0], product=name))
                    print("Starter filament:", name)
                    break
        p = dict(id=new_id(), name=model, revision=0, vendor=m["vendor"], model=model,
                 nozzles=[dict(variant=options[0]["id"], diameter=0.4)],
                 swap="manual", slots=[dict(id="slot:"+secrets.token_hex(12), filament=filament)])
        if process:
            p["process"] = process
        doc["printers"].append(p)
        app("library", dict(operationId=secrets.token_hex(16), expectedRevision=doc["revision"], document=doc), "PUT")
        return printer(False)
    need(len(hits) == 1 and hits[0]["id"] not in (lib.get("problems") or {}),
         "Expected one valid MK3S printer with a single 0.4 mm nozzle.")
    print("PASS   Prusa MK3S, 0.4 mm nozzle, printer profile saved.")
    return hits[0]["id"]

def edited(config, remove=False):
    if BEGIN in config or END in config:
        need(config.count(BEGIN) == config.count(END) == 1, "Check the managed Caddy markers.")
        head, block = config.split(BEGIN)
        contents, tail = block.split(END + "\n")
        need(f"reverse_proxy {APP}:6868" in contents and "forward_auth " in contents,
             "Unrecognized slicer route. Left unchanged.")
        config = head + tail
    if remove:
        return config
    anchor = re.findall(r"(?m)^    @octoCameraOffLan not remote_ip ([^\n]+)$", config)
    need(len(anchor) == 1, "Install the managed camera route first.")
    allowed = anchor[0].split()
    need("127.0.0.1" in allowed and "::1" in allowed and
         config.count("# BEGIN reTerminal IMX477 v1") == 1 and
         config.count("# END reTerminal IMX477 v1") == 1 and
         "route /webcam/stream.mjpg {" in config, "Unknown webcam policy.")
    lans = [ip_network(x) for x in allowed if x not in ("127.0.0.1", "::1")]
    private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    need(len(lans) == 1 and lans[0].version == 4 and lans[0].prefixlen >= 16 and
         any(lans[0].subnet_of(ip_network(n)) for n in private) and
         not lans[0].overlaps(ip_network(SUBNET)),
         "Reinstall the camera route with a private LAN separate from the Docker subnet.")
    need(config.count("http://octoprint.local {") == 1 and
         "reverse_proxy 127.0.0.1:5000" in config and "/slicer" not in config and
         "@pancakeOutside" not in config, "Unknown Caddyfile or existing /slicer route.")
    marker = "http://octoprint.local {\n"
    need(config.count(marker) == 1, "Custom Caddyfile, left alone.")
    part = ROUTE.replace("    redir /slicer ", "    @pancakeOutside not remote_ip " + anchor[0] +
                         "\n    redir /slicer ").replace("@octoCameraOffLan", "@pancakeOutside")
    return config.replace(marker, marker + part)

def proxy_check():
    need(web("/slicer") == 302 and web("/slicer/") in (401, 403) and
         web("/slicer/api/healthz") in (401, 403), "Slicer access check failed.")
    need(web("/") in (200,301,302,303,307,308) and web("/webcam/stream.mjpg") in (401,403),
         "OctoPrint or camera access check failed.")
    print("PASS   Caddy route, OctoPrint and camera access checks. Anonymous requests denied.")

def replace(data, previous):
    meta = CONFIG.stat()
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as f:
        candidate = Path(f.name)
        f.write(data)
    try:
        os.chown(candidate, meta.st_uid, meta.st_gid)
        candidate.chmod(stat.S_IMODE(meta.st_mode))
        r = sp.run(["caddy","validate","--config",str(candidate),"--adapter","caddyfile"],
                   cwd=CONFIG.parent, capture_output=True, text=True, timeout=25)
        need(r.returncode == 0, "Caddy validation failed. Review custom directives on the Pi.")
        need(CONFIG.read_bytes() == previous, "Caddyfile changed during validation.")
        os.replace(candidate, CONFIG)
    finally:
        candidate.unlink(missing_ok=True)

def proxy(remove=False):
    old = CONFIG.read_bytes()
    new = edited(old.decode(), remove).encode()
    if old == new:
        if not remove:
            proxy_check()
        return
    dest = CONFIG.parent / ("Caddyfile.before-slicer-" + time.strftime("%Y%m%d-%H%M%S"))
    with dest.open("xb") as f:
        f.write(old)
    print("Backup", dest)
    replace(new, old)
    try:
        run("systemctl","reload","caddy", timeout=25)
        if not remove:
            proxy_check()
    except BaseException:
        print("Restoring previous proxy settings.")
        replace(old, new)
        run("systemctl", "reload", "caddy", timeout=25)
        raise

def ask_key(user):
    need(user, "Use --user with your OctoPrint login to request a key.")
    print("\nApprove 'PancakeSlicer' in your signed-in OctoPrint tab.")
    print("No password or API key needs to be copied. Waiting for OctoPrint...")
    path = "/plugin/appkeys/request"
    code, raw = request("127.0.0.1", 5000, path, "POST", {"app":"PancakeSlicer","user":user})
    need(code == 201, f"OctoPrint app key request returned HTTP {code}.")
    path += "/" + quote(json.loads(raw)["app_token"], safe="")
    for _ in range(240):
        time.sleep(1.25)
        code, raw = request("127.0.0.1", 5000, path)
        if code == 200:
            return json.loads(raw)["api_key"]
        need(code == 202, "Access declined or request expired. Use pair to retry.")
    raise RuntimeError("No decision. Use pair to retry.")

def connect(pid, action, user):
    def saved():
        entries = app("printer-connections")["connections"]
        return next((p for p in entries if p.get("printer") == pid), None)
    prev = saved()
    need(not prev or (prev["kind"] == "octoprint" and prev["url"] == BASE),
         "Different printer connection exists. Left unchanged.")
    body = dict(printer=pid, kind="octoprint", name="Prusa MK3S", url=BASE, web_ui="http://octoprint.local/")
    if not prev or not prev.get("has_secret") or action == "pair":
        need(action != "check", "Pairing is still needed.")
        body["key"] = ask_key(user)
        code, raw = request("127.0.0.1", 5000, "/api/currentuser",
                            headers={"X-Api-Key": body["key"]})
        need(code == 200, "Unable to verify OctoPrint permissions.")
        perms = set(json.loads(raw).get("permissions", []))
        need("ADMIN" in perms or {"FILES_UPLOAD","FILES_SELECT","PRINT","STATUS"} <= perms,
             "OctoPrint needs file upload, select, status and print permissions.")
        try:
            app("printer-connections/" + quote(pid, safe=""), body, "PUT")
        finally:
            del body["key"]
    prev = saved()
    need(prev and prev.get("has_secret") and prev["url"] == BASE, "Printer connection not saved.")
    result = app("printer-connections/test", body)
    need(result.get("ok") or result.get("stage") == "ok",
         "OctoPrint connection test failed at " + str(result.get("stage","unknown")) + ".")
    print("PASS   PancakeSlicer verified the saved OctoPrint connection.")
    print("Open", PAGE, "while signed in to OctoPrint. No print started.")

def pi(action, user):
    need(os.geteuid() == 0 and socket.gethostname().lower() == "octoprint" and
         platform.machine() == "aarch64", "Run on the octoprint reTerminal with sudo.")
    os.umask(0o077)
    need(CONFIG.is_file() and not CONFIG.is_symlink() and CONFIG.stat().st_uid == 0, "Check Caddyfile ownership.")
    if action == "disable":
        c = inspect("container", CONTAINER)
        proxy(remove=True)
        if c and c["State"]["Running"]:
            run("docker", "stop", CONTAINER)
        print("Stopped. Data retained. Revoke PancakeSlicer in OctoPrint if retiring it.")
        return
    for service in ("docker", "caddy", "octoprint"):
        run("systemctl", "is-active", "--quiet", service)
    edited(CONFIG.read_text())
    need(web("/api/access/groups") in (401, 403), "Anonymous settings access must be denied.")
    container(action == "install")
    health()
    if action == "install":
        proxy()
    else:
        proxy_check()
    pid = printer(action == "install")
    connect(pid, action, user)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", "pair", "disable"))
    parser.add_argument("--user", help="OctoPrint login for pairing. Never pass a password or key.")
    args = parser.parse_args()
    if args.action in ("install", "pair") and not args.user:
        parser.error("specify --user with the OctoPrint account that will approve the request")
    try:
        pi(args.action, args.user)
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("Stopped. " + str(exc))
