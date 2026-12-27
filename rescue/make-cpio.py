#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Create a key-only RAM rootfs for a separately built, clean OpenWrt target.
This never connects to a router and requires no privileged host mknod.
"""
from pathlib import Path
import argparse, base64, hashlib, ipaddress, os, re, secrets, stat, subprocess, tempfile

APPLET_NAMES='ash sh cat ls echo mount umount ip ifconfig route dmesg df free ps uptime grep cut head tail printf mkdir rm sync ping tar sha256sum md5sum vi chmod hexdump'.split()

def require(ok,message):
    if not ok: raise ValueError(message)

def command(args,data=None):
    return subprocess.run([str(a) for a in args],input=data,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout

def inside(root,path):
    actual=path.resolve(strict=True)
    require(actual.is_relative_to(root) and actual.is_file(),'refused non-target input')
    return actual

def public_key(path):
    # Read only explicitly supplied PUBLIC key, never infer or generate a client private key.
    raw=path.read_text('utf-8').strip()
    require('\n' not in raw and '\r' not in raw and len(raw)<8192,'one OpenSSH public key required')
    fields=raw.split()
    require(len(fields)>=2 and fields[0] in {'ssh-ed25519','ssh-rsa','ecdsa-sha2-nistp256','ecdsa-sha2-nistp384','ecdsa-sha2-nistp521'},'unsupported public key type')
    try: base64.b64decode(fields[1],validate=True)
    except ValueError as e: raise ValueError('invalid public key encoding') from e
    command(['ssh-keygen','-l','-f',path])
    return (' '.join(fields[:2])+'\n').encode('ascii')

def cpio(entries):
    out=bytearray()
    for ino,(name,mode,data,rmajor,rminor) in enumerate(entries+[('TRAILER!!!',0,b'',0,0)],1):
        n=name.encode('ascii')+b'\0'
        fields=[ino,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,rmajor,rminor,len(n),0]
        out+=b'070701'+''.join(f'{x:08x}' for x in fields).encode()+n
        out+=b'\0'*((-len(out))%4)+data
        out+=b'\0'*((-len(out))%4)
    out+=b'\0'*((-len(out))%512)
    return bytes(out)

def gather(root,files,name,src):
    src=inside(root,src)
    if name in files:return
    data=src.read_bytes()
    require(data[:4]==b'\x7fELF','expected target ELF: '+name)
    files[name]=data
    dynamic=command(['readelf','-d',src]).decode(errors='replace')
    program=command(['readelf','-l',src]).decode(errors='replace')
    for dep in re.findall(r'\(NEEDED\).*?\[([^\]]+)\]',dynamic):
        require(re.fullmatch(r'[A-Za-z0-9_.+-]+',dep),'bad ELF dependency name')
        candidates=[(d+'/'+dep,root/d/dep) for d in ('lib','usr/lib') if (root/d/dep).is_file()]
        require(bool(candidates),'missing target library '+dep)
        gather(root,files,*candidates[0])
    for interp in re.findall(r'Requesting program interpreter:\s*([^\]]+)',program):
        require(interp.startswith('/lib/') and '..' not in interp,'unexpected interpreter')
        gather(root,files,interp.lstrip('/'),root/interp.lstrip('/'))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target-root',type=Path,required=True,help='root-ramips in your clean built tree')
    p.add_argument('--gcc',type=Path,required=True,help='MIPS OpenWrt cross compiler')
    p.add_argument('--public-key',type=Path,required=True,help='your OpenSSH public key only')
    p.add_argument('--interface',required=True,help='known isolated port interface; historic sample eth1')
    p.add_argument('--address',required=True,help='your isolated IPv4 address/prefix, no default')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    root=a.target_root.resolve(strict=True);target=a.output.resolve()
    require(root.is_dir() and not target.exists(),'target root missing or output already exists')
    require(a.gcc.is_file(),'cross compiler missing')
    require(re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',a.interface) and a.interface!='lo','invalid isolated interface name')
    addr=ipaddress.IPv4Interface(a.address)
    require(addr.network.prefixlen in range(8,31) and addr.ip.is_private and not addr.ip.is_loopback and not addr.ip.is_multicast
            and addr.ip not in {addr.network.network_address,addr.network.broadcast_address},'use a valid isolated IPv4 address')
    key=public_key(a.public_key)
    files={}
    gather(root,files,'bin/busybox',root/'bin/busybox')
    gather(root,files,'usr/sbin/dropbear',root/'usr/sbin/dropbear')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='ram-rescue-') as tmp:
        init=Path(tmp)/'init'
        command([a.gcc,'-static','-Os','-s',f'-DRESCUE_IFACE="{a.interface}"',f'-DRESCUE_ADDR="{addr.ip}"',f'-DRESCUE_MASK="{addr.netmask}"',Path(__file__).with_name('init.c'),'-o',init])
        files['init']=init.read_bytes()
    # A random non-disclosed account hash avoids any default credential;
    # Dropbear disables password authentication unconditionally.
    secret=secrets.token_hex(32).encode()+b'\n'
    hashed=command(['openssl','passwd','-6','-stdin'],data=secret).strip()
    require(hashed.startswith(b'$6$'),'unexpected account hash format')
    del secret
    dirs={'bin','sbin','usr','usr/bin','usr/sbin','lib','usr/lib','etc','etc/dropbear','root','root/.ssh','proc','sys','dev','dev/pts','tmp','var','var/run'}
    for name in files:
        path=Path(name).parent
        while str(path)!='.':dirs.add(str(path));path=path.parent
    entries=[(d,stat.S_IFDIR|(0o700 if d in {'root','root/.ssh','etc/dropbear'} else (0o1777 if d=='tmp' else 0o755)),b'',0,0) for d in sorted(dirs,key=lambda x:(x.count('/'),x))]
    entries.extend((name,stat.S_IFREG|0o755,data,0,0) for name,data in sorted(files.items()))
    entries.extend(('bin/'+a,stat.S_IFLNK|0o777,b'busybox',0,0) for a in APPLET_NAMES)
    entries.extend([
        ('etc/passwd',stat.S_IFREG|0o644,b'root:x:0:0:root:/root:/bin/ash\n',0,0),
        ('etc/group',stat.S_IFREG|0o644,b'root:x:0:\n',0,0),
        ('etc/shadow',stat.S_IFREG|0o600,b'root:'+hashed+b':0:0:99999:7:::\n',0,0),
        ('etc/shells',stat.S_IFREG|0o644,b'/bin/ash\n/bin/sh\n',0,0),
        ('etc/dropbear/authorized_keys',stat.S_IFREG|0o600,key,0,0),
        ('root/.ssh/authorized_keys',stat.S_IFREG|0o600,key,0,0),
    ])
    for n,major,minor in [('console',5,1),('null',1,3),('zero',1,5),('tty',5,0),('random',1,8),('urandom',1,9)]:
        entries.append(('dev/'+n,stat.S_IFCHR|0o600,b'',major,minor))
    archive=cpio(entries)
    with target.open('xb') as f:f.write(archive)
    print('Created private RAM rootfs:',len(archive),'bytes; SHA256',hashlib.sha256(archive).hexdigest())
    print('Only your supplied PUBLIC key is installed; no default password or private client key is included.')

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,subprocess.CalledProcessError) as e:raise SystemExit('RESCUE CPIO STOP: '+str(e))
