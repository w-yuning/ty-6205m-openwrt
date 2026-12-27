# 设备适配

## 硬件与设备树

- 设备标识：`tianyisc,ty-6205m`
- 已确认的原厂版本：`V1.0-202308210312`（OpenWrt 派生系统，Linux 4.4.198）。原厂采用双槽布局，与本项目的七分区固件布局不同。
- SoC：MediaTek MT7621；256 MiB DDR3；128 MiB NAND
- 已测试引导器：U-Boot 2018.09；样机 512 KiB bootloader 分区 SHA-256：
  `2368738d24781f1e317a7a7efbd0d4e21e650fd39549a901c62644d03b69b50c`。仅供 RAM 救援后兼容性核对，不含设备专属 config/product/factory 数据，不保证其他批次一致。
- 目标：`ramips/mt7621`，OpenWrt 25.12.6 / Linux 6.12.112

## NAND 分区

现有样机由 Linux `mt7621-nand`（`mediatek,mt7621-nfc`）驱动识别出 Toshiba SLC NAND，128 MiB、8-bit、擦除块 128 KiB、写页 2048 B、OOB 64 B。厂商公开规格将闪存标为 SPI NAND；未拆机核对封装，兼容性请以实际设备及内核识别信息为准。

| 名称 | 起点 | 长度 | 只读 |
| --- | --- | --- | --- |
| bootloader | 0x0000000 | 512 KiB | 是 |
| config | 0x0080000 | 256 KiB | 否 |
| product | 0x00c0000 | 256 KiB | 是 |
| factory | 0x0100000 | 512 KiB | 是 |
| kernel | 0x0180000 | 4 MiB | 否 |
| rootfs | 0x0580000 | 10 MiB | 否 |
| data | 0x0f80000 | 112.5 MiB | 否 |

### 原厂双槽布局

`V1.0-202308210312` 的两份原厂 FIT 中设备树定义一致，除相同的前四个分区外，还定义了：

| 名称 | 起点 | 长度 |
| --- | --- | --- |
| firmware / firmware1（同区域） | 0x00180000 | 32 MiB |
| firmware2 | 0x02180000 | 32 MiB |
| Plugin | 0x04180000 | 1 MiB |

这是原厂设备树中的固定分区定义，运行时可能另有自动拆分或别名，并不是刷写步骤。目标七分区布局与原厂双槽完全不同；旧备用槽与 data 区重叠，不能将其作为目标系统的回退槽。不要跨设备复制 factory 校准分区。

已运行 OpenWrt 25.12.6 的样机采用上述七分区和 SquashFS、UBI/UBIFS overlay。其 bootloader 与原厂备份逐字节一致；其他批次的引导配置及触发条件尚未验证。

## 网络和固件格式

默认 WAN 和四个 LAN 接口同属 LAN 桥。首次运行必须使用隔离网络，再按需要配置 WAN/LAN 边界。无线和 MAC 地址配置尚未在发布源码构建的固件上实机验证。

内核使用 LZMA FIT；factory 镜像固定为 14 MiB，rootfs 从 4 MiB 偏移开始；sysupgrade 采用 OpenWrt tar 格式。构建脚本检查镜像尺寸、板型及组件边界；RAM 救援 FIT 另含内部 CRC32/SHA-1 检查。sysupgrade 格式镜像仅用于离线结构检查，不是受支持的升级包，适配补丁在镜像校验与最终升级阶段按设备标识拒绝普通系统内升级。验证详情见 [系统内升级验证](BUILD-RESULT.md#系统内升级验证与支持范围)。

## UBI 持久化

`board/79_ty6205m_ubi_overlay` 在板型、NAND 分区几何、kernel 末尾 TAIL1 标记及 data 分区已有 UBI 头均匹配时，尝试挂接 `rootfs_data`，交由 OpenWrt 启动流程处理。

脚本不负责创建、格式化 UBI 或写入 TAIL1 标记；挂接本身可能更新闪存元数据。kernel 重写可能清除 TAIL1，实体首次初始化、升级后持久化及空 data 区尚未验收。初始化方法见[虚拟安装步骤](RECOVERY.md#8-初始化-data-分区及持久化)，虚拟冷启动持久化与升级对照见[验证报告](BUILD-RESULT.md#虚拟设备完整链路)。

## 上游源码

- OpenWrt 源码固定到 [v25.12.6（64900e756efa667774214f9c6b17c113222e01f7）](https://github.com/openwrt/openwrt/commit/64900e756efa667774214f9c6b17c113222e01f7)，五个 feeds 固定版本来自 [官方 feeds.buildinfo](https://downloads.openwrt.org/releases/25.12.6/targets/ramips/mt7621/feeds.buildinfo)，记录在 `board/feeds.conf`。上游 [COPYING](https://github.com/openwrt/openwrt/blob/v25.12.6/COPYING) 指定 GPL-2.0-only，部分文件另有许可。本仓库仅分发设备补丁和新增构建源码，由构建脚本下载上游依赖。

## 适配源码入口

- `patches/port-25.12.6.patch`：设备树、镜像定义、板级网络及升级适配。其内核配置修改位于 MT7621 子目标共享配置中；本仓库构建脚本仅选择 TY-6205M，不应直接将整个补丁用于其他机型或视作已经满足上游提交要求。
- `board/`：设备配置、feeds 和启动挂接脚本。
- `tools/`：镜像检查与离线测试。
- `rescue/`：独立 RAM FIT 构建工具。
