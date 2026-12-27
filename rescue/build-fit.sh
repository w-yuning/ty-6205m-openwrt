#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Build a separate RAM FIT using a completed, pinned OpenWrt tree as read-only input.
# The patched Linux source is copied and cleaned before compiling; never uses a router.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
fail(){ printf 'RESCUE BUILD STOP: %s\n' "$*" >&2; exit 1; }
[[ $# == 3 ]] || fail 'usage: rescue/build-fit.sh BUILT_OPENWRT_TREE PRIVATE_CPIO OUTPUT_FIT'
BASE=$(cd -- "$1" && pwd -P); CPIO=$(realpath -- "$2"); OUT=$(realpath -m -- "$3")
JOBS=${JOBS:-4}; RESERVE_GIB=${RESERVE_GIB:-3}
[[ $(id -u) != 0 && "$JOBS" =~ ^[1-9][0-9]*$ ]] && ((JOBS<=12)) || fail 'use an ordinary user with 1–12 jobs'
[[ "$RESERVE_GIB" =~ ^[1-9][0-9]*$ ]] || fail 'reserve must be a positive GiB value'
[[ "$CPIO" =~ ^[A-Za-z0-9_/.-]+$ && -f "$CPIO" && ! -e "$OUT" ]] || fail 'need existing private cpio and unused output path'
[[ $(git -C "$BASE" rev-parse HEAD) == 64900e756efa667774214f9c6b17c113222e01f7 ]] || fail 'wrong pinned OpenWrt commit'
git -C "$BASE" apply --reverse --check "$ROOT/patches/port-25.12.6.patch"
grep -Fxq 'CONFIG_TARGET_ramips_mt7621_DEVICE_tianyisc_ty-6205m=y' "$BASE/.config" || fail 'wrong target'
KDIR="$BASE/build_dir/target-mipsel_24kc_musl/linux-ramips_mt7621"
SOURCE="$KDIR/linux-6.12.112"; DTB="$KDIR/image-mt7621_tianyisc_ty-6205m.dtb"
HOST="$BASE/staging_dir/host"; TARGET="$BASE/staging_dir/target-mipsel_24kc_musl"
TOOLCHAIN="$BASE/staging_dir/toolchain-mipsel_24kc_gcc-14.3.0_musl/bin"; CROSS="$TOOLCHAIN/mipsel-openwrt-linux-musl-"
[[ -s "$SOURCE/.config" && -s "$SOURCE/vmlinux" && -s "$DTB" && -x "${CROSS}gcc" && -x "$HOST/bin/lzma" && -x "$HOST/bin/mkimage" ]] || fail 'complete the base OpenWrt build first'
WORK=$(realpath -m -- "${RESCUE_WORKDIR:-${OUT}.work}")
[[ "$WORK" != "$BASE" && "$WORK/" != "$BASE/"* && "$OUT/" != "$BASE/"* && ! -e "$WORK" ]] || fail 'choose a fresh workspace and output outside the normal OpenWrt tree'
[[ -d "$(dirname -- "$WORK")" && -d "$(dirname -- "$OUT")" ]] || fail 'create private parent directories first'
python3 - "$SOURCE" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]).resolve()
for f in p.rglob('*'):
    if f.is_symlink() and not f.resolve().is_relative_to(p): raise SystemExit('refusing source tree with nonlocal symlink')
