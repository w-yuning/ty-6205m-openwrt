# RAM 救援镜像

在 TY-6205M 的适配内核中加入独立 initramfs 和 Dropbear SSH 服务，生成 FIT 镜像，用于不依赖 NAND 根文件系统的 RAM 启动环境。仅接受构建时提供的 SSH 公钥，不包含默认密码或客户端私钥，不自动挂载或擦写 NAND。镜像仅包含基础 BusyBox 和 Dropbear，不含 NAND/UBI 专用写入工具或安装器。

当普通系统无法启动但引导器仍正常，或者需要临时 Linux/SSH 环境检查设备时，可使用它。普通系统正常且无需维护时，不必构建救援镜像。RAM 状态重启后消失，不能自动修复闪存；引导器自身损坏时，本工具无法保证恢复。

## 构建

在仓库根目录运行，先按 [快速开始](../README.md#快速开始) 完成默认精简版固件构建，并预留至少 6 GiB 额外磁盘空间。

```sh
BASE="$PWD/build-work/openwrt"
OUT="$PWD/build-work/rescue"
mkdir -m 700 -p "$OUT"
```

指定自己的 SSH 公钥、救援 Linux 中对应直连网口的接口名和 IPv4 地址（使用符合隔离网络的私有地址）。接口名不是电脑上的网卡名，也不是原厂 Web 中的端口名称。仅提供公钥文件，不要提供私钥。

如果还没有 SSH 密钥，可在仓库外（例如 `~/.ssh/`）使用 `ssh-keygen -t ed25519` 生成，选择新的文件名避免覆盖现有密钥。私钥应保留在仓库外，仅将对应的 `.pub` 路径填入 `PUBLIC_KEY`。

隔离虚拟测试使用 `eth1`、`192.168.1.119/24`；电脑直连静态 IPv4 为 `192.168.1.100/24`。实体设备的救援接口尚未验证。无法确认接口时，可直接参照 [网络请求观察](../RECOVERY.md#1-连接电脑观察引导器请求不需要镜像)，无需预先构建 FIT。

如果需要进一步试探临时 RAM 启动，可将上述虚拟测试参数作为隔离网络中的未验收候选值，仅用于不写入 NAND 的测试。未能连接预期 SSH 时必须停止，不能将猜测的接口参数当作已验证的实体配置。下方变量填写所选的公钥文件、救援接口及 IPv4 地址。

```sh
PUBLIC_KEY="$HOME/.ssh/id_ed25519.pub"
IFACE=YOUR_ISOLATED_IFACE
ADDRESS=YOUR_PRIVATE_IPV4_CIDR

python3 rescue/make-cpio.py \
  --target-root "$BASE/build_dir/target-mipsel_24kc_musl/root-ramips" \
  --gcc "$BASE/staging_dir/toolchain-mipsel_24kc_gcc-14.3.0_musl/bin/mipsel-openwrt-linux-musl-gcc" \
  --public-key "$PUBLIC_KEY" \
  --interface "$IFACE" --address "$ADDRESS" \
  --output "$OUT/rescue.cpio"

JOBS=4 RESCUE_WORKDIR="$OUT/kbuild" \
  ./rescue/build-fit.sh "$BASE" "$OUT/rescue.cpio" "$OUT/rescue.fit"
```

构建路径不要包含空格或非 ASCII 字符；输出 FIT 及 Kbuild 工作目录必须尚不存在。再次构建时使用新的输出目录。脚本复制内核源码并独立编译，不修改原普通固件。

## 输出

`build-work/rescue/rescue.fit` 为独立 RAM 启动镜像。构建过程中自动验证 FIT 内部散列、DTB、内核配置及嵌入的 initramfs。

普通 factory 镜像与 RAM FIT 格式用途不同，请勿互换。原厂引导器网络启动的文件请求名、网口及服务器地址见 [U-Boot / TFTP 网络启动](../RECOVERY.md#u-boot--tftp-网络启动)。独立测试镜像已通过虚拟 TFTP 启动与公钥 SSH 验证；实机接口、实体首次启动触发和当前源码的救援构建仍待验收。进入 RAM 后若要了解安装所需工具、分区写入、UBI 初始化及冷启动验证，请继续阅读 [虚拟 NAND 安装与持久化步骤](../RECOVERY.md#ram-救援后的安装仅隔离虚拟-nand)。额外写入工具不内置；实验结果及适用范围见 [构建与验证](../BUILD-RESULT.md#虚拟设备完整链路)。
