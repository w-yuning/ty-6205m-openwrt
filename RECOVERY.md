# 安装与 U-Boot/TFTP 救援

首次拿到原厂设备时，**先观察引导器有没有 TFTP 读请求，不需要先编译镜像，也不需要原厂 SSH/Telnet。** 之后才构建并尝试 RAM 救援。下文介绍完整路径：观察网络启动、构建及登录 RAM 救援、兼容性检查、虚拟 NAND 系统安装和持久化验证。

第 1–5 步只涉及非写入救援及检查。第 6–9 步是在隔离、可丢弃的 QEMU 虚拟 NAND 中实际验证的安装路径，不可在实体路由器上执行；实体首刷、坏块处理及完整回退尚未验收。

## 安装前检查与回退

- 首先从机身标签和原厂 Web 的普通版本信息确认型号与固件版本；样机原厂固件为 `V1.0-202308210312`（`r3533-d0bf257c46`）。参考 [已测试样机](PORT.md#硬件与设备树) 的信息。原厂设备无需为尝试正常 TFTP 而提前读取 bootloader 散列或获得系统维护 shell。实际硬件和分区检查在 RAM 救援连接后进行。原厂双槽与目标七分区不同，不能依赖原厂第二槽作为安装后的回退机制。
- 在任何实际 NAND 写入之前，使用经过验证的备份方法保留本机完整原厂固件及 bootloader、config、product、factory 等数据；在另一台设备或离线介质保存并校验备份。不可用其他设备的校准分区代替本机；若无法建立完整的可恢复备份，应停止。
- 非写入的网络启动用于确认是否存在独立恢复入口；任何安装写入必须在可靠恢复入口及与本机匹配的恢复资料均确认之后。使用测试设备和稳定电源，不要操作现役路由器。

## U-Boot / TFTP 网络启动

该版本的原厂引导器具备工厂网络启动模式：U-Boot 是 TFTP 客户端，电脑是 TFTP 服务器（默认 UDP 69），主机提供的镜像被加载到 RAM。

**请勿将普通 squashfs-factory.bin 当作 RAM 救援镜像。** 虚拟测试中普通镜像可被下载并启动内核，但随后 kernel panic，NAND 未发生写入。

已记录的原厂引导行为如下，其他版本与触发条件尚未验证：

| 项目 | 记录值 |
| --- | --- |
| 参考引导器 | U-Boot 2018.09（[样机校验值](PORT.md#硬件与设备树)） |
| 路由器网口 | WAN（直连电脑，有线隔离网络） |
| TFTP 服务器地址 | `192.168.1.100` |
| 引导器客户端地址 | `192.168.1.118` |
| 请求文件名 | `factory.bin` |

### 1. 连接电脑，观察引导器请求（不需要镜像）

用网线连接电脑与路由器 WAN 口，将电脑直连网卡设为静态 IPv4 `192.168.1.100/24`，无需网关。暂不启动 TFTP 文件服务器，不提供任何镜像。

在电脑上观察独立网卡的 TFTP 请求。例如，Debian/Ubuntu 可安装 tcpdump，并用 `ip -br link` 确认直连网卡名称，将下方 `YOUR_PC_INTERFACE` 替换为实际名称：

```sh
sudo apt install tcpdump
sudo tcpdump -ni YOUR_PC_INTERFACE -vv 'udp dst port 69'
```

在监听期间给路由器正常上电或按设备支持的正常方式重启，观察是否有来自 `192.168.1.118`、发往 `192.168.1.100` 的 `RRQ factory.bin`（TFTP 读请求）。既有样机的历史恢复记录中，上电或复位时 TFTP 可响应则优先网络启动，否则从 NAND 启动；未经操作的实体原厂设备尚未做独立首次启动对照。

未观察到请求就不要提供镜像。即使观察到了请求，也只证明引导器发出了读取请求，不代表救援 Linux 的网口映射或 NAND 安装已验证。

### 2. 准备镜像与 TFTP 目录

准备进一步尝试临时 RAM 启动时，在电脑上按 [快速开始](README.md#快速开始) 构建普通固件，再按 [构建救援镜像](rescue/README.md#构建) 生成 `build-work/rescue/rescue.fit`。原厂引导器的 TFTP 网口与 RAM 系统中的 Linux 接口名是两回事；若后者无法确认，可以留在第 1 步，不必构建救援 FIT。亦可将虚拟测试参数作为隔离网络中的未验收 RAM 启动试探，但不得将其当作已验证的实体接口配置。

不要将临时 TFTP 服务暴露在校园网、家庭共享网络或公网。

在 Debian/Ubuntu 上安装 `tftpd-hpa`（例如 `sudo apt install tftpd-hpa`），建立只存放本次救援 FIT 的独立目录：

```sh
sudo install -d -m 0755 /srv/ty6205m-tftp
sudo install -m 0444 build-work/rescue/rescue.fit /srv/ty6205m-tftp/factory.bin
sha256sum build-work/rescue/rescue.fit /srv/ty6205m-tftp/factory.bin
```

确认两项校验值一致。这里的 `factory.bin` 只是引导器约定的请求文件名，指专用 RAM FIT，**不是**普通 squashfs-factory 镜像。

### 3. 启动文件服务器

若已有 TFTP 服务占用端口，应先停止该临时测试所不需要的服务；不要在不清楚用途时停止现有服务。使用独立网口地址和只读目录以前台方式启动：

```sh
sudo in.tftpd --ipv4 --foreground --verbose \
  --address 192.168.1.100:69 --user nobody --secure /srv/ty6205m-tftp
```

另开终端检查服务（不需要接触路由器）：

```sh
CHECK_DIR=$(mktemp -d)
curl --noproxy '*' --tftp-no-options --max-time 30 \
  tftp://192.168.1.100/factory.bin -o "$CHECK_DIR/received.bin"
sha256sum "$CHECK_DIR/received.bin" /srv/ty6205m-tftp/factory.bin
```

两者 SHA-256 应一致。检查后删除临时下载文件。这仅验证电脑端的 TFTP 文件服务。命令参数参见 [in.tftpd(8)](https://manpages.debian.org/trixie/tftpd-hpa/in.tftpd.8.en.html)。

### 4. 尝试 RAM 启动

保持 TFTP 服务运行，再给路由器正常上电或重启，观察文件请求和完整下载。TFTP 完成只代表文件传输结束，不代表 Linux 已启动。

传输完成后，救援 SSH 用户名为 `root`，端口为 TCP 22，监听构建时指定的救援 IPv4。在电脑端用对应私钥连接（将私钥路径和救援 IP 替换为实际值，私钥始终留在电脑上，镜像构建只输入公钥）：

```sh
ssh -p 22 -i "$HOME/.ssh/YOUR_PRIVATE_KEY" -o IdentitiesOnly=yes root@YOUR_RESCUE_IPV4
```

若缺少请求、传输不完整或不能成功连接预期的救援 SSH，停止 TFTP 服务后恢复正常启动，不要继续。即使使用虚拟测试参数探测成功，也只能进行下方只读核对，不能当作实体安装已验收。

### 5. RAM 救援内的兼容性核对（只读）

以下检查在独立 RAM 救援 SSH 中执行，不需要原厂管理系统提供维护 shell：

```sh
cat /proc/device-tree/model
echo
cat /proc/mtd
```

确认型号和救援内核呈现的七分区与 [目标 NAND 布局](PORT.md#nand-分区) 一致；设备树本身是救援镜像提供的描述，不能单靠这两项证明真实硬件一致。

仅当 `/proc/mtd` 表明 `mtd0` 确为 512 KiB 的 bootloader 分区时，再核对 NAND 实际几何及参考引导器校验值：

```sh
for field in size erasesize writesize oobsize; do
    printf '%s=' "$field"
    cat "/sys/class/mtd/mtd0/$field"
done
sha256sum /dev/mtd0
```

样机的 mtd0 大小为 524288 B，erase size 131072 B、write size 2048 B、OOB size 64 B。该分区大小不等于整片 NAND 容量。

另外读取救援内核的启动日志，核对实际闪存探测：

```sh
dmesg | grep -iE 'nand|mt7621-nfc'
```

样机通过 MT7621 NAND 控制器（`mt7621-nand` / `mediatek,mt7621-nfc`）实际识别 128 MiB、8-bit SLC NAND。应根据内核实际探测结果确认控制器、容量和几何；不能把设备树指定的七分区尺寸合计视作真实容量探测。bootloader 参考 SHA-256 及硬件信息见 [已测试样机](PORT.md#硬件与设备树)。

若型号、实际 NAND 探测结果、分区尺寸或引导器散列不匹配，或者缺少任何必要的独立证据，应停止，不能进行安装写入；其他生产批次可能不同，但尚未验证。

成功进入 RAM 后，设备仍未安装 OpenWrt。**若不继续隔离虚拟 NAND 实验（包括此处检查过的实体设备），按 Ctrl+C 停止前台 TFTP 服务，确认服务停止，再按设备适用的正常方式重启。** 以下步骤只能由已确认是可丢弃的隔离 QEMU 实例继续。

## RAM 救援后的安装（仅隔离虚拟 NAND）

**此节的命令和设备号只适用于可丢弃的 QEMU 虚拟 NAND，不是实体刷机命令。** 实验使用 QEMU 10.1.0 的 MT7621 模型、独立模型修订、本机隔离网络及原厂布局虚拟 NAND；这些环境和原厂快照不随源码提供。开始时确认虚拟实例身份、纯 RAM 根文件系统和七分区完全吻合（kernel 为 mtd4、rootfs 为 mtd5、data 为 mtd6）；不要连接实体设备或共享网络。

### 6. 准备普通镜像及安装工具

普通 factory 镜像固定为 14 MiB，前 4 MiB 是 kernel，后 10 MiB 是 rootfs，不是直接用于 TFTP 的 RAM FIT。电脑上可先进行离线拆分：

```sh
# 电脑端，在仓库根目录；将 FACTORY 指向通过检查的普通固件
set -e
IMAGE_DIR=build-work/openwrt/bin/targets/ramips/mt7621
python3 tools/verify-firmware.py "$IMAGE_DIR"
FACTORY=$(find "$IMAGE_DIR" -maxdepth 1 -name '*tianyisc_ty-6205m*factory.bin')
test "$(stat -c %s "$FACTORY")" = 14680064
dd if="$FACTORY" of=kernel.bin bs=1048576 count=4
dd if="$FACTORY" of=rootfs.bin bs=1048576 skip=4 count=10
test "$(stat -c %s kernel.bin)" = 4194304
test "$(stat -c %s rootfs.bin)" = 10485760
sha256sum "$FACTORY" kernel.bin rootfs.bin
# 拼接后的散列必须与原始 14 MiB 镜像相同
cat kernel.bin rootfs.bin | sha256sum
```

此步骤只能在检查器成功后继续；对每个本次构建的新产物重新计算散列，不要拿独立测试镜像的散列替代。

公开 RAM FIT 只有基础 BusyBox、Dropbear 及其运行库，**没有安装器或 MTD/UBI 专用工具**。实验另行准备了来自相同 MIPS 目标构建的程序和库。自行准备时使用 OpenWrt 构建树中以下两个包输出目录：

- `bin/targets/ramips/mt7621/packages/` 及 `bin/packages/mipsel_24kc/`：从匹配的目标软件包取得 `mtd`、`libubox`；`ubi-utils` 提供 `ubiformat`、`ubiattach`、`ubimkvol`、`ubinfo`、`ubiupdatevol`。
- `mkfs.ubifs` 不在固定版本 `ubi-utils` 安装包中，若默认配置没有该目标程序，需要从同一 MIPS 目标构建产物或对应 target 安装目录取得，不可误用电脑端的 x86 host 工具。

使用 `readelf -h` 核对 ELF 32 位小端 MIPS、`readelf -d` 检查动态库依赖（包括递归依赖），同时记录 SHA-256。不要混用其他架构、不同版本的 ABI 或来源不明的程序。缺少任一工具或依赖就不能继续；目前没有公开工具自动打包脚本。

第一次写入用到 `mtd`、`libubox.so.20260213`。实验不是通过原厂系统的 SSH，而是通过已经登录的 RAM 救援 SSH 向虚拟 guest 的 RAM 临时目录传输。例如，在实验的隔离网络命名空间内，通过本地回环端口转发到虚拟 guest 的 SSH。以下变量使用本次实验配置，不是实体路由器地址：

```sh
# 电脑端的隔离虚拟实验；KEY 为该实验公私钥中的客户端私钥
# 先确认虚拟 SSH 登录成功及主机密钥，再传入同架构程序和镜像
VHOST=127.0.0.1
VPORT=22222 # 例：隔离 QEMU 使用的本地转发端口
KEY="$HOME/.ssh/YOUR_VIRTUAL_TEST_KEY"
ssh -p "$VPORT" -i "$KEY" root@"$VHOST" 'test ! -e /tmp/lab-install && mkdir -m 700 /tmp/lab-install'
for f in mtd libubox.so.20260213 kernel.bin rootfs.bin; do
    ssh -p "$VPORT" -i "$KEY" root@"$VHOST" \
        "umask 077; /bin/busybox cat > /tmp/lab-install/$f" < "$f" || break
done
```

逐项比对 guest 中 `/bin/busybox sha256sum /tmp/lab-install/*` 与电脑端所得值，核对全部四个文件都存在且内容一致后再继续。

### 7. 写入系统分区并回读

以下运行位置是虚拟 guest 的 RAM 救援 shell，绝不能在电脑或实体设备 shell 执行。参考实验的实际操作：

```sh
set -e
cd /tmp/lab-install
# 仅当核实纯 RAM 启动、虚拟 NAND 身份和完整七分区后执行
[ "$(cat /sys/class/mtd/mtd4/name)" = kernel ]
[ "$(cat /sys/class/mtd/mtd4/size)" = 4194304 ]
[ "$(cat /sys/class/mtd/mtd5/name)" = rootfs ]
[ "$(cat /sys/class/mtd/mtd5/size)" = 10485760 ]
chmod 700 mtd
[ -r /lib/libgcc_s.so.1 ] && [ -r /lib/libc.so ]
export LD_LIBRARY_PATH=/tmp/lab-install
./mtd write kernel.bin kernel
./mtd write rootfs.bin rootfs
sync
```

两个写入都必须成功。**电脑端**通过已建立的虚拟 SSH 会话取得完整分区回读，核对长度及 SHA-256：

```sh
ssh -p "$VPORT" -i "$KEY" root@"$VHOST" '/bin/busybox dd if=/dev/mtd4 bs=131072 count=32' > readback-kernel.bin
ssh -p "$VPORT" -i "$KEY" root@"$VHOST" '/bin/busybox dd if=/dev/mtd5 bs=131072 count=80' > readback-rootfs.bin
test "$(stat -c %s readback-kernel.bin)" = 4194304
test "$(stat -c %s readback-rootfs.bin)" = 10485760
sha256sum kernel.bin readback-kernel.bin rootfs.bin readback-rootfs.bin
```

仅在每条命令成功、原始及回读文件逐对散列相同后关闭 TFTP，并冷启动同一虚拟 NAND。实验冷启动通过，此时尚不能保证配置持久化。

### 8. 初始化 data 分区及持久化

重新通过 TFTP 进入同一虚拟 NAND 的 RAM 救援环境，再按第 6 步的方法将 `ubiformat`、`ubiattach`、`ubimkvol`、`ubinfo`、`mkfs.ubifs`、`ubiupdatevol`、`mtd` 及其所需库传入 `/tmp/lab-persist`、核对散列并赋予程序执行权限。实验额外携带的库为 libfts.so.0、libpcre2-8.so.0、libselinux.so.1、libubox.so.20260213、libuuid.so.1；不同构建必须按实际依赖核对。

在虚拟 guest RAM shell 重新核实纯 RAM、分区映射，确认 data 是 117964800 B、128 KiB 擦除块、2048 B 写页且没有被挂接。以下为初始化前的只读检查：

```sh
cat /sys/class/mtd/mtd6/name
cat /sys/class/mtd/mtd6/size
cat /sys/class/mtd/mtd6/erasesize
cat /sys/class/mtd/mtd6/writesize
cat /proc/mounts
for f in /sys/class/ubi/ubi*/mtd_num; do
    [ -r "$f" ] && cat "$f"
done
```

必须确认 mtd6 的四项分别为 `data`、`117964800`、`131072`、`2048`，并且没有挂接 data 或以它为后端的 UBI。实验随后用标准工具初始化（会清空该虚拟 data 区，原厂第二槽与此区域重叠）：

```sh
# 仅虚拟 guest RAM shell
set -e
cd /tmp/lab-persist
export LD_LIBRARY_PATH=/tmp/lab-persist
chmod 700 mtd ubiformat ubiattach ubimkvol ubinfo mkfs.ubifs ubiupdatevol
[ "$(cat /sys/class/mtd/mtd6/name)" = data ]
[ "$(cat /sys/class/mtd/mtd6/size)" = 117964800 ]
[ "$(cat /sys/class/mtd/mtd6/erasesize)" = 131072 ]
[ "$(cat /sys/class/mtd/mtd6/writesize)" = 2048 ]
./ubiformat /dev/mtd6 -y
./ubiattach /dev/ubi_ctrl -m 6
# 必须核对 ubi0 属于 mtd6，且没有已有 volume
[ "$(cat /sys/class/ubi/ubi0/mtd_num)" = 6 ]
[ ! -e /sys/class/ubi/ubi0_0 ]
cat /sys/class/ubi/ubi0/avail_eraseblocks
./ubimkvol /dev/ubi0 -N rootfs_data -m
./ubinfo -a
```

核对唯一 volume 是 `ubi0_0`、名称 `rootfs_data`、类型 dynamic，并读取实际 UBI 几何：

```sh
MIN_IO=$(cat /sys/class/ubi/ubi0/min_io_size)
LEB=$(cat /sys/class/ubi/ubi0_0/usable_eb_size)
COUNT=$(cat /sys/class/ubi/ubi0_0/reserved_ebs)
mkdir -m 700 /tmp/lab-empty /tmp/lab-mount
printf 'virtual-only-test\n' > /tmp/lab-empty/persistence-proof.txt
./mkfs.ubifs -r /tmp/lab-empty -m "$MIN_IO" -e "$LEB" -c "$COUNT" -o /tmp/lab-persist.ubifs
./ubiupdatevol /dev/ubi0_0 /tmp/lab-persist.ubifs
mount -t ubifs -o ro ubi0:rootfs_data /tmp/lab-mount
cat /tmp/lab-mount/persistence-proof.txt
umount /tmp/lab-mount
```

实际实验读到 2048 B I/O 单位、126976 B LEB、876 个可用 LEB（约 106 MiB）；这些值来自虚拟 NAND，不能硬编码为实机结果。

[挂接脚本](board/79_ty6205m_ubi_overlay) 只挂接已初始化的 UBI，不会代替上面的初始化，也不会自动创建标记。在实验电脑端还制作了 kernel 的独立副本，在距 kernel 分区起点 4,128,768 B 的保留页起始处加入 `TAIL1\n` 六个字节。首先确认 FIT 实际结束早于该页、原标记位置为零填充，并验证副本长度不变、FIT 全部字节不变、只有这六字节变化。以下电脑端代码只修改一个独立文件副本，演示同样的标记位置检查：

```sh
python3 - <<'PY'
from pathlib import Path
import struct
p = Path("kernel.bin").read_bytes()
magic, fit_bytes = struct.unpack(">II", p[:8])
offset = 4128768
assert len(p) == 4194304 and magic == 0xd00dfeed
assert 0 < fit_bytes <= offset
assert p[offset:offset + 6] == bytes(6)
q = p[:offset] + b"TAIL1\n" + p[offset + 6:]
assert len(q) == len(p) and q[:fit_bytes] == p[:fit_bytes]
assert sum(a != b for a, b in zip(p, q)) == 6
with Path("kernel-marked.bin").open("xb") as f:
    f.write(q)
PY
sha256sum kernel-marked.bin
```

实验把副本 `kernel-marked.bin` 按第 6 步方式送入虚拟 guest 的 `/tmp/lab-persist`，再次逐项确认 SHA-256、目标程序及 libubox/libc/libgcc 依赖和 kernel 分区几何。虚拟 guest：

```sh
cd /tmp/lab-persist
export LD_LIBRARY_PATH=/tmp/lab-persist
chmod 700 mtd
/bin/busybox sha256sum kernel-marked.bin
./mtd write kernel-marked.bin kernel
sync
```

按第 7 步从电脑回读完整 mtd4（4 MiB），只与本次 `kernel-marked.bin` 的 SHA-256 比较。保存一致的校验结果后冷启。测试镜像的 FIT 实际长度为 3,452,956 B；其他镜像不能依赖这个长度，若无法确认标记位置安全，停止。

### 9. 验证实际启动与数据保留

退出救援，关闭 TFTP，虚拟 NAND 冷启。安装成功不仅要看系统进程，还要检查持久化：

```sh
# 新安装的普通虚拟 OpenWrt 系统
set -e
cat /proc/mtd
cat /proc/mounts
# 以下校验失败则停止：确认两个挂载点的类型与读写状态
awk '$2=="/overlay" && $3=="ubifs" && $4 ~ /^rw(,|$)/ {a=1} $2=="/" && $3=="overlay" && $4 ~ /^rw(,|$)/ {b=1} END {exit !(a&&b)}' /proc/mounts
printf 'virtual boot persistence check\n' > /etc/persistence-check.txt
sha256sum /etc/persistence-check.txt
sync
```

以上为可自行替换的示例文件内容，并非既有实验文件。冷启同一虚拟 NAND，再次检查挂载和文件 SHA-256。真实实验中普通系统另行创建的 45 字节测试文件冷启动后散列完全一致；保护分区未被修改。预先写入 UBIFS 的试验文件仅用于证明初始化后的只读挂载，不作为普通系统持久化验收。

实体安装前仍需解决真实 NAND OOB/ECC、坏块、首次分区转换及回退等问题。具体实测结果与未验收项见 [构建与验证](BUILD-RESULT.md#虚拟设备完整链路)。

## 已运行 OpenWrt

在已正常运行 OpenWrt 的设备上，使用现有授权管理账号及 SSH 公钥。在进一步操作之前：

- 核对 [设备标识及 NAND 分区](PORT.md#nand-分区)。
- 保存本机配置、校准数据和必要恢复资料。
- 确认可用的独立恢复路径。不要在现役设备上试验未知镜像。

本项目不支持普通 CLI/LuCI 系统内升级（包括强制模式）；源码中的拒绝机制不会修改设备上已安装的旧固件。独立 RAM 救援不受此限制。

[构建与验证](BUILD-RESULT.md)包含历史实机恢复、系统内升级、虚拟完整安装及持久化的验证范围。