PY
# Reserve room for the copy and a fresh set of kernel objects. No full OpenWrt clone.
free=$(df -Pk "$(dirname -- "$WORK")" | awk 'END{print $4}')
size=$(du -sk -- "$SOURCE" | cut -f1)
((free >= size + RESERVE_GIB*1024*1024 + 512*1024)) || fail 'insufficient free space for private copied kernel tree and reserve'
mkdir -m 700 -- "$WORK"; cp -- "$SOURCE/.config" "$WORK/normal.config"; cp -- "$CPIO" "$WORK/rescue.cpio"
cp -a --reflink=auto -- "$SOURCE" "$WORK/linux"
K="$WORK/linux"
export PATH="$HOST/bin:$TOOLCHAIN:$PATH" STAGING_DIR="$TARGET"
KM=(make -C "$K" ARCH=mips CROSS_COMPILE="$CROSS" KBUILD_HAVE_NLS=no)
# This is a private copy only: remove old generated objects, restore verified config.
"${KM[@]}" mrproper
cp "$WORK/normal.config" "$K/.config"
"$K/scripts/config" --file "$K/.config" --enable BLK_DEV_INITRD --enable DEVTMPFS --enable RD_LZMA --enable INITRAMFS_COMPRESSION_LZMA --set-str INITRAMFS_SOURCE "$WORK/rescue.cpio" --enable CMDLINE_BOOL --enable CMDLINE_OVERRIDE --set-str CMDLINE 'console=ttyS0,115200 panic=1'
for a in GZIP BZIP2 XZ LZO LZ4 ZSTD; do "$K/scripts/config" --file "$K/.config" --disable "INITRAMFS_COMPRESSION_$a"; done
"$K/scripts/config" --file "$K/.config" --disable INITRAMFS_COMPRESSION_NONE
"${KM[@]}" olddefconfig
for symbol in BLK_DEV_INITRD DEVTMPFS RD_LZMA INITRAMFS_COMPRESSION_LZMA CMDLINE_OVERRIDE NET_DSA_MT7530 NET_MEDIATEK_SOC; do grep -Fxq "CONFIG_$symbol=y" "$K/.config" || fail "required config missing: $symbol"; done
grep -Fxq "CONFIG_INITRAMFS_SOURCE=\"$WORK/rescue.cpio\"" "$K/.config" || fail 'cpio source not configured'
grep -Fxq 'CONFIG_CMDLINE="console=ttyS0,115200 panic=1"' "$K/.config" || fail 'unexpected compiled command line'
"${KM[@]}" -j"$JOBS" vmlinux
[[ -s "$K/usr/initramfs_inc_data" && -s "$K/vmlinux" ]] || fail 'missing linked kernel/archive'
# Same strip/relocate/LZMA/FIT primitives as OpenWrt v25.12.6 for this board.
"${CROSS}objcopy" -O binary -R .reginfo -R .notes -R .note -R .comment -R .mdebug -R .note.gnu.build-id -S "$K/vmlinux" "$WORK/vmlinux.raw"
cp -a -- "$BASE/target/linux/generic/image/relocate" "$WORK/relocate"
make -C "$WORK/relocate" KERNEL_ADDR=0x80001000 CROSS_COMPILE="$CROSS"
python3 - "$WORK" <<'PY'
from pathlib import Path
import struct,sys
p=Path(sys.argv[1]); loader=(p/'relocate/loader.bin').read_bytes(); kernel=(p/'vmlinux.raw').read_bytes()
(p/'vmlinux.relocated').write_bytes(loader+b'\0'*((-len(loader))%32)+struct.pack('<I',len(kernel))+kernel)
PY
"$HOST/bin/lzma" e "$WORK/vmlinux.relocated" -lc1 -lp2 -pb2 "$WORK/vmlinux.lzma"
cp -- "$DTB" "$WORK/rescue.dtb"
"$BASE/scripts/mkits.sh" -D tianyisc_ty-6205m -o "$WORK/rescue.its" -k "$WORK/vmlinux.lzma" -C lzma -d "$WORK/rescue.dtb" -a 0x82000000 -e 0x82000000 -c config-1 -A mips -v 6.12.112
PATH="$K/scripts/dtc:$PATH" "$HOST/bin/mkimage" -f "$WORK/rescue.its" "$WORK/rescue.fit"
python3 "$ROOT/rescue/verify-fit.py" "$WORK/rescue.fit" "$WORK/rescue.cpio" "$K"
python3 - "$WORK/rescue.fit" "$OUT" <<'PYOUT'
import os,shutil,sys
with open(sys.argv[1],'rb') as src:
    fd=os.open(sys.argv[2],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as dest:shutil.copyfileobj(src,dest)
PYOUT
sha256sum "$OUT"
printf 'Private RAM FIT candidate; NOT a normal factory image or a tested recovery medium. Private workspace: %s\n' "$WORK"
