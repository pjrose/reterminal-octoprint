#!/usr/bin/env python3
"""Capture the dedicated reTerminal over SSH and build a flashable image on Windows."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import uuid
import zipfile

if __package__:
    from .backup import CHUNK, digest, finish, new_folder, receive_zip, ssh
    from .source import partitions, require
else:
    from backup import CHUNK, digest, finish, new_folder, receive_zip, ssh
    from source import partitions, require

HERE = Path(__file__).resolve().parent


def layout(info, mbr):
    offset, size = partitions(mbr)
    require((offset, size) == (info["offset"], info["size"]), "MBR does not match the capture.")
    require(str(uuid.UUID(info["uuid"])) == info["uuid"] and re.fullmatch(
        r"[\w.-]{0,16}", info["label"]), "Invalid root identity.")
    return offset, size


def copy_boot(src, out, info):
    mbr = src.read(512)
    remaining = layout(info, mbr)[0] - len(mbr)
    out.write(mbr)
    report_at = 64 * CHUNK
    while remaining:
        block = src.read(min(CHUNK, remaining))
        require(block, "Short boot transfer.")
        out.write(block)
        remaining -= len(block)
        if out.tell() >= report_at or not remaining:
            print(f"Boot data: {out.tell() / CHUNK:.0f} of {info['offset'] / CHUNK:.0f} MiB", flush=True)
            report_at += 64 * CHUNK


def copy_root(proc, out):
    while block := proc.stdout.read(CHUNK):
        out.write(block)
        if out.tell() % (128 * CHUNK) < CHUNK:
            print(f"Received {out.tell() // CHUNK:,} MiB of compressed files.", flush=True)
    require(proc.wait() == 0, "Remote capture failed. Check the SSH and tar messages above. "
            "Do not restore partial files.")
    require(out.tell() > 64, "Short transfer.")
    out.seek(-64, os.SEEK_END)
    end = out.tell()
    checksum = out.read(64)
    require(re.fullmatch(rb"[a-f0-9]{64}", checksum), "Missing source checksum.")
    out.truncate(end)
    return checksum.decode()


def receive(target, folder):
    boot = folder / "boot.bin.partial"
    root = folder / "root.tar.gz.partial"
    cmd = ssh(target) + ["sudo -n /usr/bin/python3 -I -"]
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE) as proc:
        try:
            proc.stdin.write((HERE / "source.py").read_bytes())
            proc.stdin.close()
        except BrokenPipeError as exc:
            raise RuntimeError("SSH closed before capture. Check login and Caps Lock.") from exc
        print("Checking the Pi and reading boot data...", flush=True)
        header = proc.stdout.readline(2048)
        require(header.startswith(b"{"), "No image header. Check the SSH output above.")
        info = json.loads(header)
        with boot.open("xb") as out:
            copy_boot(proc.stdout, out, info)
        with root.open("x+b") as out:
            info["root_hash"] = copy_root(proc, out)
    finish(boot, info["boot_hash"])
    finish(root, info["root_hash"])
    with (folder / "layout.json").open("x", encoding="ascii") as f:
        json.dump(info, f, indent=2)


def verify_image(path, info):
    with gzip.open(path, "rb") as src:
        mbr = src.read(512)
        offset, size = layout(info, mbr)
        boot_hash = hashlib.sha256(mbr)
        remaining = offset - len(mbr)
        while remaining:
            data = src.read(min(CHUNK, remaining))
            require(data, "Truncated boot partition.")
            boot_hash.update(data)
            remaining -= len(data)
        require(boot_hash.hexdigest() == info["boot_hash"], "Boot verification failed.")
        first = src.read(2048)
        require(first[1080:1082] == b"\x53\xef" and
                first[1128:1144] == uuid.UUID(info["uuid"]).bytes, "Incorrect ext4 identity.")
        length = len(first)
        while data := src.read(4 * CHUNK):
            length += len(data)
            require(length <= size, "Excess image data.")
        require(length == size, "Truncated root partition.")
    print("Uncompressed image size:", offset + size, "bytes")


def builder():
    return ["wsl.exe", "--user", "root", "--exec", "/bin/bash", "-s", "--"]


def build(folder):
    info = json.loads((folder / "layout.json").read_text(encoding="ascii"))
    boot, root = folder / "boot.bin", folder / "root.tar.gz"
    with boot.open("rb") as f:
        offset, size = layout(info, f.read(512))
    require(boot.stat().st_size == offset and digest(boot) == info["boot_hash"]
            and digest(root) == info["root_hash"], "Damaged source capture.")
    temp = folder / "reTerminal.img.gz.partial"
    require(not temp.exists() and not temp.with_suffix("").exists(), "Image already present.")
    print("Building ext4 in WSL and checking it with e2fsck...", flush=True)
    result = sp.run([*builder(), str(size), info["uuid"], info["label"]], cwd=folder,
                    input=(HERE / "build.sh").read_bytes(), check=True, stdout=sp.PIPE)
    lines = result.stdout.decode(errors="replace").splitlines()
    print("\n".join(lines[:-1]))
    require(lines and re.fullmatch(r"[a-f0-9]{64}  reTerminal\.img\.gz\.partial", lines[-1]),
            "Missing image checksum.")
    print("Reading back the complete compressed image...", flush=True)
    verify_image(temp, info)
    finish(temp, lines[-1][:64])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?")
    parser.add_argument("destination", nargs="?", type=Path)
    parser.add_argument("--rebuild", type=Path, help="Build from your own previously verified capture")
    parser.add_argument("--skip-zip", action="store_true", help="A separate ZIP has already been verified")
    args = parser.parse_args()
    os.umask(0o077)
    if args.rebuild:
        if args.target or args.destination:
            parser.error("Use --rebuild alone.")
        build(args.rebuild.resolve())
        return
    if not args.target or not args.destination:
        parser.error("Specify user@host and a private backup directory.")
    ssh(args.target)
    sp.run([*builder(), "check"], input=(HERE / "build.sh").read_bytes(), check=True)
    print("Use a trusted station and private encrypted storage. Wait for the printer to cool,")
    print("unplug printer USB and close desktop work. The kiosk session will close.")
    print("OctoPrint, the display manager and Docker will stop during the SSH copy, then restart.")
    if input("Type idle to proceed: ").strip().lower() != "idle":
        sys.exit("Cancelled.")
    folder = new_folder(args.destination)
    print("Backup directory:", folder, flush=True)
    if not args.skip_zip:
        receive_zip(args.target, folder)
    receive(args.target, folder)
    build(folder)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sp.CalledProcessError, EOFError, zipfile.BadZipFile) as exc:
        sys.exit("Image operation stopped. " + str(exc))
