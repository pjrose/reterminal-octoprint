"""Validate reuse without an SSH connection, including a damaged local cache."""
import gzip
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from recovery import backup, image, retry


class CacheTests(unittest.TestCase):
    def test_modified_and_truncated_bytes_are_rejected(self):
        before = os.urandom(retry.BLOCK + 1255)
        after = before[:retry.BLOCK]+b"other contents"
        with tempfile.TemporaryDirectory() as d:
            archive = Path(d) / "cache.gz"
            archive.write_bytes(gzip.compress(before))
            scratch = io.BytesIO()
            lookup = retry.index_cache(archive, scratch)
            wire = io.BytesIO()
            checksum = retry.emit(io.BytesIO(after), wire, set(lookup))
            encoded = wire.getvalue()+b"E"+checksum
            self.assertLess(len(encoded), 128)
            output = io.BytesIO()
            retry.reconstruct(io.BytesIO(encoded), scratch, lookup, output)
            self.assertEqual(output.getvalue(), after)
            scratch.seek(0)
            scratch.write(b"damaged")
            for payload in (encoded, encoded[:-4], b"D\xff\xff\xff\xff", b"X"):
                with self.assertRaises(ValueError):
                    retry.reconstruct(io.BytesIO(payload), scratch, lookup, io.BytesIO())

    def test_both_ends_of_the_ssh_stream(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            data = bytes(range(256))*20000
            marker = bytes(257)+b"ustar"+bytes(250)
            archive = folder / "initial.gz"
            archive.write_bytes(gzip.compress(marker + data))
            scratch = io.BytesIO()
            lookup = retry.index_cache(archive, scratch)
            fake = b'''
import struct, hashlib, sys
def root_command(root, swaps):
    return [sys.executable, "-c", "import sys;sys.stdout.buffer.write(b'changed'.ljust(512,b'0')+bytes(257)+b'ustar'+bytes(250)+bytes(range(256))*20000)"]
def inspect():
    return None, None
def active():
    return []
def capture(disk, info, units, stream):
    m = bytearray(4096)
    m[510:512] = bytes.fromhex("55aa")
    struct.pack_into("<B3xII",m,450,12,1,7)
    struct.pack_into("<B3xII",m,466,131,8,131072)
    info = dict(offset=4096,size=67108864,label="rootfs",uuid="12345678-1234-1234-1234-123456789abc",boot_hash=hashlib.sha256(m).hexdigest())
    import json
    stream.write(json.dumps(info).encode()+bytes([10])+m)
    send_root(stream)
'''
            popen = subprocess.Popen
            read = Path.read_bytes

            def simulate(command, **kwargs):
                code = command[-1].split(" -c '")[1][:-1]
                return popen([sys.executable, "-I", "-c", code], **kwargs)

            # The dummy remote has no /proc on Windows. Supply a test swap table.
            def local_source(p):
                if p.name == "source.py":
                    return fake
                return read(p).replace(b'Path("/proc/swaps").read_text()', b'""')

            with (patch.dict(sys.modules, backup=backup, image=image),
                  patch.object(subprocess, "Popen", side_effect=simulate),
                  patch.object(Path, "read_bytes", local_source)):
                retry.get_copy("pi@test", folder, lookup, scratch)
            root = gzip.decompress((folder / "root.tar.gz").read_bytes())
            self.assertEqual(root, b"changed".ljust(512,b"0")+marker+data)
            self.assertIn(hashlib.sha256(root).hexdigest(), (folder / "layout.json").read_text())
