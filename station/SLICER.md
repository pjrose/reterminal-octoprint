# PancakeSlicer on the reTerminal

This optional [PancakeSlicer](https://github.com/ZimengXiong/PancakeSlicer) installation serves `http://octoprint.local/slicer/`. Use the [station guide](README.md) first. The helper expects the managed webcam route, a working Caddy dashboard, a 64-bit ARM OS, an active Docker daemon and an OctoPrint login with Settings permission for the browser. The end-to-end ARM64 slicing and printer path needs a hardware test.

## Install

1. Start with the printer idle. Check `uname -m`, `free -h`, `df -h /var/lib`, `ip -4 route` and `sudo docker info`. On a fresh Debian install without Docker, use `sudo apt install docker.io` and `sudo systemctl enable --now docker`. Do not replace a working Docker installation.
2. Leave at least 3 GiB free for the initial image check and additional room for work files. The installer uses a dedicated internal bridge at `172.29.186.0/29`. If that overlaps an existing route, choose a different unused subnet and change the gateway and application addresses in [slicer.py](slicer.py) together before installation.
3. Sign in to OctoPrint through Caddy. Replace `operator` below with the OctoPrint account that will approve the application key. Use an account with only the permissions needed. The helper verifies status, file upload, file selection and print permissions. Use a separate browser account with Settings permission to access the slicer if necessary.

```sh
sudo python3 -I station/slicer.py install --user operator
sudo python3 -I station/slicer.py check
```

Approve only the **PancakeSlicer** request you just initiated. The helper requests the key from OctoPrint on the Pi, passes it to the local printer connection and checks that the connection was saved. A timeout can leave the container and route installed. Use `sudo python3 -I station/slicer.py pair --user operator` to pair again. Revoke obsolete keys from OctoPrint.

## What the installer manages

| Item | Behavior |
| --- | --- |
| Container | `pancakeslicer`, image tag `0.5.15` from GHCR with Docker Hub fallback, ARM64, UID 65532, capabilities dropped, no host port published |
| Resources | One simultaneous job, 2 GiB memory limit and two CPUs requested. Check Docker's actual cgroup support before a large slice. |
| Storage | `reterminal-pancake-data` mounted at `/data`. Treat its contents as private, including the saved printer credentials. |
| Printer connection | OctoPrint on the bridge gateway, TCP 5000. The browser uses Caddy on port 80. |
| Browser access | The Caddy route checks the connected LAN and OctoPrint's [group list permission](https://docs.octoprint.org/en/main/api/access.html). Browser credentials are stripped before the request reaches the slicer. |
| Profile | One Prusa MK3S 0.4 mm nozzle profile, with a starter process and PLA selection when available. Existing unrelated printers and connections block automatic replacement. |

An existing managed container is reused. Changing the image tag in the file alone does not upgrade it. Anyone granted access to this slicer shares its saved printer connection. Limit access to trusted operators. Check the intended printer, nozzle, material, temperatures and G-code preview on a small test model. Do the first test with the printer disconnected. Verify that anonymous browser requests to `/slicer/` are denied. The helper tests the connection without uploading a job or starting a print.

## Identify the running image

The installer starts the container by image ID. Docker can therefore show a SHA-256 value in `.Config.Image` even when the image was pulled by tag. To record the local ID, tags and registry digests without dumping the container environment, run these read-only commands on the Pi.

```sh
image_id=$(sudo docker container inspect --format '{{.Image}}' pancakeslicer) &&
    sudo docker image inspect --format '{{.Id}} {{json .RepoTags}} {{json .RepoDigests}}' "$image_id"
```

Tags can move or be absent. Keep the ID and any registry digest with the private backup. Run `sudo python3 -I station/slicer.py check` from the repository root to test the saved OctoPrint connection. A running container alone cannot confirm pairing or a successful slice.

## Disable

Run `sudo python3 -I station/slicer.py disable`. This removes the managed route and stops the container. It keeps the Docker volume, network and container. Revoke the app key separately in OctoPrint if retiring the integration. The webcam route and main dashboard stay in place. If the LAN changes, disable the slicer, reinstall the webcam route with the new subnet, then rerun the slicer installer. For a legacy camera rule with extra IPv6 ranges, update to the current webcam rule before installing the slicer.
