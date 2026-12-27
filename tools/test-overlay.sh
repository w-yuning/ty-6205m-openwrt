#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Branch tests use only stubs. They do not read /proc/mtd or /dev on this computer.
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
boot_hook_add(){ [ "$1:$2" = preinit_main:ty6205m_attach_overlay ]; }
. "$ROOT/board/79_ty6205m_ubi_overlay"
# A tiny /proc/mtd fixture tests exact label matching and duplicate refusal.
tmp=$(mktemp "$ROOT/tools/.overlay-test.XXXXXX")
trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<'MAP'
dev:    size   erasesize  name
mtd4: 00400000 00020000 "kernel"
mtd6: 07080000 00020000 "data"
mtd7: 00020000 00020000 "metadata"
MAP
[ "$(ty6205m_mtd_number data "$tmp")" = 6 ]
[ "$(ty6205m_mtd_number kernel "$tmp")" = 4 ]
if ty6205m_mtd_number meta "$tmp" >/dev/null; then exit 1; fi
printf '%s\n' 'mtd8: 07080000 00020000 "data"' >> "$tmp"
if ty6205m_mtd_number data "$tmp" >/dev/null; then exit 1; fi
# All remaining device access is mocked via shell function overrides.
LOG=''
ty6205m_note(){ :; }
ty6205m_board_name(){ echo "$BOARD"; }
ty6205m_mtd_number(){ case "$1" in kernel) echo 4;; data) echo 6;; *) return 1;; esac; }
ty6205m_valid_mtd(){ [ "$GEOMETRY" = yes ] && [ "$1:$2" = '4:4194304' -o "$1:$2" = '6:117964800' ]; }
ty6205m_marker_present(){ [ "$MARKER" = yes ]; }
ty6205m_ubi_for_mtd(){ [ "$1" = 6 ] && [ "$ATTACHED" = yes ] && echo ubi7; }
ty6205m_ubi_magic_present(){ [ "$HEADER" = yes ]; }
ty6205m_attach_data(){ LOG="${LOG}attach,"; [ "$ATTACH_OK" = yes ] || return 1; ATTACHED=yes; }
ty6205m_prepare_volume(){ LOG="${LOG}volume-$1,"; [ "$VOLUME" = yes ]; }
base(){
	BOARD=tianyisc,ty-6205m GEOMETRY=yes MARKER=yes HEADER=yes ATTACHED=no ATTACH_OK=yes VOLUME=yes INITRAMFS=0 LOG=''
}
base; BOARD=other; ty6205m_attach_overlay; [ -z "$LOG" ]
base; INITRAMFS=1; ty6205m_attach_overlay; [ -z "$LOG" ]
base; GEOMETRY=no; ty6205m_attach_overlay; [ -z "$LOG" ]
base; MARKER=no; ty6205m_attach_overlay; [ -z "$LOG" ]
base; HEADER=no; ty6205m_attach_overlay; [ -z "$LOG" ]
base; ATTACH_OK=no; ty6205m_attach_overlay; [ "$LOG" = 'attach,' ]
base; ATTACHED=yes; ty6205m_attach_overlay; [ "$LOG" = 'volume-ubi7,' ]
base; ty6205m_attach_overlay; [ "$LOG" = 'attach,volume-ubi7,' ]
base; VOLUME=no; ty6205m_attach_overlay; [ "$LOG" = 'attach,volume-ubi7,' ]
echo 'PASS: exact unique MTD labels, board/initramfs/geometry/marker/header gates, attach failure and existing dynamic UBI index.'
