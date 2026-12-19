"""Pi half of image.py. Executed from standard input. Raw disk access is read only."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess as sp
import sys
import uuid

CHUNK = 1024 * 1024
UNITS = ["octoprint.service", "display-manager.service", "docker.socket",
         "docker.service", "containerd.service"]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def output(*command):
    return sp.check_output(command, text=True, timeout=30).strip()


def partitions(mbr):
    require(len(mbr) == 512 and mbr[510:] == b"\x55\xaa", "Expected an MBR disk.")
    p1, p2, p3, p4 = [(mbr[i+4], *struct.unpack_from("<II", mbr, i+8))
                      for i in range(446, 510, 16)]
    require(p1[0] in (11, 12) and p2[0] == 131 and p3 == p4 == (0, 0, 0)
            and p1[1] and p1[2] and p1[1]+p1[2] <= p2[1] <= 4*1024*1024
            and 0 < p2[2] <= 256*1024*1024, "Expected FAT then ext4 on the CM4.")
    return p2[1]*512, p2[2]*512


def inspect():
    root = output("findmnt", "-nro", "SOURCE", "/")
    require(re.fullmatch(r"/dev/mmcblk\d+p2", root) and
            output("findmnt", "-nro", "FSTYPE", "/") == "ext4",
            "Expected ext4 on eMMC partition 2.")
    disk = root[:-2]
    require(Path("/sys/block", Path(disk).name, "device/type").read_text().strip() == "MMC"
            and output("findmnt", "-nro", "SOURCE", "/boot/firmware") == disk+"p1"
            and output("findmnt", "-nro", "FSTYPE", "/boot/firmware") == "vfat",
            "Boot and root must be on the same eMMC.")
    with open(disk, "rb") as f:
        offset, length = partitions(f.read(512))
    require(length == int(output("blockdev", "--getsize64", root)) and
            offset+length <= int(output("blockdev", "--getsize64", disk)),
            "Partition length mismatch.")
    fsid = str(uuid.UUID(output("findmnt", "-nro", "UUID", "/")))
    label = output("findmnt", "-nro", "LABEL", "/")
    require(re.fullmatch(r"[\w.-]{0,16}", label), "Unexpected root label.")
    require(Path("/var/lib/reterminal-octo/.octoprint/config.yaml").is_file()
            and Path("/boot/firmware/cmdline.txt").is_file(), "Wrong station.")
    return disk, {"offset": offset, "size": length, "uuid": fsid, "label": label}


def active():
    units = [u for u in UNITS if sp.run(["systemctl", "is-active", "--quiet", u]).returncode == 0]
    if "docker.service" in units:
        require(set(output("docker", "ps", "--format", "{{.Names}}").splitlines())
                <= {"pancakeslicer"}, "Other containers active. Refusing maintenance.")
        require(output("docker", "info", "--format", "{{.LiveRestoreEnabled}}") == "false",
                "Docker live restore is enabled.")
    require(not list(Path("/dev").glob("ttyACM*")) and not list(Path("/dev").glob("ttyUSB*")),
            "Finish printing, let the printer cool, and disconnect printer USB before imaging.")
    for mount in ("/home", "/var", "/var/lib/docker", "/var/lib/reterminal-octo", "/boot"):
        if Path(mount).exists():
            require(os.stat(mount).st_dev == os.stat("/").st_dev,
                    "Separate filesystem would be skipped: " + mount)
    return units


def prefix(disk, count, stream=None):
    h = hashlib.sha256()
    with open(disk, "rb") as f:
        while count:
            data = f.read(min(CHUNK, count))
            require(data, "Short boot read.")
            if stream:
                stream.write(data)
            h.update(data)
            count -= len(data)
    return h.hexdigest()


class HashedStream:
    def __init__(self, stream):
        self.stream = stream
        self.hash = hashlib.sha256()

    def write(self, data):
        self.hash.update(data)
        return self.stream.write(data)


def root_command(root, swaps):
    args = ["tar", "--create", "--file=-", "--numeric-owner", "--acls", "--xattrs",
            "--xattrs-include=*", "--sparse", "--one-file-system", "--anchored",
            "--directory=" + str(root)]
    # Even with --one-file-system, tar checks the mount point's own metadata.
    # Skip volatile directories entirely. build.sh restores the empty directories.
    excludes = ["./dev", "./proc", "./sys", "./run", "./tmp", "./var/tmp",
                "./var/log/*", "./boot/firmware/*",
                "./var/lib/systemd/random-seed", "./var/lib/systemd/timesync/clock"]
    for line in swaps.splitlines()[1:]:
        path = line.split()[0]
        if not path.startswith("/dev/"):
            require(re.fullmatch(r"/[\w./-]+", path), "Unexpected swap file.")
            excludes.append("." + path)
    args.extend("--exclude=" + pattern for pattern in excludes)
    return [*args, "."]


def send_root(stream):
    args = root_command("/", Path("/proc/swaps").read_text())
    writer = HashedStream(stream)
    with sp.Popen(args, stdout=sp.PIPE) as proc:
        with gzip.GzipFile(fileobj=writer, mode="wb", compresslevel=1, mtime=0) as gz:
            while block := proc.stdout.read(CHUNK):
                gz.write(block)
        require(proc.wait() == 0, "Root files changed or could not be read. Retry while idle.")
    stream.write(writer.hash.hexdigest().encode("ascii"))


def capture(disk, info, units, stream):
    # A transient recovery timer also covers a killed SSH process or a stalled client.
    timer = "reterminal-resume-" + os.urandom(6).hex()
    if units:
        sp.run(["systemd-run", "--quiet", "--unit="+timer, "--on-active=90min",
                "/usr/bin/systemctl", "start", *units], check=True, stdout=sys.stderr)
    try:
        if units:
            sp.run(["systemctl", "stop", *units], check=True, stdout=sys.stderr)
        require(not any(sp.run(["systemctl", "is-active", "--quiet", u]).returncode == 0
                        for u in UNITS), "A station service is still running.")
        os.sync()
        info["boot_hash"] = prefix(disk, info["offset"])
        stream.write(json.dumps(info).encode()+b"\n")
        require(prefix(disk, info["offset"], stream) == info["boot_hash"], "Boot changed.")
        send_root(stream)
        require(prefix(disk, info["offset"]) == info["boot_hash"], "Boot changed during copy.")
        if units:
            sp.run(["systemctl", "is-active", "--quiet", timer+".timer"], check=True)
    finally:
        if units:
            sp.run(["systemctl", "start", *units], check=True, stdout=sys.stderr)
            sp.run(["systemctl", "stop", timer+".timer"], check=True, stdout=sys.stderr)
            print("Station services restarted.", file=sys.stderr)


if __name__ == "__main__":
    device, layout = inspect()
    capture(device, layout, active(), sys.stdout.buffer)
