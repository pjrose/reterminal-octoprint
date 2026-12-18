"""Build a private, local Pi Imager input from the Seeed v1.1.8 image. No physical drive access."""
import base64, gzip, hashlib, lzma, shutil, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_NAME = 'Raspbian-reTerminal-arm64-v1.1.8.tar.xz'
ORIGINAL = 'e7f4d3749672fae8af4193bfa98d6180e060e4505c712c5203f91e705c07df0d'
SIZE = 6652166144
BOOT = 16384*512
FAT = BOOT+32*512
DATA = FAT+2*2040*512
CLUSTER = 2048

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def config():
    source = (HERE/'setup.py').read_bytes().replace(b'\r\n',b'\n')
    compile(source,'setup.py','exec')
    payload = base64.b64encode(gzip.compress(source,mtime=0)).decode()
    return f"""#cloud-config
timezone: America/Chicago
write_files:
  - path: /usr/local/sbin/reterminal-octo
    owner: root:root
    permissions: '0755'
    encoding: gz+b64
    content: {payload}
runcmd:
  - [ /usr/bin/python3, /usr/local/sbin/reterminal-octo, setup ]
""".encode()

def patch(raw):
    # The verified vendor filesystem has existing allocations for both files.
    # Keep both FATs, the volume layout and all Linux partition bytes intact.
    check(raw.is_file() and raw.suffix=='.img' and raw.stat().st_size==SIZE, 'Expected a Seeed .img file')
    with raw.open('r+b') as f:
        check(hashlib.file_digest(f,'sha256').hexdigest()==ORIGINAL,'Wrong base file or damaged download')
        def read_at(pos,size):
            f.seek(pos)
            return f.read(size)
        def chain(n):
            blocks=[]
            while 2<=n<0x0ffffff8:
                check(n<261120 and len(blocks)<64,'Unexpected FAT chain')
                blocks.append(DATA+(n-2)*CLUSTER)
                n=struct.unpack('<I',read_at(FAT+4*n,4))[0]&0xfffffff
            return blocks
        def record(name):
            for block in chain(2):
                for offset in range(block,block+CLUSTER,32):
                    entry=read_at(offset,32)
                    if entry[:11]!=name: continue
                    cluster=int.from_bytes(entry[20:22]+b'','little')*65536+int.from_bytes(entry[26:28],'little')
                    length=int.from_bytes(entry[28:32],'little')
                    blocks=chain(cluster)
                    old=b''.join(read_at(at,CLUSTER) for at in blocks)[:length]
                    return offset,blocks,old
            raise ValueError('Boot file not found')
        user=record(b'USER-D~1   ')
        cmd=record(b'CMDLINE TXT')
        check(user[2].startswith(b'#cloud-config') and b'regdom=CN' in cmd[2],'Unexpected boot settings')
        data=config()
        changes=[(user, data),(cmd,cmd[2].replace(b'regdom=CN',b'regdom=US'))]
        for (_,blocks,_),body in changes:
            check(len(body)<=len(blocks)*CLUSTER,'Boot file exceeds its original allocation')
        for (position,blocks,_),body in changes:
            for n,at in enumerate(blocks):
                f.seek(at)
                f.write(body[n*CLUSTER:(n+1)*CLUSTER].ljust(CLUSTER,b'\0'))
            f.seek(position+28)
            f.write(struct.pack('<I',len(body)))
        f.flush()
        check(record(b'USER-D~1   ')[2]==data and b'regdom=US' in record(b'CMDLINE TXT')[2],'Read-back error')
    print('Verified first-boot data and US radio country.')

def build(source):
    target=HERE/'reTerminal-OctoPrint.img'
    temp=HERE/'reTerminal-unfinished.img'
    check(not target.exists() and not temp.exists(),'Existing output. Use a fresh folder.')
    check(source.is_file(),'Pass the Seeed .tar.xz file as an argument.')
    with lzma.open(source,'rb') as src,temp.open('xb') as dst:
        shutil.copyfileobj(src,dst,4*1024*1024)
    patch(temp)
    temp.rename(target)
    print('Use custom in Raspberry Pi Imager and choose',target)

if __name__=='__main__':
    build(Path(sys.argv[1]) if len(sys.argv)>1 else Path.home()/'Downloads'/SOURCE_NAME)
