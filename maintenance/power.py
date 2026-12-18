"""Authorize power-off for the hardened OctoPrint service. Never power off here."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

RULE = Path("/etc/polkit-1/rules.d/49-reterminal-octoprint.rules")
ACCOUNT = "rt-octoprint"
UNIT = "octoprint.service"
ALLOWED = ("power-off", "power-off-multiple-sessions")
POLICY = r"""// reTerminal OctoPrint power-off v2
polkit.addRule(function(action, subject) {
    if (subject.user !== "rt-octoprint" ||
        (action.id !== "org.freedesktop.login1.power-off" &&
         action.id !== "org.freedesktop.login1.power-off-multiple-sessions")) {
        return;
    }
    if (subject.system_unit) {
        if (subject.system_unit === "octoprint.service" &&
            subject.no_new_privileges === true) {
            return polkit.Result.YES;
        }
        return;
    }
    // pkcheck --process and older D-Bus versions may omit unit metadata.
    // Restrict this path to a numeric process in the exact system cgroup.
    if (!/^[1-9][0-9]*$/.test(String(subject.pid))) return;
    var base = "/proc/" + subject.pid + "/";
    try {
        var cg = polkit.spawn(["/usr/bin/cat", base + "cgroup"]);
        if (cg.trim() !== "0::/system.slice/octoprint.service") return;
        var status = polkit.spawn(["/usr/bin/cat", base + "status"]);
        if (/^NoNewPrivs:\s+1$/m.test(status) &&
            polkit.spawn(["/usr/bin/cat", base + "cgroup"]) === cg) {
            return polkit.Result.YES;
        }
    } catch (err) {
        return;
    }
});
"""
COMMAND = ("/usr/bin/busctl --system call org.freedesktop.login1 "
           "/org/freedesktop/login1 org.freedesktop.login1.Manager PowerOff b false")


def service_subject():
    import pwd
    properties = sp.check_output(
        ["systemctl", "show", UNIT, "-p", "User", "-p", "MainPID",
         "-p", "ActiveState", "-p", "NoNewPrivileges"], text=True)
    info = dict(line.split("=", 1) for line in properties.splitlines())
    if (info["User"] != ACCOUNT or info["ActiveState"] != "active" or
            info["NoNewPrivileges"] != "yes" or int(info["MainPID"]) < 2):
        raise RuntimeError("Expected an active, restricted rt-octoprint service.")
    pid = info["MainPID"]
    proc = Path("/proc") / pid
    uid = pwd.getpwnam(ACCOUNT).pw_uid
    if uid == 0 or proc.stat().st_uid != uid:
        raise RuntimeError("Unexpected service process owner.")
    # Field 22 starts at index 19 after removing pid and (comm).
    started = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
    return f"{pid},{started},{uid}"


def authorized(subject, action):
    p = sp.run(["pkcheck", "--action-id", "org.freedesktop.login1." + action,
                "--process", subject], capture_output=True, timeout=6)
    if p.returncode not in (0, 1, 2):
        raise RuntimeError("Could not query polkit for " + action)
    return p.returncode == 0


def verify():
    subject = service_subject()
    for _ in range(16):
        if all(authorized(subject, a) for a in ALLOWED):
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("Power-off denied. Check polkit version and journalctl -u polkit.")
    for action in ("reboot", "power-off-ignore-inhibit"):
        if authorized(subject, action):
            raise RuntimeError("Another policy already grants " + action)
    if subject != service_subject():
        raise RuntimeError("Service restarted during the check. Run the check again.")
    print("Verified power-off. Reboot and inhibitor override denied. No power action sent.")
    print("OctoPrint > Settings > Server > Shutdown system:")
    print(COMMAND)


def apply(mode):
    if RULE.is_symlink() or (RULE.exists() and RULE.read_text() != POLICY):
        raise RuntimeError("Existing custom rule left alone.")
    if mode == "undo":
        RULE.unlink(missing_ok=True)
        print("Removed the managed power-off rule. Restore your previous Server setting.")
        return
    service_subject()
    if not Path("/usr/bin/busctl").is_file():
        raise RuntimeError("busctl is unavailable.")
    sp.run(["systemctl", "is-active", "--quiet", "polkit.service"], check=True)
    if mode == "check" or RULE.exists():
        verify()
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=RULE.parent, delete=False) as f:
        f.write(POLICY)
    staging = Path(f.name)
    try:
        staging.chmod(0o644)
        os.link(staging, RULE)
        try:
            verify()
        except BaseException:
            if staging.samefile(RULE):
                RULE.unlink()
            raise
    finally:
        staging.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("install", "check", "undo"))
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("Use sudo python3 -I power.py " + args.mode)
    try:
        apply(args.mode)
    except (OSError, RuntimeError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
