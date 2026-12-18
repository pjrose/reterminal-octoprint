"""30 minute screen power management for the reTerminal. Run as desktop user."""
import sys
import os
import re
import socket
import subprocess as sp
import stat
import time
import shutil
import tempfile
from pathlib import Path

HOME=Path.home()
MARK='# reTerminal display timer v1'
DESKTOP=HOME/'.config/autostart/reterminal-30min.desktop'
BIN=HOME/'.local/bin/reterminal-30min'
RUN=Path('/run/user')/str(os.getuid())
PID=RUN/'reterminal-30min.pid'
LOG=RUN/'reterminal-30min.log'
MODE=sys.argv[1] if len(sys.argv)>1 else 'install'
def check(ok,msg):
    if not ok:raise RuntimeError(msg)
def ours(path):
    if path.exists() or path.is_symlink():
        check(not path.is_symlink() and path.is_file() and MARK in path.read_text().splitlines(),'Existing custom file left alone: '+str(path))
def place(path,body,perm):
    ours(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,mode='w',delete=False) as f:
        f.write(body)
    os.chmod(f.name,perm)
    os.replace(f.name,path)
def display():
    for p in sorted(RUN.glob('wayland-*')):
        if not stat.S_ISSOCK(p.stat().st_mode) or p.stat().st_uid!=os.getuid():continue
        env=dict(os.environ,XDG_RUNTIME_DIR=str(RUN),WAYLAND_DISPLAY=p.name)
        env.setdefault('DBUS_SESSION_BUS_ADDRESS','unix:path='+str(RUN/'bus'))
        a=sp.run(['/usr/bin/wlopm'],capture_output=True,text=True,env=env,timeout=6)
        if a.returncode:continue
        ports=[r.split()[0].rstrip(':') for r in a.stdout.splitlines() if r.strip()]
        panel=[x for x in ports if re.fullmatch(r'DSI-[0-9]+',x)]
        if len(panel)==1:return env,panel[0]
        print('Detected outputs:',ports)
    raise RuntimeError('No single DSI panel found. Check that Layer1 is on the desktop and run again.')
def proc_args(pid):
    p=Path('/proc')/str(pid)
    try:
        if p.stat().st_uid==os.getuid():return (p/'cmdline').read_bytes().decode(errors='replace').strip('\0').split('\0')
    except OSError:pass
    return []
def prev():
    if not PID.is_file():return None
    try:pid=int(PID.read_text().strip())
    except ValueError:return None
    args=proc_args(pid)
    if len(args)==9 and args[:6]==['/usr/bin/swayidle','-C','/dev/null','-w','timeout','1800'] and args[7]=='resume' and args[6].startswith('/usr/bin/wlopm --off DSI-') and args[8]==args[6].replace('--off','--on'):
        return pid
def conf():
    files=[HOME/'.config/labwc/autostart',Path('/etc/xdg/labwc/autostart')]
    for p in files:
        if p.is_file() and any('swayidle' in line and 'wlopm' in line for line in p.read_text().splitlines() if not line.lstrip().startswith('#')):
            raise RuntimeError('Another screen timer exists in '+str(p)+'. Left it unchanged to avoid two timers.')
    for p in Path('/proc').glob('[0-9]*'):
        args=proc_args(p.name)
        if args and Path(args[0]).name=='swayidle' and 'wlopm' in ' '.join(args) and int(p.name)!=prev():
            raise RuntimeError('Another output power timer is running. Left it unchanged.')
def command(port):
    return ['/usr/bin/swayidle','-C','/dev/null','-w','timeout','1800','/usr/bin/wlopm --off '+port,'resume','/usr/bin/wlopm --on '+port]
def launcher(port):
    return '''#!/bin/sh
'''+MARK+'''
set -eu
p="$XDG_RUNTIME_DIR/reterminal-30min.pid"
echo "$$" > "$p"
exec /usr/bin/swayidle -C /dev/null -w timeout 1800 '/usr/bin/wlopm --off '''+port+"""' resume '/usr/bin/wlopm --on """+port+"""'
"""
def main():
    check(MODE in ('install','undo'),'Choose install or undo.')
    check(os.getuid()!=0 and RUN.is_dir(),'Run as the logged-in desktop user without sudo.')
    for p in (BIN,DESKTOP):ours(p)
    if MODE=='undo':
        pid=prev()
        if pid:os.kill(pid,15)
        for p in (BIN,DESKTOP,PID):p.unlink(missing_ok=True)
        print('Removed the 30 minute display timer.')
        return
    for s in ('swayidle','wlopm'):check(os.access('/usr/bin/'+s,os.X_OK),'Missing '+s)
    env,port=display()
    conf()
    desktop='[Desktop Entry]\n'+MARK+'\nType=Application\nName=reTerminal display timer\nExec='+str(BIN)+'\nTerminal=false\n'
    if not prev():
        with LOG.open('a') as f:
            proc=sp.Popen(command(port),env=env,start_new_session=True,stdin=sp.DEVNULL,stdout=f,stderr=f)
        time.sleep(1.3)
        check(proc.poll() is None,'swayidle could not start. '+LOG.read_text()[-380:])
        PID.write_text(str(proc.pid))
        check(prev()==proc.pid,'Could not verify swayidle.')
    place(BIN,launcher(port),0o755)
    place(DESKTOP,desktop,0o644)
    check(DESKTOP.read_text()==desktop and BIN.read_text()==launcher(port) and prev(),'Could not verify installation.')
    print('ACTIVE on '+socket.gethostname()+' / '+port+' / 1800 seconds idle / wake on input / desktop autostart verified.')
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('Setup stopped:',exc,file=sys.stderr)
        sys.exit(1)
