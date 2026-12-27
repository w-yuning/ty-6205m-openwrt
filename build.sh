#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Build only: never connects to, writes, or upgrades a router.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")" && pwd -P)
TAG=v25.12.6
COMMIT=64900e756efa667774214f9c6b17c113222e01f7
MODE=${1:---build}
JOBS=${JOBS:-4}
DL_JOBS=${DL_JOBS:-4}
MIN_FREE_GB=${MIN_FREE_GB:-25}
WORK=${BUILD_DIR:-"$ROOT/build-work"}
fail(){ printf 'BUILD STOP: %s\n' "$*" >&2; exit 1; }
case "$MODE" in --prepare|--build|--resume) ;; *) fail 'usage: ./build.sh [--prepare|--build|--resume]';; esac
[[ $(id -u) != 0 ]] || fail 'run OpenWrt as an ordinary user, not root'
for n in "$JOBS" "$DL_JOBS"; do [[ $n =~ ^[1-9][0-9]*$ ]] && (( n <= 12 )) || fail 'JOBS and DL_JOBS must be 1–12'; done
[[ "$MIN_FREE_GB" =~ ^[1-9][0-9]*$ ]] || fail 'MIN_FREE_GB must be a positive integer'
missing=()
for tool in git make gcc g++ bison flex gawk gettext patch unzip wget curl python3 perl rsync file pkg-config zstd xz sha256sum tar gzip; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
(( ${#missing[@]} == 0 )) || fail "missing host tools: ${missing[*]}"
mkdir -p -- "$WORK"
WORK=$(cd -- "$WORK" && pwd -P)
[[ "$WORK" != / && "$WORK" != "$HOME" && "$WORK" != "$ROOT" ]] || fail 'use a dedicated build directory'
TREE="$WORK/openwrt"
LOG="$WORK/logs"
MARK="$WORK/ty6205m-build.marker"
PATCH="$ROOT/patches/port-25.12.6.patch"
seed_hash=$(sha256sum "$ROOT/board/device.config" | cut -d' ' -f1)
patch_hash=$(sha256sum "$PATCH" | cut -d' ' -f1)
feeds_hash=$(sha256sum "$ROOT/board/feeds.conf" | cut -d' ' -f1)
OVERLAY="$ROOT/board/79_ty6205m_ubi_overlay"
overlay_hash=$(sha256sum "$OVERLAY" | cut -d' ' -f1)
marker="$COMMIT $patch_hash $seed_hash $feeds_hash $overlay_hash"
avail=$(df -Pk "$WORK" | awk 'END {print $4}')
[[ "$avail" =~ ^[0-9]+$ ]] || fail 'cannot read free disk space'
if [[ "$MODE" != --resume || ! -f "$MARK" ]]; then
  (( avail >= MIN_FREE_GB * 1024 * 1024 )) || fail "less than ${MIN_FREE_GB} GiB free; choose an isolated larger volume"
fi
mkdir -p "$LOG"
run_log(){ local name=$1; shift; "$@" 2>&1 | tee -a "$LOG/$name.log"; }
if [[ ! -e "$TREE" ]]; then
  [[ "$MODE" != --resume ]] || fail 'no existing tree to resume; run --build first'
  [[ ! -e "$MARK" ]] || fail 'stale marker with no tree; choose a new work directory'
  # Official GitHub mirror of OpenWrt. The exact release commit is verified after cloning.
  run_log source git clone --depth 1 --branch "$TAG" https://github.com/openwrt/openwrt.git "$TREE"
  [[ $(git -C "$TREE" rev-parse HEAD) == "$COMMIT" ]] || fail 'source commit differs from pinned release'
  [[ -z $(git -C "$TREE" status --porcelain) ]] || fail 'fresh checkout not clean'
  git -C "$TREE" apply --check "$PATCH"
  git -C "$TREE" apply "$PATCH"
  mkdir -p "$TREE/files/lib/preinit"
  install -m 644 "$OVERLAY" "$TREE/files/lib/preinit/79_ty6205m_ubi_overlay"
  printf '%s\n' "$marker" > "$MARK"
else
  [[ -f "$MARK" && $(cat "$MARK") == "$marker" ]] || fail 'refusing existing unowned or differently configured tree'
  [[ $(git -C "$TREE" rev-parse HEAD) == "$COMMIT" ]] || fail 'resume checkout commit changed'
  git -C "$TREE" apply --reverse --check "$PATCH" || fail 'port patch differs from recorded candidate'
  [[ -f "$TREE/files/lib/preinit/79_ty6205m_ubi_overlay" && $(sha256sum "$TREE/files/lib/preinit/79_ty6205m_ubi_overlay" | cut -d' ' -f1) == "$overlay_hash" ]] || fail 'preinit hook differs from recorded candidate'
fi
cd "$TREE"
cp "$ROOT/board/feeds.conf" feeds.conf
if [[ ! -f "$WORK/feeds.ready" ]]; then
  run_log feeds-update ./scripts/feeds update -a
  # The minimal device selects only packages in the base tree.
  # Installing every optional feed adds an unrelated upstream Kconfig cycle.
  printf 'pinned-index-only\n' > "$WORK/feeds.ready"
elif [[ $(cat "$WORK/feeds.ready") != pinned-index-only ]]; then
  fail 'legacy feed-install state; use a fresh work directory'
fi
while read -r method name source; do
  [[ "$method" == src-git ]] || continue
  pin=${source##*^}
  [[ "$pin" =~ ^[0-9a-f]{40}$ ]] || fail "unpinned feed $name"
  [[ $(git -C "feeds/$name" rev-parse HEAD) == "$pin" ]] || fail "feed commit differs: $name"
done < "$ROOT/board/feeds.conf"
cp "$ROOT/board/device.config" .config
run_log defconfig make defconfig
grep -Fxq 'CONFIG_TARGET_ramips_mt7621_DEVICE_tianyisc_ty-6205m=y' .config || fail 'target was not selected'
grep -Fxq 'CONFIG_TARGET_ROOTFS_SQUASHFS=y' .config || fail 'squashfs selection missing'
# Keep the effective OpenWrt config (no personal package overlay or credentials).
cp .config "$WORK/effective.config"
sha256sum "$WORK/effective.config" > "$LOG/effective.config.sha256"
if [[ "$MODE" == --prepare ]]; then
  printf 'Prepared pinned source/config: %s\n' "$TREE"
  exit 0
fi
run_log download make -j"$DL_JOBS" download
run_log compile nice -n 12 make -j"$JOBS" V=s
python3 "$ROOT/tools/verify-firmware.py" "$TREE/bin/targets/ramips/mt7621" | tee "$LOG/artifact-check.txt"
python3 "$ROOT/tools/verify-overlay-image.py" "$TREE/bin/targets/ramips/mt7621" "$OVERLAY" "$TREE/staging_dir/host/bin/unsquashfs4" | tee "$LOG/overlay-image-check.txt"
printf 'Build complete; inspect local outputs under %s\n' "$TREE/bin/targets/ramips/mt7621"
