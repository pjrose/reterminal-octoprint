#!/usr/bin/env python3
"""Receive a private OctoPrint ZIP over verified SSH. No printer commands."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

REPO = Path(__file__).resolve().parents[1]
CHUNK = 1024 * 1024
REMOTE = """set -eu
umask 077
cd /var/lib/reterminal-octo
test "$(id -un)" = rt-octoprint
test -s .octoprint/config.yaml
tmp=$(mktemp -d /var/lib/reterminal-octo/.backup.XXXXXXXX)
trap 'rm -f -- "$tmp/octo.zip" "$tmp/.octo.zip"; rmdir -- "$tmp"' EXIT
venv/bin/octoprint plugins backup:backup --path "$tmp/octo.zip" >&2
test -s "$tmp/octo.zip"
sha256sum "$tmp/octo.zip"
cat "$tmp/octo.zip"
"""


def ssh(target):
    if not re.fullmatch(r"[a-z_][a-z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*", target):
        raise ValueError("Use user@hostname or user@IPv4.")
    return ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=6", target]


def new_folder(parent):
    parent = parent.expanduser().resolve()
    if parent == REPO or REPO in parent.parents or any(
            (p / ".git").exists() for p in (parent, *parent.parents)):
        raise ValueError("Keep backups outside Git checkouts.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = parent / ("reTerminal-" + stamp)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    return folder


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def finish(temp, expected):
    if digest(temp) != expected:
        raise ValueError("SHA-256 mismatch. Incomplete file kept as .partial.")
    final = temp.with_suffix("")
    if final.exists():
        raise FileExistsError(final)
    temp.rename(final)
    with final.with_name(final.name + ".sha256").open("x", encoding="ascii", newline="\n") as f:
        f.write(f"{expected}  {final.name}\n")
    print("Verified:", final, flush=True)
    return final


def check_zip(path):
    with zipfile.ZipFile(path) as z:
        if not {"metadata.json", "basedir/config.yaml", "basedir/users.yaml"} <= set(z.namelist()):
            raise ValueError("Missing OctoPrint settings or account data.")
        if not json.loads(z.read("metadata.json")).get("version") or z.testzip() is not None:
            raise ValueError("Invalid OctoPrint ZIP.")


def receive_zip(target, folder):
    temp = folder / "OctoPrint.zip.partial"
    cmd = ssh(target) + ["sudo -n -H -u rt-octoprint /bin/sh -s"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        proc.stdin.write(REMOTE.encode())
        proc.stdin.close()
        line = proc.stdout.readline(256)
        if not re.fullmatch(rb"[0-9a-f]{64}  /var/lib/reterminal-octo/\.backup\.[a-zA-Z0-9]+/octo\.zip\n", line):
            raise RuntimeError("No ZIP checksum. Check SSH, sudo access and OctoPrint output above.")
        with temp.open("xb") as out:
            while data := proc.stdout.read(CHUNK):
                out.write(data)
        if proc.wait() != 0:
            raise RuntimeError("SSH backup failed. Check the messages above.")
    check_zip(temp)
    return finish(temp, line[:64].decode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Desktop account user@host with an existing verified host key")
    parser.add_argument("destination", type=Path, help="Private parent directory outside any checkout")
    args = parser.parse_args()
    os.umask(0o077)
    ssh(args.target)
    receive_zip(args.target, new_folder(args.destination))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
