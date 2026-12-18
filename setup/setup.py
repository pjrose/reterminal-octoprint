#!/usr/bin/env python3
"""First-boot installer and desktop launcher for the 5-inch Seeed reTerminal."""
from pathlib import Path
import os, pwd, shutil, socket, subprocess, sys, time
from urllib.request import urlopen

SELF = '/usr/local/sbin/reterminal-octo'
DATA = Path('/var/lib/reterminal-octo')
PY = str(DATA / 'venv/bin/python')
USER = 'rt-octoprint'
READY = Path('/var/lib/reterminal-octo-installed')
URL = 'http://127.0.0.1:5000/plugin/layer1/static/index.html'
LAYER = 'https://github.com/tushgaurav/layer1/archive/2e5bfcdc515cef78693eaa226718f0ea2ef11cbd.zip'
UNIT = Path('/etc/systemd/system')

def run(*args):
    subprocess.run(args, check=True)

def provision():
    if os.geteuid() != 0:
        sys.exit('Run setup with sudo.')
    if READY.exists():
        print('Already installed. No changes made.')
        return
    existing = UNIT / 'octoprint.service'
    if existing.exists() and 'User=rt-octoprint' not in existing.read_text().splitlines():
        sys.exit('Found another OctoPrint service. Leaving it alone.')
    if Path(__file__).resolve() != Path(SELF):
        run('install', '-m', '0755', __file__, SELF)
    (UNIT / 'reterminal-setup.service').write_text(f"""[Unit]
Description=Set up OctoPrint and Layer1 after network connection
After=network.target
ConditionPathExists=!{READY}
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -u {SELF} install
Restart=on-failure
RestartSec=180
TimeoutStartSec=0
[Install]
WantedBy=multi-user.target
""")
    Path('/etc/xdg/autostart/reterminal-octo.desktop').write_text(f"""[Desktop Entry]
Type=Application
Name=OctoPrint touchscreen
Exec=/usr/bin/python3 {SELF} screen
""")
    run('systemctl', 'daemon-reload')
    run('systemctl', 'enable', '--now', '--no-block', 'reterminal-setup.service')

def install():
    if READY.exists():
        return
    print('Waiting for Internet access. Connect Wi-Fi from the desktop or use Ethernet.')
    while True:
        try:
            with socket.create_connection(('pypi.org', 443), timeout=8):
                break
        except OSError:
            time.sleep(12)
    if not DATA.exists():
        run('useradd', '--system', '--create-home', '--home-dir', str(DATA),
            '--shell', '/usr/sbin/nologin', '--user-group', USER)
    if pwd.getpwnam(USER).pw_uid != DATA.stat().st_uid or DATA.stat().st_uid == 0:
        sys.exit('Unexpected service account or home directory.')
    os.environ['DEBIAN_FRONTEND'] = 'noninteractive'
    run('apt-get', '-o', 'Acquire::Retries=3', 'update')
    run('apt-get', '-o', 'DPkg::Lock::Timeout=180', 'install', '-y', '--no-install-recommends',
        'python3-venv', 'python3-dev', 'build-essential', 'libyaml-dev', 'libffi-dev',
        'libssl-dev', 'libjpeg-dev', 'zlib1g-dev', 'ca-certificates', 'libnotify-bin', 'avahi-daemon')
    os.chdir(DATA)
    def as_user(*args):
        run('runuser', '-u', USER, '--', 'env', 'HOME='+str(DATA), 'PIP_CONFIG_FILE=/dev/null', *args)
    as_user('/usr/bin/python3', '-m', 'venv', 'venv')
    as_user(PY, '-m', 'pip', 'install', '--no-cache-dir', '--prefer-binary', 'OctoPrint==2.0.3', LAYER)
    as_user(PY, '-m', 'pip', 'check')
    as_user(PY, '-c', "import importlib.util as u; assert u.find_spec('octoprint_layer1')")
    (UNIT / 'octoprint.service').write_text(f"""[Unit]
Description=OctoPrint for reTerminal
After=network.target
[Service]
User={USER}
Group={USER}
SupplementaryGroups=dialout
WorkingDirectory={DATA}
Environment=HOME={DATA}
ExecStart={DATA}/venv/bin/octoprint serve --host 0.0.0.0 --port 5000
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
UMask=0027
[Install]
WantedBy=multi-user.target
""")
    run('systemctl', 'daemon-reload')
    run('systemctl', 'enable', '--now', 'octoprint.service')
    for _ in range(90):
        if online():
            READY.touch()
            print('OctoPrint is running. Finish the wizard from your PC on port 5000.')
            return
        time.sleep(2)
    sys.exit('Check journalctl -u octoprint. The web service has not responded.')

def online():
    try:
        with urlopen('http://127.0.0.1:5000/', timeout=4) as status:
            return status.status == 200
    except OSError:
        return False

def screen():
    name = pwd.getpwuid(os.getuid()).pw_name
    if os.getuid() < 1000 or name in ('rpi-first-boot-wizard','root','lightdm'):
        return
    if (Path.home() / '.config/disable-octo-kiosk').exists():
        return
    def notify(text):
        if shutil.which('notify-send'):
            subprocess.run(['notify-send', '-t', '14000', 'OctoPrint', text], check=False)
    if not READY.exists():
        notify('Join Wi-Fi or plug in Ethernet. Setup starts automatically when online.')
    while not READY.exists() or not online():
        time.sleep(5)
    ips = subprocess.check_output(['hostname','-I'], text=True).split()
    if ips:
        notify('From your PC, open http://'+ips[0]+':5000/ to finish setup and approve Layer1.')
    os.execlp('chromium', 'chromium', '--kiosk', '--noerrdialogs', '--no-first-run',
        '--no-default-browser-check', '--disable-session-crashed-bubble',
        '--user-data-dir='+str(Path.home()/'.config/octoprint-kiosk'),
        '--force-device-scale-factor=1.75', URL)

if __name__ == '__main__':
    {'setup':provision, 'install':install, 'screen':screen}[sys.argv[1] if len(sys.argv)>1 else 'setup']()
