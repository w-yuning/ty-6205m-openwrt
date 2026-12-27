#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Mock-only test of the prepared OpenWrt source; never uses devices or an image.
set -eu
[ "$#" -eq 1 ] || { echo "usage: $0 PREPARED_OPENWRT_TREE" >&2; exit 2; }
PLATFORM="$1/target/linux/ramips/mt7621/base-files/lib/upgrade/platform.sh"
[ -r "$PLATFORM" ] || { echo "prepare the patched source first" >&2; exit 2; }
board_name() { printf '%s\n' "$BOARD"; }
get_magic_long() { printf '%s\n' deadbeef; }
# Any flash, filesystem, or reboot action during a test is an immediate failure.
prohibited() { echo "unexpected operation in mock-only test" >&2; exit 90; }
mtd() { prohibited; }; dd() { prohibited; }; rm() { prohibited; }
mkdir() { prohibited; }; tar() { prohibited; }; sync() { prohibited; }
fw_setenv() { prohibited; }; fw_printenv() { prohibited; }
reboot() { prohibited; }; umount() { prohibited; }; nand_do_upgrade() { prohibited; }
default_do_upgrade() { printf '%s\n' 'generic-default-upgrade-mock'; }
. "$PLATFORM"
BOARD=tianyisc,ty-6205m
rc=0; out=$(platform_check_image synthetic 2>&1) || rc=$?
[ "$rc" -eq 74 ]
[ "$out" = 'TY-6205M: sysupgrade disabled; use the documented RAM rescue path.' ]
# do_stage2 does not check return codes, so returning without terminating would
# let the following statements run. Assert a real exit and no further code.
rc=0; out=$( { platform_do_upgrade synthetic; echo 'unexpected continuation'; } 2>&1 ) || rc=$?
[ "$rc" -eq 1 ]
[ "$out" = 'TY-6205M: sysupgrade disabled; refusing all firmware writes.' ]
BOARD=test,unrelated
platform_check_image synthetic
[ "$(platform_do_upgrade synthetic)" = 'generic-default-upgrade-mock' ]
echo 'PASS: TY-6205M image check nonforceably disabled; stage2 exits before writes; unrelated generic path unaffected.'
