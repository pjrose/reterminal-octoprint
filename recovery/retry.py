#!/usr/bin/env python3
"""Get a fresh station image, reusing identical data from an earlier local tar.gz."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import sys

BLOCK = 1024 * 1024


def chunks(file):
    # Only use ustar as a boundary hint. Emit all bytes, including padding
    # and extensions. A false match only affects the compression ratio.
    pending = b""
    while block := file.read(BLOCK):
        buf = pending + block
        start = pos = 0
        while (mark := buf.find(b"ustar", pos)) >= 0:
            pos = mark + 5
            header = mark - 257
            if header < start or header % 512 or header+512 > len(buf):
                continue
            while start < header:
                end = min(start + BLOCK, header)
                yield buf[start:end]
                start = end
            yield buf[start:start+512]
            start += 512
        while len(buf)-start >= BLOCK:
            yield buf[start:start+BLOCK]
            start += BLOCK
        pending = buf[start:]
    if pending:
        yield pending


def index_cache(archive, scratch):
    index = {}
    with gzip.open(archive, "rb") as src:
        for data in chunks(src):
            if len(data) >= 1024:
                index[hashlib.sha256(data).digest()] = (scratch.tell(), len(data))
            scratch.write(data)
    scratch.flush()
    return index


def emit(src, wire, known):
    h = hashlib.sha256()
    for data in chunks(src):
        h.update(data)
        key = hashlib.sha256(data).digest() if len(data) >= 1024 else None
        if key in known:
            wire.write(b"R"+key)
        else:
            wire.write(b"D"+struct.pack(">I", len(data))+data)
    return h.digest()


def exact(file, length):
    data = file.read(length)
    if len(data) != length:
        raise ValueError("Truncated transfer.")
    return data


def reconstruct(wire, scratch, index, target):
    h = hashlib.sha256()
    reused = count = 0
    progress = 256 * BLOCK
    while True:
        kind = exact(wire, 1)
        if kind == b"E":
            if exact(wire, 32) != h.digest():
                raise ValueError("Source tar SHA-256 mismatch.")
            print("Source SHA-256 matches. Reused", reused//BLOCK, "MiB.", flush=True)
            return h.hexdigest()
        if kind == b"R":
            offset, n = index[exact(wire, 32)]
            scratch.seek(offset)
            data = exact(scratch, n)
            reused += n
        elif kind == b"D":
            n, = struct.unpack(">I", exact(wire, 4))
            if not 0 < n <= BLOCK:
                raise ValueError("Invalid block size.")
            data = exact(wire, n)
        else:
            raise ValueError("Invalid record. Check remote errors.")
        target.write(data)
        h.update(data)
        count += len(data)
        if count >= progress:
            print("Rebuilt", count//BLOCK, "MiB, reused", reused//BLOCK, "MiB.", flush=True)
            progress += 256 * BLOCK


def run_pi(station):
    keys = sys.stdin.buffer.read()
    if len(keys) % 32:
        raise ValueError("Incomplete cache index.")
    known = {keys[i:i+32] for i in range(0, len(keys), 32)}

    def send_root(wire):
        cmd = station.root_command("/", Path("/proc/swaps").read_text())
        with sp.Popen(cmd, stdout=sp.PIPE) as proc:
            checksum = emit(proc.stdout, wire, known)
            if proc.wait() != 0:
                raise RuntimeError("tar failed. Check any messages above.")
            wire.write(b"E"+checksum)

    station.send_root = send_root
    disk, info = station.inspect()
    units = station.active()
    with gzip.GzipFile(fileobj=sys.stdout.buffer, mode="wb", compresslevel=1, mtime=0) as wire:
        station.capture(disk, info, units, wire)


def get_copy(target, folder, index, scratch):
    import backup
    import image
    here = Path(__file__).resolve().parent
    station = (here / "source.py").read_bytes()
    if b"def root_command(" not in station:
        raise ValueError("Update the recovery helpers before retrying.")
    client = Path(__file__).read_bytes()
    # Read exactly the two local helpers before consuming the binary cache index.
    code = ("import sys,types; r=sys.stdin.buffer.read; s=types.ModuleType(\"station\"); "
            f"exec(r({len(station)}),s.__dict__); "
            f"g={{\"__name__\":\"retry\"}}; exec(r({len(client)}),g); g[\"run_pi\"](s)")
    cmd = backup.ssh(target) + ["sudo -n /usr/bin/python3 -I -c '" + code + "'"]
    boot = folder / "boot.bin.partial"
    root = folder / "root.tar.gz.partial"
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE) as proc:
        proc.stdin.write(station + client + b"".join(index))
        proc.stdin.close()
        with gzip.GzipFile(fileobj=proc.stdout, mode="rb") as wire:
            info = json.loads(wire.readline(2048))
            with boot.open("xb") as f:
                image.copy_boot(wire, f, info)
            with root.open("xb") as f, gzip.GzipFile(fileobj=f, mode="wb", compresslevel=1, mtime=0) as out:
                info["tar_sha256"] = reconstruct(wire, scratch, index, out)
            if wire.read(1):
                raise ValueError("Unexpected data after archive.")
        if proc.wait() != 0:
            raise RuntimeError("Station checks failed. Leave partial files alone.")
    with gzip.open(root, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != info["tar_sha256"]:
            raise ValueError("Saved archive does not match Pi.")
    info["root_hash"] = backup.digest(root)
    backup.finish(boot, info["boot_hash"])
    backup.finish(root, info["root_hash"])
    with (folder / "layout.json").open("x", encoding="ascii") as f:
        json.dump(info, f, indent=2)


def main():
    import argparse
    import tempfile
    import backup
    import image
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target")
    parser.add_argument("previous", type=Path, help="Your previous capture folder (kept intact)")
    args = parser.parse_args()
    backup.ssh(args.target)
    os.umask(0o077)
    previous = args.previous.resolve()
    archive = previous / "root.tar.gz"
    if not archive.exists():
        archive = previous / "root.tar.gz.partial"
    if not archive.is_file():
        sys.exit("Missing previous root archive.")
    sp.run([*image.builder(), "check"], input=(image.HERE / "build.sh").read_bytes(), check=True)
    print("Wait for cooldown, unplug printer USB, close desktop apps and keep the PC awake.")
    print("The display manager, OctoPrint and Docker will stop briefly for a fresh copy.")
    if input("Type idle to proceed: ").strip().lower() != "idle":
        sys.exit("Cancelled.")
    folder = backup.new_folder(previous.parent)
    print("New directory:", folder, flush=True)
    print("Reading the old archive for matching blocks before SSH login...", flush=True)
    with tempfile.TemporaryFile(dir=folder) as scratch:
        index = index_cache(archive, scratch)
        print(len(index), "cached blocks. Connecting to the station...", flush=True)
        get_copy(args.target, folder, index, scratch)
    image.build(folder)


if __name__ == "__main__":
    main()
