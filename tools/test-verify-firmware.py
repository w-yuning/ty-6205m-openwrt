# SPDX-License-Identifier: GPL-2.0-only
"""A non-bootable synthetic structural fixture; never substitutes for actual image verification."""
from pathlib import Path
from tempfile import TemporaryDirectory
import io, struct, tarfile, runpy
ns=runpy.run_path(str(Path(__file__).with_name('verify-firmware.py')))
def fdt(tree):
    strings=bytearray();offsets={};tokens=bytearray()
    def align(x):x+=b'\0'*((-len(x))%4)
    def nameoff(name):
        if name not in offsets:
            offsets[name]=len(strings);strings.extend(name.encode()+b'\0')
        return offsets[name]
    def node(name,attrs,kids):
        tokens.extend(struct.pack('>I',1)+name.encode()+b'\0');align(tokens)
        for k,v in attrs.items():
            tokens.extend(struct.pack('>III',3,len(v),nameoff(k))+v);align(tokens)
        for n,a,c in kids:node(n,a,c)
        tokens.extend(struct.pack('>I',2))
    node('',tree[0],tree[1]);tokens.extend(struct.pack('>I',9))
    off_rsv=40;off_struct=56;off_strings=off_struct+len(tokens);total=off_strings+len(strings)
    return struct.pack('>10I',0xd00dfeed,total,off_struct,off_strings,off_rsv,17,16,0,len(strings),len(tokens))+b'\0'*16+tokens+strings
def prop(x):return x.encode()+b'\0'
parts=[]
for label,start,blocks in ns['EXPECTED']:
    attrs={'label':prop(label),'reg':struct.pack('>II',start*ns['PEB'],blocks*ns['PEB'])}
    if label in {'bootloader','product','factory'}:attrs['read-only']=b''
    parts.append((f'partition@{start*ns["PEB"]:x}',attrs,[]))
dtb=fdt(({'compatible':b'tianyisc,ty-6205m\0mediatek,mt7621-soc\0'},[('nand@1e003000',{},[('partitions',{},parts)])]))
fit=fdt(({},[('images',{},[
    ('kernel-1',{'type':prop('kernel'),'arch':prop('mips'),'compression':prop('lzma'),
        'load':struct.pack('>I',0x82000000),'entry':struct.pack('>I',0x82000000),'data':b'NONBOOTABLE_TEST'},[]),
    ('fdt-1',{'type':prop('flat_dt'),'data':dtb},[])
])]))
root=b'hsqsNONBOOTABLE_TEST_ONLY'
n=ns['NAME'];K=ns['KERNEL'];R=ns['ROOTFS']
base=Path(__file__).resolve().parent
with TemporaryDirectory(dir=base,prefix='.fixture-') as t:
    p=Path(t);factory=p/('test-'+n+'-factory.bin');sysupgrade=p/('test-'+n+'-sysupgrade.bin')
    data=fit.ljust(K,b'\0')+root.ljust(R,b'\0')
    factory.write_bytes(data)
    with tarfile.open(sysupgrade,'w') as tar:
        for suffix,d in [('kernel',fit),('root',root)]:
            member=tarfile.TarInfo('sysupgrade-'+n+'/'+suffix);member.size=len(d)
            tar.addfile(member,io.BytesIO(d))
    out=ns['verify'](p);assert out['factory']['bytes']==K+R
    factory.write_bytes(data+b'X')
    try:ns['verify'](p)
    except ValueError:pass
    else:raise AssertionError('accepted oversized fixture')
print('PASS non-bootable synthetic FIT/tar/factory fixture + oversized negative control.')
