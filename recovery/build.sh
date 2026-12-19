#!/bin/bash
# Read a trusted, verified capture in the current directory. No block device or mount.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
for tool in tar mke2fs e2fsck debugfs gzip sha256sum mktemp truncate; do
    command -v "$tool" >/dev/null
done
if [[ "$1" == check ]]; then
    tar --version | grep -q "GNU tar"
    exit
fi

size=$1
fsid=$2
label=$3
umask 077
set -C
scratch=$(mktemp -d /var/tmp/reterminal.XXXXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/root"
tar --extract --gzip --file=root.tar.gz --directory="$scratch/root" \
    --numeric-owner --same-owner --same-permissions --acls --xattrs --xattrs-include='*'
for path in etc/fstab etc/passwd var/lib/reterminal-octo/.octoprint/config.yaml; do
    test -s "$scratch/root/$path"
done
test -d "$scratch/root/boot/firmware"
# source.py omits these directories because their metadata can change during capture.
mkdir -p -m 0555 "$scratch/root"/{proc,sys}
mkdir -p -m 0755 "$scratch/root"/{dev,run}
mkdir -p -m 1777 "$scratch/root"/{tmp,var/tmp}
truncate -s "$size" "$scratch/root.ext4"
umask 022
mke2fs -q -t ext4 -b 4096 -m 2 -U "$fsid" -L "$label" -E root_owner=0:0 \
    -d "$scratch/root" "$scratch/root.ext4"
umask 077
e2fsck -fn "$scratch/root.ext4"
debugfs -R 'stat /var/lib/reterminal-octo/.octoprint/config.yaml' "$scratch/root.ext4" | grep 'Type: regular'
cat boot.bin "$scratch/root.ext4" | gzip -1 > reTerminal.img.gz.partial
sha256sum reTerminal.img.gz.partial
