#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline check of actual produced TY-6205M images. Never accesses a device."""
from pathlib import Path
import argparse, hashlib, struct, tarfile, json

PEB=131072
KERNEL=32*PEB
ROOTFS=80*PEB
NAME='tianyisc_ty-6205m'
COMPAT=b'tianyisc,ty-6205m'
EXPECTED=[('bootloader',0,4),('config',4,2),('product',6,2),('factory',8,4),('kernel',12,32),('rootfs',44,80),('data',124,900)]

def need(ok,reason):
    if not ok: raise ValueError(reason)

def dt_nodes(data):
    need(len(data)>=40,'truncated FDT')
    magic,total,off_struct,off_strings,off_rsv,version,last,boot,size_strings,size_struct=struct.unpack_from('>10I',data)
    need(magic==0xd00dfeed and total<=len(data),'bad FDT magic/total')
    need(version>=16 and off_struct+size_struct<=total and off_strings+size_strings<=total,'bad FDT blocks')
    strings=data[off_strings:off_strings+size_strings]
    off=off_struct;end=off_struct+size_struct
    stack=[];nodes={}
    while off+4<=end:
        token=struct.unpack_from('>I',data,off)[0];off+=4
        if token==1:
            z=data.find(b'\0',off,end);need(z>=0,'unterminated FDT node')
            node=data[off:z].decode('ascii');off=(z+4)&~3
            stack.append(node);nodes['/'.join(stack) or '/']={}
        elif token==2:
            need(bool(stack),'unbalanced FDT node');stack.pop()
        elif token==3:
            need(bool(stack) and off+8<=end,'bad FDT property')
            length,nameoff=struct.unpack_from('>II',data,off);off+=8
            z=strings.find(b'\0',nameoff)
            need(z>=nameoff and off+length<=end,'bad FDT property bounds')
            name=strings[nameoff:z].decode('ascii')
            nodes['/'.join(stack) or '/'][name]=data[off:off+length]
            off=(off+length+3)&~3
        elif token==4: continue
        elif token==9:
            need(not stack,'unterminated FDT stack');return nodes,total
        else: raise ValueError('unexpected FDT token')
    raise ValueError('missing FDT end')

def string(value):return value.rstrip(b'\0')
def u32(value):
    need(len(value)==4,'bad u32 property');return struct.unpack('>I',value)[0]

def check_fit(kernel):
    need(0<len(kernel)<=KERNEL,'kernel exceeds 4 MiB')
    nodes,total=dt_nodes(kernel)
    kn=[v for k,v in nodes.items() if k.startswith('/images/') and string(v.get('type',b''))==b'kernel']
    dt=[v for k,v in nodes.items() if k.startswith('/images/') and string(v.get('type',b''))==b'flat_dt']
    need(len(kn)==1 and len(dt)==1,'wrong FIT image entries')
    k=kn[0];d=dt[0]
    need(string(k['arch'])==b'mips' and string(k['compression'])==b'lzma','wrong FIT architecture/compression')
    need(u32(k['load'])==0x82000000 and u32(k['entry'])==0x82000000,'wrong historic FIT addresses')
    need('data' in k and 'data' in d,'expected embedded kernel and DTB')
    tree,_=dt_nodes(d['data'])
    need(COMPAT in tree['/']['compatible'].split(b'\0'),'wrong board compatible')
    parent='/nand@1e003000/partitions'
    for label,start,blocks in EXPECTED:
        item=tree[parent+f'/partition@{start*PEB:x}']
        need(string(item['label'])==label.encode(),'partition name mismatch')
        need(struct.unpack('>II',item['reg'])==(start*PEB,blocks*PEB),'partition geometry mismatch')
        need(('read-only' in item)==(label in {'bootloader','product','factory'}),'partition read-only flag mismatch')
    for name,props in tree.items():
        need(not {'local-mac-address','mac-address','serial-number'}.intersection(props),'unit-specific DTB field present')
    return {'fit_bytes':total,'dtb_sha256':hashlib.sha256(d['data']).hexdigest()}

def digest(data):return hashlib.sha256(data).hexdigest()

def verify(folder):
    def only(glob):
        files=list(folder.glob(glob));need(len(files)==1,'expected one '+glob);return files[0]
    factory=only('*'+NAME+'*factory.bin')
    sysupgrade=only('*'+NAME+'*sysupgrade.bin')
    fdata=factory.read_bytes();sdata=sysupgrade.read_bytes()
    need(len(fdata)==KERNEL+ROOTFS,'factory image must be exactly 14 MiB; refuses oversized payload')
    need(fdata[KERNEL:KERNEL+4]==b'hsqs','factory rootfs not at 4 MiB boundary')
    prefix='sysupgrade-'+NAME+'/'
    with tarfile.open(sysupgrade,'r:*') as tar:
        entries={m.name:m for m in tar if m.isfile()}
        need(prefix+'kernel' in entries and prefix+'root' in entries,'missing sysupgrade kernel/root members')
        need(0<entries[prefix+'kernel'].size<=KERNEL,'sysupgrade kernel outside partition')
        need(0<entries[prefix+'root'].size<=ROOTFS,'sysupgrade root outside partition')
        k=tar.extractfile(entries[prefix+'kernel']).read()
        r=tar.extractfile(entries[prefix+'root']).read()
    need(r[:4]==b'hsqs','sysupgrade root not squashfs')
    need(fdata[:len(k)]==k,'factory kernel differs from sysupgrade kernel')
    need(fdata[KERNEL:KERNEL+len(r)]==r,'factory root differs from sysupgrade root')
    return {'factory':{'name':factory.name,'bytes':len(fdata),'sha256':digest(fdata)},
            'sysupgrade':{'name':sysupgrade.name,'bytes':len(sdata),'sha256':digest(sdata)},
            'kernel_payload_bytes':len(k),'root_payload_bytes':len(r),**check_fit(k)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('image_dir',type=Path);args=p.parse_args()
    try: print(json.dumps(verify(args.image_dir),indent=2,ensure_ascii=False))
    except (ValueError,OSError,KeyError,struct.error,tarfile.TarError) as e:
        raise SystemExit('FIRMWARE CHECK FAILED: '+str(e))
