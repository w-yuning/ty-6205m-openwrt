# TY-6205M OpenWrt

天邑 TY-6205M 的非官方 OpenWrt 25.12.6 设备适配，提供设备树（DTS）、NAND 分区及镜像定义、固件构建脚本和独立 RAM 救援工具。

**项目状态：实验性源码适配。** 同型号有 OpenWrt 实机运行记录；独立测试镜像通过隔离虚拟 NAND 的完整安装、冷启动和 UBIFS 持久化验证。本仓库当前源码尚未完成整机固件构建验收，实体首次安装和系统内升级均不受支持。

## 支持设备

| 项目 | 已知参数 |
| --- | --- |
| 型号 | 天邑 TY-6205M |
| SoC | MediaTek MT7621 |
| 内存 / 闪存 | 256 MiB RAM / 128 MiB NAND |
| 样机原厂固件 | V1.0-202308210312 |
| 样机引导器 | U-Boot 2018.09 |
| OpenWrt 目标 | 25.12.6 / ramips/mt7621 |

目标固件采用[七分区 NAND 布局](PORT.md#nand-分区)，与原厂双槽布局不同。其他硬件批次尚未验证。

**首次运行请使用隔离网络。默认 WAN 和 LAN 端口同属一个 LAN 桥，不应直接连接外网。**

## 快速开始

### 构建环境

建议使用 x86_64 GNU/Linux、Python 3.9+ 和普通用户。普通固件至少预留 25 GiB 磁盘空间，RAM 救援另需至少 6 GiB；源码及构建路径不要包含空格或非 ASCII 字符。

Debian / Ubuntu 可安装以下常用依赖，完整列表参见 [OpenWrt 构建环境文档](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem)：

```sh
sudo apt update
sudo apt install build-essential clang flex bison g++ gawk gcc-multilib g++-multilib \
  gettext git libncurses-dev libssl-dev python3 python3-setuptools rsync \
  swig unzip zlib1g-dev file wget curl patch perl pkg-config zstd xz-utils \
  bzip2 subversion openssh-client openssl binutils
```

### 默认精简版（SSH 管理）

```sh
git clone https://github.com/w-yuning/ty-6205m-openwrt.git
cd ty-6205m-openwrt
JOBS=4 ./build.sh
```

脚本下载固定版本的 OpenWrt 和 feeds，应用设备补丁、编译并检查输出镜像。成功时显示 `Build complete`；失败时查看 `build-work/logs/`。构建只在电脑上运行，无需连接路由器。

默认固件不包含 LuCI Web 管理界面。

### 可选 Web 管理版（LuCI）

需要浏览器管理界面时，建议先尝试轻量版 `luci-light`，在单独的构建目录中自定义固件。在仓库根目录执行：

```sh
PROJECT="$PWD"
BUILD_DIR="$PROJECT/build-work/luci" ./build.sh --prepare
cd "$PROJECT/build-work/luci/openwrt"
./scripts/feeds install -p luci luci-light
make menuconfig
```

在 menuconfig 中保留 TY-6205M 目标及 SquashFS，进入 `LuCI → 1. Collections`，将 `luci-light` 选为内置组件（`<*>`，不要选为模块），保存配置。继续在该 OpenWrt 源码目录构建；每一条命令都必须成功。

```sh
make defconfig
grep -Fx 'CONFIG_PACKAGE_luci-light=y' .config
make -j4 download
make -j4 V=s
python3 "$PROJECT/tools/verify-firmware.py" bin/targets/ramips/mt7621
python3 "$PROJECT/tools/verify-overlay-image.py" bin/targets/ramips/mt7621 \
  "$PROJECT/board/79_ty6205m_ubi_overlay" staging_dir/host/bin/unsquashfs4
```

LuCI 组合的镜像尺寸、启动和登录尚未验收。rootfs 必须不超过 10 MiB；任一检查失败即停止，不要将产物用于实机。Web 界面仅用于可信 LAN，应首先设置管理员密码。自动脚本会恢复默认配置，因此不要用 `./build.sh --resume` 续编 LuCI 版，应保留自定义配置并通过手动 make 续编。

### 构建产物

精简版位于 `build-work/openwrt/bin/targets/ramips/mt7621/`，LuCI 版位于 `build-work/luci/openwrt/bin/targets/ramips/mt7621/`。

| 文件后缀 | 用途 |
| --- | --- |
| `tianyisc_ty-6205m-squashfs-factory.bin` | 4 MiB kernel + 10 MiB rootfs 的组合镜像 |
| `tianyisc_ty-6205m-squashfs-sysupgrade.bin` | OpenWrt 升级格式镜像，仅供离线结构检查，不能在系统内升级 |
| `sha256sums` | 输出文件校验值 |

### 构建选项

| 命令 | 作用 |
| --- | --- |
| `./build.sh --prepare` | 只准备源码、补丁及配置 |
| `./build.sh --resume` | 继续已中断的默认构建 |
| `BUILD_DIR=/path/to/work JOBS=8 ./build.sh` | 指定独立构建目录及并行数 |

设备补丁、配置或挂接脚本变化时使用新的构建目录，以免与原续编记录冲突。若 fakeroot 环境报 APK owner preservation 或 `chown: Invalid argument`，可尝试 `FAKEROOTDONTTRYCHOWN=1 JOBS=4 ./build.sh --resume`。

## 从原厂系统开始

第一次接触设备时，先按 [安装指南第 1 步](RECOVERY.md#1-连接电脑观察引导器请求不需要镜像) 观察 U-Boot 的 TFTP 请求，不需要先构建镜像或取得原厂系统维护权限。

观察到网络启动请求后，按 [RAM 救援镜像构建指南](rescue/README.md)生成独立 initramfs FIT。TFTP 请求的 `factory.bin` 必须是独立 RAM FIT，而非普通 squashfs-factory 镜像。

[安装与 U-Boot/TFTP 救援指南](RECOVERY.md)包含非写入的实体救援准备、设备兼容性检查，以及 RAM 救援后的 [虚拟 NAND 安装与持久化步骤](RECOVERY.md#ram-救援后的安装仅隔离虚拟-nand)。实体首次分区转换、写入及恢复尚未验收，不能直接在实体设备执行虚拟实验命令。

## 更多资料

- [设备适配与分区](PORT.md)
- [安装与 U-Boot/TFTP 救援](RECOVERY.md)
- [RAM 救援镜像构建](rescue/README.md)
- [构建与验证记录、尚未支持的功能](BUILD-RESULT.md)

## 许可与来源

新增脚本、配置和测试采用 GPL-2.0-only，见 [LICENSE](LICENSE)。OpenWrt 设备适配补丁包含上游上下文及修改，保留原有许可；设备树保留 GPL-2.0-or-later OR MIT（[MIT 许可文本](LICENSES/MIT.txt)）。固定上游版本与来源见 [设备适配](PORT.md#上游源码)。
