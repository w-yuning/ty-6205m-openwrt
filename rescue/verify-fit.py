#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline check of a separate, actually built TY-6205M RAM FIT and supplied cpio."""
from pathlib import Path
import argparse,lzma,hashlib,runpy,struct,zlib,json

def require(ok,msg):
    if not ok:raise ValueError(msg)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('fit',type=Path);p.add_argument('cpio',type=Path);p.add_argument('kernel_dir',type=Path,help='private compiled Kbuild output/source copy');a=p.parse_args()
    api=runpy.run_path(str(Path(__file__).resolve().parents[1]/'tools/verify-firmware.py'))
    fit=a.fit.read_bytes();want=a.cpio.read_bytes();nodes,total=api['dt_nodes'](fit)
    require(total==len(fit),'unexpected data beyond embedded FIT')
    images=[(name,v) for name,v in nodes.items() if name.startswith('/images/') and name.count('/')==2]
    kernels=[(name,v) for name,v in images if v.get('type',b'').rstrip(b'\0')==b'kernel']
    dtbs=[(name,v) for name,v in images if v.get('type',b'').rstrip(b'\0')==b'flat_dt']
    require(len(images)==2 and len(kernels)==len(dtbs)==1,'expected only an embedded kernel and DTB (no separate ramdisk/NAND payload)')
    kn,k=kernels[0];dn,d=dtbs[0]
    require(k.get('compression',b'').rstrip(b'\0')==b'lzma','unexpected rescue FIT compression')
    require(k.get('arch',b'').rstrip(b'\0')==b'mips','unexpected rescue FIT architecture')
    require(api['u32'](k['load'])==api['u32'](k['entry'])==0x82000000,'unexpected rescue FIT addresses')
    require(d.get('arch',b'').rstrip(b'\0')==b'mips' and d.get('compression',b'').rstrip(b'\0')==b'none','unexpected DTB properties')
    for name,v in images:
        data=v['data']; expected={b'crc32':struct.pack('>I',zlib.crc32(data)),b'sha1':hashlib.sha1(data).digest()}
        actual={p['algo'].rstrip(b'\0'):p['value'] for n,p in nodes.items() if n.startswith(name+'/hash-')}
        require(actual==expected,'FIT internal hash mismatch: '+name)
    default=nodes['/configurations']['default'].rstrip(b'\0').decode('ascii'); config=nodes['/configurations/'+default]
    require(config['kernel'].rstrip(b'\0').decode()==kn.rsplit('/',1)[1] and config['fdt'].rstrip(b'\0').decode()==dn.rsplit('/',1)[1] and 'ramdisk' not in config,'unexpected default boot configuration')
    dt,_=api['dt_nodes'](d['data']); require(b'tianyisc,ty-6205m' in dt['/']['compatible'].split(b'\0'),'wrong board')
    args=dt.get('/chosen',{}).get('bootargs',b'').decode('ascii',errors='replace').rstrip('\0')
    require(not any(s.startswith('root=') for s in args.split()),'NAND root= in rescue device tree')
    source_dtb=a.kernel_dir.parent/'rescue.dtb'
    require(source_dtb.is_file() and source_dtb.read_bytes()==d['data'],'FIT DTB differs from retained reviewed base DTB')
    cfg=set((a.kernel_dir/'.config').read_text().splitlines())
    for symbol in ('BLK_DEV_INITRD','DEVTMPFS','RD_LZMA','INITRAMFS_COMPRESSION_LZMA','CMDLINE_OVERRIDE','NET_DSA_MT7530','NET_MEDIATEK_SOC'):
        require('CONFIG_'+symbol+'=y' in cfg,'rescue kernel config lacks '+symbol)
    require('CONFIG_CMDLINE="console=ttyS0,115200 panic=1"' in cfg,'unexpected compiled kernel command line')
    payload=lzma.decompress(k['data']); packed=(a.kernel_dir/'usr/initramfs_inc_data').read_bytes()
    require(lzma.decompress(packed)==want,'compiled initramfs does not decode to exactly the supplied cpio')
    require(packed in payload,'could not prove exact compressed cpio is embedded in the relocated kernel')
    result={'fit_bytes':len(fit),'sha256':hashlib.sha256(fit).hexdigest(),'outer_kernel_lzma_bytes':len(k['data']),'decompressed_relocated_kernel_bytes':len(payload),'cpio_bytes':len(want),'embedded_compressed_cpio_bytes':len(packed),'dtb_sha256':hashlib.sha256(d['data']).hexdigest(),'embedded_crc32_sha1_verified':True,'embedded_cpio_exact':True,'device_booted':False}
    print(json.dumps(result,indent=2)); print('No hardware boot/recovery assertion.')

if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,lzma.LZMAError,struct.error) as e:raise SystemExit('RESCUE FIT CHECK FAILED: '+str(e))
