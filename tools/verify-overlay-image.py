#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify actual squashfs in sysupgrade contains the attach-only hook."""
from pathlib import Path
import argparse, hashlib, subprocess, tarfile, tempfile
NAME='tianyisc_ty-6205m'
HOOK='lib/preinit/79_ty6205m_ubi_overlay'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image_dir',type=Path);p.add_argument('hook',type=Path);p.add_argument('unsquashfs',type=Path)
    a=p.parse_args()
    files=list(a.image_dir.glob('*'+NAME+'*sysupgrade.bin'))
    if len(files)!=1:raise ValueError('expected one device sysupgrade')
    with tarfile.open(files[0],'r:*') as tar:
        member=tar.getmember('sysupgrade-'+NAME+'/root')
        if not member.isfile() or not (0<member.size<=10*1024*1024):raise ValueError('root payload size')
        root=tar.extractfile(member).read()
    with tempfile.TemporaryDirectory(dir=a.image_dir,prefix='.overlay-check-') as temp:
        disk=Path(temp)/'root.squashfs';disk.write_bytes(root)
        data=subprocess.run([str(a.unsquashfs),'-cat',str(disk),HOOK],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
    expected=a.hook.read_bytes()
    if data!=expected:raise ValueError('compiled rootfs does not contain exact reviewed preinit hook')
    print('Verified embedded attach-only preinit hook SHA256',hashlib.sha256(data).hexdigest())

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,tarfile.TarError,subprocess.CalledProcessError) as e:raise SystemExit('OVERLAY IMAGE CHECK FAILED: '+str(e))
