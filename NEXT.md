# NEXT — 从“固件能跑”到“菜单出现”

> 交接文档。回家后只需要告诉我一件事：**uefi-psyche 构建树的路径**（见 §3）。
> 其余命令都已验证过，可直接照抄。

状态时间点：`b26c306`（2026-11-25）

---

## 1. 现在走到哪了

**Stage 1–5 全部在真机验证通过，Stage 6 进行中。**

| 阶段 | 状态 | 证据 |
|---|---|---|
| 1. UEFI | ✅ | `boot_b` 刷入后 SEC/PEI/DXE 全部运行，面板出 Silicium 横幅 |
| 2. UniXNU 菜单 | ✅ | 固件卷由 `scripts/make-firmware.py` 从 `uefi-sheng` 构建，菜单可见 |
| 3. Payload | ✅ | payload 走 **vendor_boot** ramdisk 交付（见 §11） |
| 4. DarwinBoot | ✅ | 校验 kernel/ADT 后退出 boot services（绿条） |
| 5. 内核 | ✅ | MMU、平台专家、IOKit、Apple 平台 kext、**BSD 初始化**都过了 |
| 6. 根卷 | ✅ | APFS 挂载、SystemOS union、`exec /sbin/launchd` 全部跑通；userdata 三窗口（OS/SystemOS/Data）+ 稀疏 Data 覆盖层（§12.54–12.55） |
| 7. 用户态 | 🟡 | 大批守护进程 exec（`keybagd`/`amfid`/`runningboardd`/`accountsd`/`routined`…），停在 `umd` 反复重建 persona 的循环（§12.57） |

内核这一段的日志现在直接在**面板上**（`console_write` 钩子，§12.11），panic 时还会把
msgbuf 尾部画出来（§12.12），不再需要靠猜。最近一次成功启动的末尾是：

```
MAC Framework successfully initialized
com.apple.filesystems.apfs load succeeded
waiting on <dict ... IOProviderClass=IOMedia ... Content=Apple_IFS ...>
```

也就是「只差一个块设备」。UFS 的寄存器/链路状态已经读出来了（§12.16），
UIC 命令需要自己初始化控制器才能执行（§12.21）；块读本身已经通了（§12.35）。

---

## 2. 这轮定下来的硬事实（别再重复踩）

### 2.1 这台 ABL 的 `fastboot boot` 是桩

- 8 种镜像形态全部回 `Booting OKAY`，但 `getvar` 在 12–13 ms 后照常应答并持续存活；
- 静置 25 秒不干扰也一样，镜像从未被执行；
- 结论：**只有刷写槽位能执行镜像**，`fastboot boot` 不要再用。

### 2.2 boot 镜像必须是 stock 格式

| 参数 | 必须值 | 说明 |
|---|---|---|
| `header_version` | **3** | v0 会被静默丢弃 |
| `kernel_compression` | **none** | gzip 流不被接受（未压缩但尺寸对不上时 ABL 回 `Load Error`） |
| `os_version` / `os_patch_level` | `11.0.0` / `2022-05`（`0x16000165`） | 从官方 `boot.img` 抄的，0 会被拒 |
| `pagesize` | 4096 | |

对应配置已写进 `uefi-min/Resources/Configs/psyche.toml`。
注意 `unixnu bootimg` **只读 `[boot_image]`**，`[boot_image_kernel]` 是给 Mu-Silicium 工具用的，
两处都写了同样的值。`append_dtb` 这个键目前没人读，DTB 总是被追加到内核尾部。

### 2.3 DTS 修过的坑

- `memory@80000000` 的 size 必须占两个 cell（`<0 0x80000000 0x2 0x00000000>`），
  否则 dtc 把 8 GiB 截断成 0 字节；
- 共享 DTSI 根节点补了 `interrupt-parent = <&intc>`，合并树现在零警告。

### 2.4 FD 里有什么、缺什么（决定 Stage 3 的形态）

内层 FV 解压后 3,432,456 B，模块清单（从 PDB 路径提取）：

```
Acpi ArmGicDxe BdsDxe CapsuleRuntimeDxe Console CpuDxe DevicePathDxe Disk
HiiDatabaseDxe MassStorage PCD PrintDxe RamManagerDxe ReportStatusCodeRouter
ResetSystemRuntimeDxe SecurityStubDxe SetupBrowserDxe SimpleFbDxe SmbiosDxe
SmBiosTableDxe StatusCodeHandler TimerDxe UFPLoader Variable WatchdogTimerDxe
```

- **没有任何 UFS / SCSI / NVMe / SDCC 驱动**（全为 0 次命中），所以固件读不到手机闪存上的分区；
- USB 栈存在（378 次命中），UFP 相关字符串有 `LaunchUFPBootApp`、
  `Failed to Locate UFP App Device Path!`、`PerformUFPBootAppTransition`；
- 屏幕停住的位置与 `Failed to Locate UFP App Device Path!` 吻合：BDS 找不到启动项。

推论：Stage 3 要么给 FD 加 UFS 驱动（要 `uefi-psyche` 树），要么走 UFP/USB 传输 payload。

### 2.5 产物指纹

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `fd/SILICIUM_UEFI.fd` | 3145728 | `51d7138fe4d93798b0ff6e2204ee46c9ec43a246598754432c628294ea2f5f16` |
| `out/.../boot/boot.img`（已刷入设备的版本） | 3158016 | `765c6367190ab1263ea909c25ac6f51d6dcd26f5fdad48cd806878262ac1f2cb` |
| `/tmp/opencode/psyche.dtb` | 5096 | `1ea3067e14ad808f9eb862f64b9d2dc58719778ba779c302cda61f889f240c17` |

---

## 3. 需要的东西（回家后只缺这个）

FD 是在 macOS 上编的，构建树位置从 PDB 路径可以确认：

```
/Users/sdl/Projects/hackios-xiaomi12x/.cache/reference/uefi-sheng-main/
├── Platforms/Xiaomi/psychePkg/          ← psyche.dsc / psyche.fdf / 平台内存表
├── Silicon/Qualcomm/KonaPkg/
└── Common/{Mu, Mu_OEM_Sample, Mu_Basecore}
```

把上面三个目录（或整个 `uefi-sheng-main`）拷到本机任意位置，例如：

```
/home/sdl/psyche-hackios/uefi-psyche/
```

然后告诉我路径。EDK2（`mu_basecore`）、XNU 源码、驱动都已经在
`UniXNU/out/feeds/` 和仓库里，不需要再拉。

---

## 4. 拿到路径后要跑的命令

打包已经脚本化，DTB 会编译到 `board.toml [bootimg] dtb` 指定的位置
（`<output>/tree/build/psyche/psyche.dtb`），所以 `unixnu bootimg` 不再需要 `--dtb`：

```sh
cd /home/sdl/psyche-hackios

# 1) 用新树编固件（把 {tree}/package 和 {tree}/drivers/DarwinBoot 打进去）
cd UniXNU
./unixnu build firmware -D ../UniXNU-psyche --uefi ../uefi-psyche

# 2) 检查 FD 体积不超过 0x300000，并确认 UniXNU.efi 在卷里
ls -l ../uefi-psyche/Build/psychePkg/*/FV/SILICIUM_UEFI.fd

# 3) 打包 boot 镜像：编 DTB + 校验 + 打包 + 打印哈希与刷机命令
cd ..
FD=../uefi-psyche/Build/psychePkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd \
  UniXNU-psyche/scripts/bootimg.sh

# 4) 刷入 B 槽并切换（脚本末尾会连哈希一起打印出来）
fastboot flash boot_b UniXNU/out/psyche/ipados-17.7.11-21H461/psyche/boot/boot.img
fastboot --set-active=b
fastboot reboot
```

`scripts/bootimg.sh` 现在做的事（已验证可复现 `765c6367…`）：

1. `dtc` 编译 `dts/psyche.dtsi`，**stderr 有任何 warning 就失败**；
2. 断言 memory 的 size 是两个 cell（防止再被截断成 0 字节）、CPU 节点是 8 个；
3. 调 `unixnu bootimg`，然后打印 dtb / boot.img 的 SHA-256 和刷机命令。

验证点：设备离开 fastboot 后屏幕应出现 **UniXNU 菜单**（不再是停在 tzapps/PIL 那几行）。

---

## 5. 设备当前状态与恢复

- 序列号 `62316bf4`，`unlocked: yes`，`critical unlocked: true`，`slot-count: 2`；
- **当前 active 槽是 b**，`boot_b` 是我们的镜像，`vbmeta_b` 是 `avbtool` 生成的 flags=3（校验关闭）；
- **A 槽分区内容未修改**（`boot_a` 仍是官方镜像）；这台机器的 Android 本身起不来
  （在我们操作之前就是如此），所以 A 槽不是可用的“回滚系统”。

从 UEFI 回到 fastboot（UEFI 没有 USB 栈，fastboot 看不到设备）：

```
长按电源 10–15 秒关机 → 音量下 + 电源
```

切回 A 槽 / 复位元数据：

```sh
fastboot --set-active=a     # 会把 retry-count 复位成 7、unbootable 置 no
```

---

## 6. 之后的阶段（对应 `docs/porting/bring-up.md`）

| 阶段 | 目标 | 状态 |
|---|---|---|
| 2. UniXNU | 菜单出现，配置被解析 | ✅ |
| 3. Payload | 读到 `unixnu.toml` 和 payload 文件 | ✅（vendor_boot ramdisk 交付） |
| 4. DarwinBoot | 校验 kernel/ADT 并退出 boot services | ✅ |
| 5. Kernel entry | XNU 打印版本、平台专家匹配 ADT | ✅（MMU / 平台专家 / IOKit / BSD 初始化） |
| 6. Storage/root | userdata 上挂 OS/SystemOS | 🟡 UFS 寄存器可读；块设备需 storage-ABI 工具链或自写初始化 |

顺带待办：

- **曲面屏遮挡**：目前只能靠面板读日志，边缘几行看不见；接串口或补 QR 日志导出会好很多；
- `fastboot boot` 是桩这件事已写进 `porting.toml` 的 firmware 区，别再按 bring-up 文档里的
  `fastboot boot` 流程走；
- UniXNU 文档/tool 不一致（`kernel_compression` 表名、`append_dtb` 无人读）值得给上游提 issue。

---

## 7. 提交记录

提交历史以 `git log --oneline` 为准，这里不再维护副本。开头的三个里程碑是：

```
58d8be5 Initial commit
e19b382 feat(psyche): boot the firmware on the device and fix the device tree
3b9eb1c docs(porting): record the device boot evidence for the firmware area
```

之后每一轮的结论都写进本文档对应小节，并在 `porting.toml` 的对应区留证据（`revision`
指向真实提交）。检查命令：

`python3 UniXNU/scripts/porting-record.py check --device ../UniXNU-psyche`
→ `psyche: 13 structured areas checked`

---

## 8. 剩余待办

> 这一节是最早的待办清单。已完成的部分见 §9–§12（payload 已交付、内核已进 BSD），
> 下面保留未完成项，新的结论都写在对应小节里。

### A. 主机侧即可，无外部依赖

- [ ] 给上游提 issue：`kernel_compression` 在 `[boot_image]` 与 `[boot_image_kernel]`
      之间不一致；`append_dtb` 无人读取；`fastboot boot` 在 vendor ABL 上是桩。
- [ ] `dttest/` 标注为历史实验：里面的 `psyche.dtsi` 是双 bank 版本，已被
      `UniXNU-psyche/dts/psyche.dtsi` 的单段 + `dram_hole` 取代，且旧编译产物有截断问题。
- [ ] 发布 `UniXNU-sm8250-common`，把 `feeds.toml` 的 `local` 换成 HTTPS + commit，
      消掉 `not reproducible: 1 local source(s)`。
- [ ] `package.yml` 工作流：需要设备仓库的 `scripts/package.sh` 和一个公开的
      `uefi-*` 固件仓库；两者都还没有，先不做。
- [ ] 发布相关：`devices.toml` 登记 `psyche`、补 `docs/devices/models/psyche.md`
      的中英双语页、加 `unixnu` GitHub topic。

### B. 需要 `uefi-psyche` 平台树

- [ ] 编出含 `UniXNUPkg` + `DarwinBoot` 的 FD，刷 `boot_b` 确认菜单出现（Stage 2）。
- [ ] 决定 payload 怎么给：当前 FD **没有 UFS 驱动**，要么给 FD 加 `UfsDxe`，
      要么走 UFP/USB 传输。
- [ ] 清掉 `porting.toml` `firmware` 区里“FD 是在外部构建的”这条 limit。

### C. 需要设备在场

- [ ] 曲面屏遮挡：接串口，或实现 QR 日志导出（`porting.toml` diagnostics 区的 next_action）。
- [ ] 每次刷写前先 `fastboot reboot bootloader`：这台 ABL 每次会话只接受一次 boot 尝试。
- [ ] 用 `.cache/firmware/dumps/ddr.img` 交叉核对双 bank 内存映射（memory 区 next_action）。

### D. 需要外部输入

- [ ] 选定 IPSW：kernelcache、trust cache、Data seed（packaging 区）。
- [ ] `UniqueChipID`（ADT 里 `unique_chip_id = "required"`，不写进仓库）。
- [ ] 恢复 `.cache/firmware/dumps/`：`xbl_a.img`（FD 窗口/内存表）、`ddr.img`、
      `a650_*` GPU 固件、`device-tree-live.dtb`。
- [ ] Linux 内核工具链：`sudo UniXNU/scripts/linux/setup-toolchain.py`，另需 `mtools`。
- [ ] QCA6390 节点/固件、codec、稳压器清单（network/audio/power 三个 planned 区）。

### E. 内核与驱动（Stage 4 之后）

- [ ] 接入 `ArmCpu`（`local-drivers/ArmCpu` 已有工作副本）、`QcomGeniSpi`、`GopFramebuffer`。
- [ ] 按 storage 区的 next_action 资格验证 `CONFIG_XNU_NATIVE_UFS` 后再打开。
- [ ] GPU：a650 GMU 固件 + Adreno 6xx 前端 ABI（gpu 区 next_action）。
- [ ] 显示：在 UEFI GOP 里覆盖所需模式，而不是移植 mdss（display 区 next_action）。

---

## 9. Stage 2 之后（2026-11-23 记录）

### 固件现在是可复现构建

```sh
UniXNU-psyche/scripts/make-firmware.py   # psychePkg -> 3 MiB DEBUG 卷
UniXNU-psyche/scripts/bootimg.sh         # DTB + v3 boot.img
fastboot flash boot_b <image> && fastboot --set-active=b && fastboot reboot
```

`make-firmware.py` 会从 `aliothPkg` 重新生成 `psychePkg`、把 `UniXNUPkg` 和
`DarwinBootPkg` 拷进树里、写 `Resources/Configs/psyche.toml`，再调
`./unixnu build firmware`。

注意：**这不是逐字节可复现的**。EDK2 会把构建时间写进 PE 头，所以只要发生重链接，
哈希就会变；比较两次构建要看模块清单（108 个文件、GUID 与大小逐个一致），不要看
sha256。同一构建树不做改动时增量构建才会得到相同字节。

### 两个必须排除的模块

| 模块 | 症状 | 处理 |
|---|---|---|
| `LimitsDxe` | 停在 `Entering in func1 of NPU TIME …ms`，没有配置它就走不下去 | 从 `DXE.inc` 注释掉 |
| `UniXNURamDiskDxe` | `Data abort: Translation fault, second level`，PC 指向该模块 | 从 DSC/FDF 注释掉，等有 initrd payload 再加回 |

### 下一步：payload

菜单出来了但没有条目，因为 FD 里没有 payload。需要：内核镜像、ADT、trust cache、
ramdisk，加上 `UniqueChipID`。`porting.toml` 的 packaging 区记着这条。

### 日志通道仍然缺

调试只能靠屏幕，而且曲面屏会切掉两侧文字。要么接串口，要么补 QR 日志导出器
（`AdvLoggerPkg` + `MsGraphicsPkg` 都在 Mu 里，但 KonaPkg 没有 Advanced Logger
生产者，需要把 `DebugLib` 映射到 `AdvancedLoggerLib`）。

---

## 10. 回家继续工作

### 还在用这台机器

什么都不用做。`uefi-psyche/`、`UniXNU/out/` 都在本地，重新验证只要：

```sh
UniXNU-psyche/scripts/make-firmware.py
UniXNU-psyche/scripts/bootimg.sh
```

### 换一台机器，从 git 重建

前置：`git`、`python3`、`make`、`gzip`、`clang`、`llvm`（要 `llvm-objcopy`/`llvm-nm`）、
`lld`、`dtc`。到 payload 阶段再加 `mtools`。注意 **不需要** Python 虚拟环境：`make-firmware.py`
现在直接调 `./unixnu build firmware`。

```sh
git clone <仓库地址> psyche-hackios && cd psyche-hackios

# 1) 固件树（约 1 GB，含子模块）
git clone --recurse-submodules --depth 1 https://github.com/UniXNU/uefi-sheng.git uefi-psyche

# 2) 解析 UniXNU 的源码依赖（要联网，拉 xnu/edk2/libplatform 等）
cd UniXNU
./unixnu defconfig psyche_defconfig -D ../UniXNU-psyche
./unixnu fetch -D ../UniXNU-psyche
cd ..

# 3) 生成 psychePkg + 编固件卷，再打包 boot.img
UniXNU-psyche/scripts/make-firmware.py
UniXNU-psyche/scripts/bootimg.sh

# 4) 设备先冷启动到 fastboot，然后刷
fastboot flash boot_b UniXNU/out/psyche/ipados-17.7.11-21H461/psyche/boot/boot.img
fastboot --set-active=b
fastboot reboot
```

`make-firmware.py` 会从 `aliothPkg` 重新生成整个 `psychePkg`，所以第 1 步 clone 完是干净的
`uefi-sheng` 也没关系。重建后的 FD 哈希会和之前不同（EDK2 时间戳），预期行为。

### 哪些东西不在 git 里

| 路径 | 内容 | 怎么恢复 |
| --- | --- | --- |
| `uefi-psyche/` | uefi-sheng 检出、生成的 `psychePkg`、构建产物 | 重新 clone，脚本负责生成包 |
| `UniXNU/out/` | feeds（xnu、edk2、libplatform…）与构建树 | `./unixnu fetch` + `./unixnu tree` |
| `UniXNU-psyche/.cache/` | 固件 dump | 从设备重新 dump，`proprietary-files.txt` 有哈希 |
| `ipsw/` | 目标 IPSW | 自行获取 |

`fd/SILICIUM_UEFI.fd`（最早的预编译卷）是**入库**的，所以即使 `uefi-psyche/` 还没准备好，
`scripts/bootimg.sh` 也能打出一份 Stage-1 镜像来验证引导链路。

### 设备当前状态

- 序列号 `62316bf4`，`current-slot: b`，`boot_b` = 用 `./unixnu build firmware` 构建、
  已在设备上验证出菜单的那一版（`boot.img` sha256 `99c81fb3…`）。
- A 槽分区内容未动；这台机器的 A 槽 Android 本来就起不来。
- 从 UEFI 回到 fastboot：长按电源 10–15 秒 → 音量下 + 电源。

---

## 11. 2026-11-23 晚：payload 进 FD 后的三个坑

环境：家里这台 Mac（x86_64）+ 192.168.1.5 的 Ubuntu 容器编内核/payload。

### 11.1 内存表被 alioth 覆盖 → `Data abort: Translation fault`

`make-firmware.py` 从 `aliothPkg` 生成 `psychePkg` 时，连 `MemoryMapLib` 一起抄了 K40 的表。
ABL 传给 UEFI 的 x0（DTB 地址）是 `0xA5DFD000`，在 K40 表里没有任何 region 覆盖
（K40 的 PIL 只到 `0x92700000`），DXE 读它就翻译错误。

修法：内存表变成**仓库里的受管文件** `UniXNU-psyche/firmware/MemoryMapLib.c`
（由 `uefiplatLA.cfg` 生成），`make-firmware.py` 在生成后覆盖回去。

### 11.2 厂商表自己重叠 2 MiB

用真表后 SEC 报：

```
"TZApps Reserved" (0x82400000) and "PIL Reserved" (0x86000000) Overlap!
```

`uefiplatLA.cfg` 里 TZApps 是 `0x82400000 + 0x03E00000`（到 `0x86200000`），
而 PIL 从 `0x86000000` 开始。把 TZApps 收成 `0x03C00000`，正好接上。

### 11.3 RamDiskDxe 发布得比菜单晚 → `no boot entry found`

驱动本身没问题，实测：

```
UNIXNURAMDISK: x0 = 0xA5DFD000 (hob size 0x8)
UNIXNURAMDISK: device tree at 0xa5dfd000, 922380 bytes
UNIXNURAMDISK: initrd 0xA9FFE000-0xAFFFFE00 rounded to 0x6000000 bytes
UNIXNURAMDISK: initrd block device 0xa9ffe000 size 0x6000BE Success
```

但加载顺序是 `UniXNU.efi` → `UniXNURamDiskDxe.efi`，App 扫盘时卷还不存在，
于是回落到内置配置。修法两处：

1. `APRIORI.inc` 里把 `UniXNURamDiskDxe` 排在 `DiskIoDxe` 之前（脚本自动插入）；
2. 驱动发布 BlockIo 后立刻 `ConnectController`，不等 BDS。

### 11.4 其他

- payload 从 192 MiB 缩到 **96 MiB**：`boot_b` 只有 192 MiB，192 MiB ramdisk + 头会
  `Volume Full`。payload 里只有 kernel(49 MB)+ADT，96 MiB 够。
- `fastboot boot` 果然是桩：只有 `flash boot_b` + `set_active b` 才真正执行。
- 设备回到 fastboot 的方法：长按电源 10–15 秒 → 音量下 + 电源。

### 11.5 换机器继续：哪些东西在仓库里

| 路径 | 说明 |
| --- | --- |
| `UniXNU/` | 上游源码 + `package/UniXNUPkg/Driver/UniXNURamDiskDxe` 的 ConnectController 改动 |
| `UniXNU-psyche/` | 板级仓库：`firmware/MemoryMapLib.c`（真内存表）、`scripts/make-firmware.py`、`scripts/bootimg.sh`、`dts/` |
| `UniXNU-sm8250-common/` | SoC DTS（宏已展开、timebase、iommu-cells） |
| `fd/SILICIUM_UEFI.fd` | 预编译卷（Stage-1 用） |

不在仓库里、需要重新生成的：`uefi-psyche/`（clone uefi-sheng）、`UniXNU/out/`
（`unixnu fetch`）、`payload.img`（Linux 上编）、IPSW。

macOS 本机还要装：`dtc`（`make NO_YAML=1 NO_PYTHON=1 dtc`）、`llvm-objcopy`
（LLVM 15）、`python3.12`（`tomllib`）。

---

## 12. 2026-11-24：payload 经 vendor_boot 交付，内核一路跑到 BSD 初始化

> 这一节从「payload 交付」一直记到「UFS 探针」，小节按时间顺序排列：
> §12.1–12.6 payload 与内核早期、§12.7–12.10 kalloc 与 AppleARMCPU、§12.11–12.12 面板日志、
> §12.13–12.14 BSD 初始化与 UFS 集成、§12.15–12.21 UFS 寄存器与 UIC。

### 结论

菜单里出现 `xnu`，选中后 **DarwinBoot 退出 boot services** 并画绿条，entry probe 补上
**蓝条（MMU 关时的内核入口）** 和 **品红条（MMU 开启前）**，然后停住，没有 panic 文字。

### 这台 ABL 的 payload 交付方式

**它把 vendor_boot 的 ramdisk 作为 `/chosen/initrd` 交给固件，从不传 boot 镜像自己的
ramdisk。** 我们最初把 payload 放进 `boot.img`，驱动读到的内存开头是 `1f8b0800`（gzip），
不是 FAT。

正确做法（已验证）：

1. 从 OTA 包里取原厂 `vendor_boot.img`（`miui_PSYCHEGlobal_OS1.0.9.0.TLDMIXM.zip` 的
   `payload.bin`，用 `payload_dumper --images vendor_boot,boot,vbmeta,dtbo` 解出）
2. 原厂是 **header v3**（ramdisk 2238 字节、DTB 1613832 字节、很长的 vendor cmdline）；
   `unixnu vendor_boot` 只支持 v4，所以用 `mkbootimg` 按 v3 重建：
   `--vendor_ramdisk <payload.img> --dtb <原厂 DTB> --vendor_cmdline "<原厂 cmdline>"`，
   地址沿用 `kernel 0x8000 / ramdisk 0x1000000 / tags 0x100 / dtb 0x1f00000`
3. 用 `avbtool add_hash_footer --partition_size 0x6000000 --algorithm NONE` 补 footer，
   否则 ABL 不接受该槽（v4 重建就是在这里被拒的）
4. payload 缩到 **64 MiB**（`board.toml [payload] size_mib`），96 MiB 会超出 vendor_boot 分区
5. `fastboot flash vendor_boot_b` + `fastboot flash boot_b` + `set_active b`

### 两个被记下来的坑

- `mcopy -m` 会在 staging 的 mtime 是 FAT 纪元（1980-01-01）时**静默跳过子目录里的大文件**，
  导致 payload 卷里只有 `unixnu.toml`、没有 `kernel.macho`，`xnu` 条目因路径不存在被丢弃。
- 平台 `PcdDebugPrintErrorLevel` 是 `0x80000000`（只有 ERROR），`DEBUG_INFO` 全被过滤；
  `UniXNULog` 现在同时写 ConOut，日志才可见。

### 下一步

用 `[payload] entry_probe_reset_delay = 6` 判定 MMU 是否真的开启（延迟后主动复位，
重启说明过了 MMU）；然后是早期内核启动检查点（平台专家、ADT、CPU/中断）。
再往后需要 trust cache 和 Data seed 才能谈到 userland。

### 12.1 MMU 之后的进度（同日续）

用 `entry_probe_reset_delay = 6` 验证：三色条之后约 **6 秒**设备自己复位
（PSCI），说明内核完成了 **MMU 使能**，探针的 stage 3 执行到了。

换成只带 panic screen（不带复位）再启动：三色条之后**没有 panic 文字**，内核挂住。
所以问题已经从“入口/MMU”推进到“MMU 开启后的早期启动”，而这一段目前**没有任何可读输出**。

### 下一步的两条路

1. **串口**：手机 USB-C 的 SBU 脚可以引出 UART（需要专用线），内核参数里已有 `serial=3`
2. **持久化内核日志**（sheng 的做法）：`log=1` 时内核把日志写进 UFS 预留区，
   再用 reader 导出。文档见 `docs/porting/log-capture.md#persistent-logs`；
   需要内核侧的 writer 补丁和一块预留日志区域

两条都比前面的调试成本高，建议先把当前状态定下来，选一条再推进。

---

## 13. 持久化内核日志（方案）

> 2026-11-24 更新：**面板上的内核日志已经可用**（§12.11，`console_write` 钩子 + 帧缓冲终端），
> 而且 panic 时会把 msgbuf 尾部画出来（§12.12）。所以「看不到内核日志」这一条已经解决；
> 本节剩下的目标是**跨重启**保留日志（崩溃后重新起机还能读），仍然没有做。

目标：内核把日志写进 UFS 预留区，下次启动后从一个 reader 环境取出来解码。
这是 sheng 的做法（`BootLog.c` + NativeUfs 的 log window + `read-sheng-log.py`）。

### 依赖顺序（重要）

| 环节 | 现状 |
| --- | --- |
| 内核跑到 `NativeUfs` 初始化 | ❌ 当前卡在 MMU 之后的早期启动 |
| 预留区（userdata 末尾 32 MiB） | ❌ 未定义 |
| writer（`package/BootLog.c`） | ❌ 未移植 |
| reader（能 adb 的 recovery 或 Linux reader） | ❌ 无（A 槽 Android 起不来） |

所以**这项工作的收益从“内核能驱动 UFS 之后”才开始**；当前的挂起它抓不到。

### 实施步骤（按依赖排序）

1. **先解决当前挂起**：扩展 entry probe 的二分（`--reset-after SYMBOL --in FUNCTION`）。
   现状：探针的 `kernel_symbols()` 返回的地址与这个内核的段布局不匹配
   （`... is not in a file-backed segment of this kernel`），需要先修
   `scripts/patch-xnu-entry-probe.py` 的段映射，或改用 objdump 手工定位调用点。
2. **预留区**：`userdata` 末尾 32 MiB。写进
   - DTS `reserved-memory`（供内核识别）
   - `UniXNU-psyche/firmware/MemoryMapLib.c`（固件不把它当普通内存）
   - `board.toml` 记录 offset/size，供 writer 与 reader 共用同一份边界
3. **writer**：移植 sheng 的 `package/BootLog.c`，先只写消息缓冲 + 轮次头，
   板级探针（wireless/touch/audio 之类）用 weak stand-in 顶掉（参考 asteroids 的
   `BootLogStandins.c`）。打开 `CONFIG_XNU_NATIVE_UFS` 前先按 storage 区的要求资格验证。
4. **reader**：两条路
   - 极简 Linux reader 镜像（UFS + USB CDC ACM），刷 `boot_b` 启动后把预留区
     `dd` 出来（Linux 侧 UFS 驱动是现成的，不依赖 XNU）
   - 或做一个能 adb 的 recovery
5. **解码**：把 sheng 的 `scripts/read-sheng-log.py` 适配到本板的 header，
   先落地 `--decode`，再加自动取回。

### 建议

第 1 步必须先行——否则即使 writer 就位，也看不到挂起之前发生了什么。
第 3/4 步可以并行准备（Linux reader 不依赖 XNU 的存储栈）。

### 12.2 二分结果（2026-11-24 晚）

用探针的 `--reset-after SYMBOL --in FUNCTION`（复位=到了，挂住=没到）逐步定位，
每个结论一次刷机验证：

| 探针 | 结果 | 结论 |
| --- | --- | --- |
| stage 3（MMU 刚开启） | 6 秒后复位 | MMU 使能完成 |
| `reset-after _arm_vm_init`（in `_arm_init`） | 6 秒后复位 | `arm_vm_init` **正常返回**，页表/MMU 段没问题 |
| `reset-before _machine_startup` #1 | 不复位 | 没有到达平台专家入口 |
| `reset-before _PE_init_platform` #2（`arm_vm_init` 之后那次） | 不复位 | 没有到达它 |

所以挂起发生在 `_arm_vm_init` 返回之后、第二次 `_PE_init_platform` 之前的这 20 条调用里：

```
_patch_low_glo → _PE_consistent_debug_inherit → _serial_init
→ _kernel_startup_initialize_upto → _kprintf → _PE_parse_boot_argn
→ _serial_set_on_demand → _kern_feature_override → _switch_to_serial_console
→ _PE_create_console → _PE_init_printf → _cpu_machine_idle_init → _PE_init_platform
```

补充观察：

- 去掉 `serial=3`（只留 `-v`）后现象不变，所以不是“选错串口”，但 `_serial_init` 本身仍会执行
- 试过在 `_kernel_startup_initialize_upto` 处 reset-before，出现“选 xnu 后约 1 秒重启、没到三色条”的异常，
  与其它点行为不一致，**该点结论需要重验**（怀疑该补丁点不干净）
- `panic_screen` 与复位探针共用同一段 padding，二者只能开一个

下一步建议：从 `_serial_init`（reset-before）继续二分，它是最可疑的一步——这台机器没有引出 UART。

### 12.3 挂起点：`PE_init_printf` → `vcattach`

继续二分（`--reset-before` 是**立即**复位，命中即重启，无延迟）：

| 探针 | 结果 | 结论 |
| --- | --- | --- |
| `reset-before _serial_init` | 立即重启 | 到达 |
| `reset-before _kernel_startup_initialize_upto` | 立即重启 | 到达 |
| `reset-before _PE_create_console` | 立即重启 | 到达 |
| `reset-before _cpu_machine_idle_init` | 不复位 | **没到达** |

`_PE_create_console` 与 `_cpu_machine_idle_init` 之间只有一条调用：**`_PE_init_printf`**。
源码里它只做一件事：

```c
PE_init_printf(boolean_t vm_initialized) {
    if (!vm_initialized) PE_putc = console_write_char;
    else                 vcattach();     // 虚拟控制台初始化
}
```

所以挂起在 **`vcattach()`**——内核在早期建立控制台（串口或 framebuffer）时卡住。

已排除的两个假设：

- 内核参数 `serial=3` 去掉后现象不变
- vendor cmdline 里的 `console=ttyMSM0` 去掉后现象不变（内核命令行其实只来自 payload 的 `args`）

下一步可选（按成本排序）：

1. 不带 `-v` 启动一次（`kernel_args = []`），看 `vcattach` 是否走不同分支
2. 用探针在 `vcattach` 内部再二分（需要它的符号；内核里有 `_vcattach`）
3. 直接跳过 `vcattach`（补丁改成 `PE_init_printf` 立即返回），先让内核继续跑，用探针看后续阶段

### 12.4 挂起点：`_ml_io_map_wcomb`（framebuffer 映射）

补丁 `skip-vcattach.patch` 生效后（源码里 `vcattach()` 已注释），挂起没有移动，说明
`PE_init_printf` 不是原因；继续向内二分：

| 探针 | 结果 | 结论 |
| --- | --- | --- |
| `reset-before _PE_create_console` | 立即重启 | 进入了该函数 |
| `reset-before _printf`（in `_PE_create_console`） | 不复位 | 没到 `_printf` |

`PE_create_console` 内部顺序是：

```
_ml_io_map_wcomb(framebuffer, size)   ← 停在这里
_printf(...)
___bzero(...)
```

所以内核**在把 DarwinBoot 交给它的 framebuffer 映射成写合并内存时挂住**。

下一步建议（按成本）：

1. 抓下屏幕上的 `DARWINBOOT:` 行，核对 framebuffer base/width/height/stride 是否合理
   （DarwinBoot 会打印这些；之前只记了 EL/SCTLR/ID 寄存器那几行）
2. 对照 ADT/DT 里 `video` 相关的值，确认物理范围在内存表里是可访问的
3. 临时让 DarwinBoot 不传 framebuffer（`PE_state.video = NULL`），跳过这次映射，
   看内核能否继续——代价是暂时没有屏幕输出

### 12.5 根因：BCM2837 的固定 panic 日志地址

定位到 `PE_create_console` 内部后，源码给出答案：

- arm64 基线是按 **BCM2837（树莓派）** 的机器配置编的，其头文件写着
  `PLATFORM_PANIC_LOG_PADDR 0x3c0fc000`（树莓派外设地址）、`SIZE 16384`
- `check_for_panic_log()` 于是调用 `ml_io_map_wcomb(0x3c0fc000, 16 KiB)`
- 这块 SoC 的 DRAM 从 `0x80000000` 开始，`0x3c0fc000` 不是 RAM → 映射时挂住

仓库里已有 `patches/xnu/native-dt-panic-region.patch`，把这段改成可配置：
定义了 `XNU_DT_PANIC_REGION=1` 就走 Device Tree 的 `pram` 节点；本板 DT 没有
`pram`，于是直接 early return，不再映射那个地址。

**验证**：用 `scripts/make-kernel.sh`（内部导出 `XNU_DT_PANIC_REGION=1`）重编内核后，
探针在 `_cpu_machine_idle_init` 之前立刻复位 —— 越过 `PE_create_console` 了。

以后所有内核构建都必须走 `scripts/make-kernel.sh`，否则会退回树莓派地址。

### 12.6 内核控制台通了，进入 kalloc 断言

撤掉 `skip-vcattach.patch`（它是基于误判加的：真正的挂起在 `vcattach` 之前），
改用 `scripts/make-kernel.sh`（`XNU_DT_PANIC_REGION=1`）重编内核后：

- 三色条之后**出现了内核输出**，说明 `vcattach()`/控制台本身是好的
- 内核停在：

```
kalloc.c:1779 Assertion failed: n_zones_sig + n_zones_type + 1 <= 32
pages=0x...e9c4 free=0x...e8c4
```

含义：`kalloc_type` 的每个 size class 最多 32 个 zone，本内核的类型/签名数量超了。
候选原因（按可能性）：

1. `--skip-prelink` 的纯源码内核 + 我们选的全部组件（ArmCpu / ArmDTPlatform /
   SoftwareAES / corecrypto / libpthread / mockfs）类型数偏多
2. 4K 基线补丁与这版 XNU 的 kalloc 预算不匹配

下一步建议：

- 先做一个**最小组件集**的内核（只留 ArmDTPlatform + ArmCpu）验证是否是数量问题
- 若确认，再逐项加回，找出越界的那一项
- 也可以看 `kalloc.c:1717-1730` 的统计口径，确认是哪一类签名超限

### 12.7 kalloc 预算与 IOKit 崩溃（需要 IPSW）

诊断补丁把数字逼了出来（`printf` 在内核早期不可用，改用 `panic`）：

```
kalloc-type: class 2 size 48 sig 16 type 17
```

48 字节类需要 16 个签名 zone + 17 个类型 zone，合计 33，比上限 32 多 1 个。
板级补丁 `kalloc-zone-budget-64.patch` 把该类上限放到 64 后，这个断言不再触发。

越过 kalloc 后，内核跑到 IOKit 初始化并崩溃：

```
Kernel data abort, pc 0xfffffff00788583c, far 0xfffffff006ae52e0
pc: OSMetaClass::postModLoad()+0x288
链: kernel_bootstrap_thread → PE_init_iokit → InitIOKit → OSlibkernInit → OSMetaClass::postModLoad
```

`postModLoad` 在遍历 prelink 的 kext 元数据，而这次内核是用 `--skip-prelink` 编的
（没有 kernelcache，也就没有 prelink 信息），所以那一块数据不存在。

**结论：下一阶段必须有 Apple IPSW 的 kernelcache**，然后：

```sh
./unixnu build kernel -D ../UniXNU-psyche            # 不加 --skip-prelink
```

`scripts/make-kernel.sh` 里现在写死了 `--skip-prelink`，到时候要加一个开关。
之前编译需要 IPSW 里的 kernelcache、trust cache 和 Data seed，这条正式成为阻塞项。

### 12.8 prelink 之后：AppleARMCPU 拒绝 CPU 配置

拿到 IPSW（iPadOS 17.7.11 / 21H461，`iPad7,1`、`j120ap`、`0x8011`）后：

```sh
./unixnu ipsw fetch --ipsw <ipsw>          # KernelCache / DeviceTree / StaticTrustCache
IPSW=<ipsw> scripts/make-kernel.sh               # prelink，带上 Apple kext
./unixnu build payload --ipsw <ipsw> --unique-chip-id 035b956a
```

prelink 内核越过了 `OSMetaClass::postModLoad`（IOKit 初始化），进入平台 kext，然后停在：

```
"CPU configuration in device tree is invalid" @AppleARMCPU.c:111
```

试过的两件事（都没解决）：

1. 加 `smp-eight-cpus.patch`（`MAX_CPUS 4 → 8`）——仍是同一条断言
2. 加 `smp-two-clusters.patch`（`MAX_CPU_CLUSTERS 1 → 2`）+ DTS 给 cpu0-3 标
   `unixnu,cluster-type = "E"`、cpu4-7 标 `"P"`（ADT 里已有 8 个 `cluster-type`）——仍是同一条断言

已知事实：

- 内核缓存里有 `cluster-type`（2 处）、`cpu-id`（4 处）、`timebase-frequency`（1 处）
- 我们的 ADT `/cpus` 每个 CPU 有：`reg`、`state`、`device_type`、`compatible`、
  `timebase-frequency`、`cluster-type`；**没有 `cpu-id`**
- `ArmDTPlatform` 只是把 ADT 的 `/cpus` 原样发布，不补字段

下一步建议：从 kernelcache 里定位这条字符串的引用（ADRP/ADD xref），反汇编
`AppleARMCPU` 的校验分支，确认它到底比对哪些属性/数量；再决定是补 ADT 字段
（例如 `cpu-id`）还是改拓扑。

### 12.9 AppleARMCPU 的校验条件（已反出字符串，待逐条对照）

从 prelink 后的 `kernel.macho` 里翻出同一函数附近的字符串，`_validateConfiguration()` 检查：

```
/cpus 必须存在
max-cpus                长度必须是 4 字节
Max CPU count is zero
Actual CPU count (%d) greater than max (%d)
CPU doesn't use AIC IPI's but function-ipi_dispatch defined
CPU doesn't use AIC IPI's but function-ipi_dispatch_other defined
cpu-id                  每个 CPU，长度必须是 4 字节
Length for CPU ordinal %d '%s' property is %d should be 0x%lx
```

已做：`devicetree.py` 现在给 `/cpus` 写 4 字节 `max-cpus`，给每个 CPU 写 4 字节
`cpu-id`（ADT 里已确认 9 处）。仍然报同一条 `CPU configuration in device tree is invalid`。

观察：panic 之前那些 `***` 详细原因会被 panic 输出顶出 24 行控制台，色条也会盖住顶部，
所以看不到具体是哪一项；关掉 entry probe 又没有 panic 文本了。

下一步（二选一）：

1. 反汇编 `AppleARMCPU::_validateConfiguration()`，把分支和属性逐条对上
   （字符串 "bool AppleARMCPU::_validateConfiguration()" 就在
   `kernel.macho` 的 `0x1167f7f` 附近）
2. 对照一个已跑通的端口（alioth）发布的 DT：它的 `/cpus` 里 `max-cpus`、`cpu-id`、
   `cluster-type` 的具体取值都是什么

### 12.10 AppleARMCPU 的必需字段与 BRK 检查点

把 prelink 后的 `kernel.macho` 里 `AppleARMCPU::_validateConfiguration()` 反完之后，
它的检查项是明确的（`0xfffffff004986ac4` 起，错误串在 `__PRELINK_TEXT` 0x4289f3c 一带）：

| 检查 | 说明 |
| --- | --- |
| `/cpus` 存在 | 否则 `fromPath failed to find /cpus` |
| `/cpus/max_cpus` | **下划线**；缺省可容忍，存在时必须是 4 字节且非 0 |
| 实际 CPU 数 ≤ max_cpus | 超过则报错 |
| 每个 CPU 的 `cpu-id` 或 `reg` | 4 字节；`cpu-id` 优先，取不到才回退 `reg` |
| 每个 CPU 的 `interrupts` | **必需**，12 字节；`interrupts[2] == interrupts[0] + 1` |
| `function-ipi_dispatch` / `_other` | 与上面的 IPI 号对应（`no-aic-ipi-required` 缺失时会被 start 检查） |

`devicetree.py` 现在写 `max_cpus`、每个 CPU 的 `cpu-id` 和 `interrupts = <0x40+n, n, 0x41+n>`。
补上之后 `CPU configuration in device tree is invalid` 这条断言**不再出现**，屏幕只剩
绿/蓝/品红三条色条（= 没有任何 panic），说明内核已经越过 AppleARMCPU 的校验，停在后面某处。

为了定位停点，`scripts/patch-kernel-brk.py` 往链接好的内核里写 `brk #imm`：内核 BRK 会
panic 成 `Break 0x%04X instruction exception from kernel`，panic 屏幕能打印，于是
`imm` 就指出了最后一个到达的检查点。本轮检查点（`AppleARMCPU::start`，0x4986480 起）：

```
0x49866e8 brk #0xE001   _validateConfiguration 返回真
0x4986724 brk #0xE002   分配 CPU 电源对象 + vtable+1504 调用返回 0
0x498676c brk #0xE003   vtable+864/+1488 完成
0x4986838 brk #0xE004   function-cpu_idle 读完
0x49868e0 brk #0xE005   function-* 全部读完
0x49869d4 brk #0xE006   start 末尾
0x4986a20 brk #0xE007   start 返回 1 的路径
```

### 12.11 面板内核日志

这个口子上没有串口，显示驱动也还没起来，内核的 `printf` 输出原本等于丢弃——只能看到
panic 屏幕画出来的那一屏，所以 AppleARMCPU 的 `***` 诊断行一直看不到。

板级补丁 `patches/xnu/panel-kernel-log.patch` 在 `osfmk/console/serial_console.c` 里加了一个
帧缓冲字符终端：用 `vinfo`（`PE_init_platform` 从 `/chosen` 的视频信息填好，`v_baseaddr`
是加载器交接的帧缓冲内核映射）、`Font.h` 的 96 个 5x12 字形，SCALE=2，写满自动上滚。

补充（2026-11-25）：控制台在**第一次输出前清屏**。之前不清屏，新内核少打几行时
屏幕上还留着上一次启动的文字，我们因此误判过两轮（以为新内核在跑旧代码）。清屏是
逐行 32 位写（device 内存不能用 memset），启动时一次性完成。

两个关键点：

- `printf` 走的是 `console_printbuf_putc` → `console_write(str, len)`（行缓冲），**不经过**
  `console_write_char`；钩子必须挂在 `console_write` 入口，而且在 `disableConsoleOutput`
  判断之前（图形启动时控制台输出被这个标志关掉）。
- `at s1e1r` 的可读性检查和 panic 屏幕里给字符串用的是同一套，它还要求
  `(par >> 60) != 0`，也就是拒绝 device 内存——帧缓冲正好是 device/WC 映射，会被这个条件
  挡掉。这里只判断 `!(par & 1)`（成功翻译即可）。

### 12.12 日志尾部转储与 per-CPU IPI 步长

`psyche_log_dump()`（`panel-kernel-log.patch`，内核文本里，无 padding 限制）从 `msgbufp`
倒着按「完整行」取最后几十行画在 panic 信息下面；panic 屏幕通过绝对地址调用它
（`-DLOGDUMP=...`，符号 `_psyche_log_dump`）。这样每次 panic 都能看到断前那段 `***`。

第一次拿到的原因：

```
*** boot appleARMCPU::validateConfiguration():
Expected ipi_dispatch 66 for CPU 1 actual 65
```

对照 `_validateConfiguration` 末尾的一致性循环（0x49871c4 起）：它把 CPU0 的
`interrupts[0]` 当基址，期望 CPU i 的 IPI 号是 `base + 2*i`（每核两个连续号），
所以我们原来 `base + i` 的写法在 CPU 1 就被否了。`devicetree.py` 改成

```
interrupts[0] = 0x40 + 2*ordinal      interrupts[2] = interrupts[0] + 1
function-ipi_dispatch       的尾部 u32 = interrupts[0]
function-ipi_dispatch_other 的尾部 u32 = interrupts[2]
```

另外记一笔：帧缓冲是 device 内存，`memset`/`memmove` 会走 `dc zva` 触发
"Unaligned kernel data abort"，控制台滚动必须用 4 字节 volatile 写。

### 12.13 内核进入 BSD，等待根设备

IPI 号改成步长 2 之后，AppleARMCPU 校验通过，内核一路走到 BSD 初始化：

```
MAC Framework successfully initialized
com.apple.filesystems.apfs load succeeded          (apfs 2236.140.6)
waiting on <dict ... IOProviderClass=IOMedia ... Apple_IFS ...>
```

最后一行是内核在等根设备：APFS 需要一个 IOMedia（块设备）作为根。也就是进入 Stage 6
（存储 / 根卷）。日志里同时能看到这几类“缺件”，都是预期内的：

- `AppleImage4: magazine[...]: failed to read nonce slot data` —— 没有 trust cache / nonce
- `AppleARMSFRManifest: Failed to open reg-entry /chosen/secure-boot-hashes` —— /chosen 没这些节点
- `IONVRAMCHIPHandler: No _nvramController` + `serializeVariables failed` —— 没有 NVRAM 控制器
- `debug_log_init: Error!! gPanicBase is still not initialized` —— 没有 pram 预留区（已知）

下一步是给内核一个块设备：`NativeUfs`（UFS 控制器，porting.toml 的 storage 区已记下
0x1d84000 / ICE 0x1d90000 / PHY 0x1d87000，且无 SMMU 附加），再让 apfs 认到 Data 卷。
`board.toml` 的 `[components] include` 目前还没有 `NativeUfs`。

### 12.14 UFS 集成：能编译能链接，但驱动还没匹配上

按 docs/porting/ufs.md 和 alioth（同为 SM8250、同一 OS profile）的配置接入
`ShengUfs`：

- `board.toml`：`[components] include` 加 `ShengUfs`；显式写出 `[kernel] archives`
  （它会替换 arm64 的默认列表，所以 corecrypto / ArmDTPlatform / ArmCpu / SoftwareAES /
  software-aes-bindings / mockfs / libpthread 都要列上，再加 `component:ShengUfs`）
- `psyche_defconfig`：`CONFIG_XNU_NATIVE_UFS=y`
- `[payload] kernel_args = ["native-ufs-probe=10"]`（只读：host bring-up、LUN 0 GPT、
  userdata、块 0）

结果：**内核编译、链接、prelink 全部通过**，上机日志与上一版完全一样——说明驱动根本没
attach。原因在源码里：

- 第一个 personality 只匹配 `/cpus` 之外那个 compatible 含 `qcom,qcom,sm8550-ufshc` 的节点，
  而我们的 ADT 根本没有 UFS 节点（DTS 里 `status = "disabled"`，生成器只导出带
  `unixnu,adt-name` 的节点）
- `start()` 只接受 `IOPlatformExpertDevice` 作为 provider，也就是要走
  `IOMatchCategory = NativeUfsRoot` 那个 personality，本快照里还没有安装

另外这个快照没有 `scripts/build-storage-bindings.py`（别的板子用它给 IOBlockStorageDevice /
IOMedia 原始符号做绑定），不过不写它也能链接通过。

下一步：把 UFS 节点导出进 ADT（`unixnu,adt-name`、reg、interrupts、clocks、PHY），再决定用
`qcom,kona-ufshc` 兼容串匹配还是补 `NativeUfsRoot` 匹配类，让 `native-ufs-probe=10` 能跑起来。

### 12.15 UFS：本快照的链接墙（暂缓）

把 `CONFIG_XNU_NATIVE_UFS=y` 真正喂给构建（注意：要跑 `./unixnu defconfig psyche_defconfig`
让 `out/<device>/<os>/<config>/.config` 更新，只改 `configs/psyche_defconfig` 不生效），
链接就停在：

```
Undefined symbols for architecture arm64:
  __ZN20IOBlockStorageDevice10gMetaClassE ...        (11 个 IOBlockStorageDevice 符号)
  "_boot_progress_poll"
  "_verified_root_key", "_verified_root_policies", "_verified_root_policy_count"
  "_vr_open", "_vr_open_header", "_vr_verify_block", "_vr_xnu_crypto"
```

也就是缺三样：

1. **storage bindings** —— `scripts/build-storage-bindings.py`（alioth 用它把
   `IOBlockStorageDevice`/`IOMedia` 的原始符号绑到绝对地址），本快照没有这个脚本
2. **VerifiedRoot kit** —— `_vr_*` / `_verified_root_*`
3. **BootProgress** —— `_boot_progress_poll`（本快照也没有 BootProgress 组件）

这正是 `docs/.vitepress/device-records/cmi.toml` 里记录过的同一个墙（cmi 也是一台 SM8250）。

已恢复为可启动配置（`CONFIG_XNU_NATIVE_UFS` 关闭、`kernel_args = []`），但保留了两件以后
有用的东西：`dts/psyche.dtsi` 里启用的 UFS 节点（`unixnu,adt-name = "ufsmemhc"`、
`qcom,qcom,qcom,sm8550-ufshc` compatible、删掉 `interrupts`）和 porting.toml storage 区的结论。

### 12.16 UFS 寄存器探针：控制器仍在固件初始化的状态

板级补丁 `patches/xnu/ufs-register-probe.patch` 在 `bsd_init()` 开头只读地映射
UFS host（`0x1d84000 + 0x3000`）和 GCC 的 UFS 分支（`0x177000 + 0x1000`），打印：

```
PSYCHE-UFS ver=00000500 cap=0000000159f7031F
PSYCHE-UFS hcs=0000010F hce=1 utrlba=9a414000 utrldbr=00000000
PSYCHE-UFS gcc phy_gdcsr=f822f000 ufs_axi=00000001 aggr=00000000
```

`HCS=0x10F` 说明 **DP（设备在位）、UTRLRDY（请求队列就绪）、UCRDY（UIC 就绪）、
UPMS（链路已上电）** 全为 1，`HCE=1`，门铃为 0：固件把控制器和链路都留在可用状态，
和 NativeUfs 文档里"adopt the firmware's controller and link state"的前提一致。
`UTRLBA=0x9a414000` 是固件留下的请求队列物理地址（低位 0，列表未武装），
GCC 侧 `ufs_axi` 分支已使能、PHY GDSCR 已供电。

坑：映射 GCC 必须从 `0x177000` 起（UFS 分支在 `+0x77000`）；第一次按 `0x100000`
映射只拿到 4 KiB，读 `+0x77004` 立刻 data abort。

### 12.17 UIC DME_GET 还没读对

在 12.16 的探针上加 UIC DME_GET（每行一个属性，避免曲面屏裁掉行尾）：

- `HCS=0x10F`（UCRDY=1）时发命令，**第一条命令完成、结果码 0、值 0**，之后四条 `failed`
- 参照 sheng 的记录，正确值应是 `PA_TxGear/RxGear=5`、`PA_PWRMode=0x11`、lanes=2
- 寄存器偏移取自 `NativeUfs::native_ufs_dme_get()`：`UICCMD 0x90`、`UCMDARG1..3 0x94/0x98/0x9c`、
  完成位在 `IS(0x20)` bit10、结果码在 `UCMDARG2[7:0]`
- 参数编码试过两种：`attribute<<16`（驱动里那个从未被调用的 helper 的写法）和
  `attribute`（Linux `ufs_get_dme_attr_sel` 是 `(selector<<16)|attr`）。前者全 0 且后续命令也能完成，
  后者第一条 0、后面全 failed——说明 UIC 命令的**完成/清除时序**还没理顺
  （Linux 是发命令前等 `UCMDARG2` 完成位清零、发命令后轮询 `IS` 的 UIC 完成位，再清一次）

`VER=0x00000300`（UFSHCI 3.0），`CAP=0x159F7031F`，`HCE=1`，`UTRLBA=0x9a414000` 不变。

### 12.18 UIC 时理顺了，属性还没读出来

改成「等完成位清零 → 发命令 → 轮询置位 → 读 ARG2/ARG3 → 再清」后：

```
PSYCHE-UFS uic idle=0
PSYCHE-UFS uic txgear=0 rc=0        ← 命令成功，值是 0
PSYCHE-UFS uic rxgear failed rc=5   ← UIC 结果码 5 = parameter error
PSYCHE-UFS uic hsser failed rc=5
PSYCHE-UFS uic pwrmode failed rc=5
PSYCHE-UFS uic lanes failed rc=5
```

也就是：**完成位与清除时序是对的**（idle=0，第一条命令 rc=0），但

1. `PA_TxGear(0x158)` 回 0（期望 5）——链路可能没真正建立，或这个属性要用别的编码/命令
2. 之后连续三条都是 `rc=5`（UIC parameter error），说明第一条命令之后 UIC 进入了不接受新命令的状态，
   或者参数编码对这组属性确实不对

下一步（本轮未做）：

- 失败时把 `IS`（0x20）与 `UECPA/UECDA`（0x38/0x3c）一起打出来，看有没有错误位
- 试 `DME_PEER_GET`（UICCMD 0x02）与不同 GenSelector
- 若链路确实没起来，需要先做 UIC 的 DME_LINKSTARTUP（0x16）而不是直接读属性

### 12.19 UIC 对照 Linux ufshcd（线索）

从 Linux `drivers/ufs/core/ufshcd.c` 确认了权威实现：

```c
/* ufshcd_dispatch_uic_cmd */
writel(arg1, REG_UIC_COMMAND_ARG_1);   // = attr_sel = (gen_selector << 16) | attr
writel(arg2, REG_UIC_COMMAND_ARG_2);
writel(arg3, REG_UIC_COMMAND_ARG_3);
writel(command & COMMAND_OPCODE_MASK, REG_UIC_COMMAND);   // 0x01 = DME_GET

/* ISR */
if (intr_status & UIC_COMMAND_COMPL) {
        cmd->argument2 |= readl(ARG_2) & MASK_UIC_COMMAND_RESULT;   // 结果码在 [7:0]
        cmd->argument3  = readl(ARG_3);                            // 值在 ARG3
}
```

和我们实测一致：偏移 `0x90/0x94/0x98/0x9c`、完成位 `IS(0x20)` bit10（0x400）、值在 ARG3、
结果码在 ARG2[7:0]。所以**参数编码 `arg1 = attr` 是对的**（第一条 `rc=0` 证明它被接受）。

剩下的疑点（下一轮直接查这两条）：

1. `HCS(0x30)` 我们读到 `0x10F`，其中 **bit8 已置位**。UFSHCI 里 HCS bit8 是 UCCS
   （UIC Command Completion Status）的镜像——固件可能留了一条未确认的 UIC 命令，
   写 `IS` 的 W1C 清不掉它才是后面命令全 `rc=5` 的原因
2. 我们只在完成后读了 ARG2/ARG3。下一步在失败路径把 **ARG1/ARG2/ARG3 与 IS/HCS/UECPA/UECDA**
   全打出来，并试「轮询 HCS bit8 清零」而不是只清 IS

### 12.20 UIC 命令根本没被执行（UCCS 卡住）

把确认路径打出来后，现象很干净：

```
PSYCHE-UFS uic tx1 is 400->0 hcs 10f->10f     ← IS 的 bit10 能清掉
PSYCHE-UFS uic tx1 spins=0                    ← 发命令后“完成”立即置位，0 次轮询
PSYCHE-UFS uic tx1 arg 158 0 0                ← ARG1/2/3 原样不动，控制器没写回任何东西
PSYCHE-UFS uic tx1 is=400 hcs=10f             ← 完成位又置上，HCS 的 bit8 一直不掉
（tx2 完全相同）
```

结论：**DME_GET 没有被执行**。`IS` 的 UIC 完成位在写入 `UICCMD` 的瞬间就置位，
`ARG2`（结果码）/`ARG3`（值）都不写回；`HCS` 的 `bit8`（UCCS 镜像）从开机起一直是 1，
写 `IS` 的 W1C 清不掉它。和 12.19 里「第一条 rc=0、后面 rc=5」是同一件事的不同表现：
`ARG2` 保持 0 就会被读成「成功」。

下一步要在**问属性之前**把 UIC 的残留状态处理掉，候选动作（按风险排序）：

1. 清 `HCE`（0x34）→ 等 → 重新置 `HCE` → 再看 `HCS.UCCS` 是否掉（规范里 HCE 的下降沿会复位 UIC 状态机）
2. 若仍不掉：按规范做一次 `DME_LINKSTARTUP`（UICCMD 0x16），成功后再读 PA 属性
3. 不要再把「`ARG2`=0」当成功：要求 `HCS.UCCS` 在命令期间有 0→1 的跳变，否则判失败

### 12.21 HCE 复位是破坏性的：UIC 需要自己初始化

```
PSYCHE-UFS uic pre is=400->0 hcs 10f->10f      ← 复位前：命令仍未执行（spins=0、arg 不变）
PSYCHE-UFS uic hs off 1->0 hcs=8               ← 清 HCE 后只剩 UPMS(0x8)
PSYCHE-UFS uic hs on hcs1 hcs8 spins=100000    ← 重新置 HCE：UCRDY 再也不回来
PSYCHE-UFS uic post1 ... hcs 8->0              ← 连 UPMS 也掉了
PSYCHE-UFS uic post2 arg 158 5 0               ← 开始回 rc=5（UIC 未就绪）
```

两条结论：

1. **固件留下的状态不能直接发 UIC 命令**：`UCRDY=1` 时写 `UICCMD(0x90)` 也只是把 `IS` 的
   完成位置起来，`ARG2/ARG3` 不写回（等价于命令被忽略），`HCS` 的 bit8 一直为 1 且清不掉
2. **清 HCE 会把主机态一起清掉**：`UTRLRDY/UCRDY` 消失，重新置 HCE 后也不会自己回来——
   按规范，`HCE=1` 之后软件必须自己写 `UTRLBA/UTMRLBA` 并做 UIC 初始化，UCRDY 才会重新出现

所以下一步不是"再试一个寄存器"，而是把 `hostBringUp` 里最小的那一段搬进探针：分配/写入
请求队列基址 → 置 HCE → 等 UCRDY → UIC 初始化（含 `DME_LINKSTARTUP`）→ 再读 PA 属性。
这也意味着 UFS 这块已经进入"写驱动"的范畴，不再是一次寄存器试验。

### 12.22 自己初始化控制器：UCRDY 仍不回来

分步探针（每步一行，纯忙等，不依赖定时器）：

```
PSYCHE-UFS probe start
PSYCHE-UFS mapped hc=fffffff0401e7000 gcc=fffffff0401ea000
PSYCHE-UFS ver=00000300 cap=000000001587031f
PSYCHE-UFS hcs=0000010F hce=1 utrlba=9a414000 utrldbr=0
PSYCHE-UFS gcc phy_gdscr=f822f000 ufs_axi=1 aggr=0
PSYCHE-UFS page=…（IOMalloc 成功）  pa=…（ml_vtophys 得到物理地址）
PSYCHE-UFS hce off hce=0 hcs=8
PSYCHE-UFS utrlba=… utmrba=…         ← 写进去的 UTRLBA/UTMRLBA 读回是 0
PSYCHE-UFS hce on hce=1 hcs=8 wait=4000000   ← 4M 次轮询内 UTRLRDY/UCRDY 都没起来
PSYCHE-UFS uic txgear ok=0 rc=0      ← 仍然是“立即完成、无参数”
PSYCHE-UFS uic rxgear ok=1 rc=5
PSYCHE-UFS probe done
```

结论：`HCE=0` 之后 `UTRLBA/UTMRLBA` 的写入**没有保留**（读回 0），重新置 `HCE=1`
后 `UTRLRDY/UCRDY` 也一直不置位，UIC 因此不可用。也就是说这条 SoC 的 UFS 不是
“填个队列基址就能重新武装”的状态：

- 可能要先清 `UTRLRSR/UTMRLRSR`（Run/Stop）再写基址
- 也可能需要配套的 PHY/时钟/复位序列（`NativeUfs` 的 cold-init 分支），而固件交接时
  PHY 是固件初始化过的，清 HCE 相当于把这些也废掉了

这一步已经确认：**继续用寄存器试验推进的性价比到顶了**。要让 UFS 真正可用，应该
把 `NativeUfs::hostBringUp` 的完整序列（含 PHY/时钟/复位与 UTRLRSR 处理）移植进来，
或者解决块设备所缺的 storage-ABI 工具链（§12.15）。

补丁基线提醒：`ufs-register-probe.patch` 必须基于**已应用 arch/soc/os 系列**的树生成
（`$TREE/.cache/xnu-work` 或按序列复现的副本），否则 `git apply` 会在 bsd_init.c 上失败。

### 12.23 停队列也不行：UTRLBA 写不进去

```
PSYCHE-UFS hcs=0000010f hce=1 rslr=9a415000 rsmr=0    ← 0x70 读出来是个指针，不是 Run/Stop 位
PSYCHE-UFS stopped hce=0 hcs=8 rslr=0 rsmr=0          ← 清 0x70/0x78 生效
PSYCHE-UFS base pa=c4bed000 rd=00000000/00000000      ← 写 UTRLBA/UTMRLBA 后读回仍是 0
PSYCHE-UFS hce on hce=1 hcs=8 wait=4000000            ← UCRDY 依旧不置位
PSYCHE-UFS uic txgear ok=0 v=0 rc=0
PSYCHE-UFS uic rxgear ok=-1 v=0 rc=5
```

三点观察：

1. 开机时 `0x70` 读回 `0x9a415000`（正好是固件 UTRLBA `0x9a414000` + 0x1000），说明这个偏移在
   本控制器上**不是** UTRLRSR，或者固件在里面放了别的指针；写 0 可以写进去
2. 即使 `HCE=0` 且 `0x70/0x78` 都清 0，`UTRLBA(0x50)/UTMRLBA(0x60)` 写入后**读回仍是 0**
3. 因此 `UTRLRDY/UCRDY` 永远不回来，UIC 不可用

结论：**这条控制器不接受"软重新武装"**。要么它被某个复位/时钟门控住，要么需要厂商的
初始化序列（PHY + 时钟 + 复位）。寄存器试探到此为止，下一步必须是移植
`NativeUfs::hostBringUp`（读它的 HCE/PHY/时钟/复位顺序，而不是继续猜偏移）。

### 12.24 接管成功：请求队列能跑，UIC 能完成，但属性值仍是 0

按 `NativeUfs` 的做法（**不清 HCE**，`0x60` 当 `UTRLRSR`，`0x70` 不是 Run/Stop）：

```
PSYCHE-UFS ready rd=c4bf0000 rsr=1 hcs=10F wait=0     ← UTRLBA 写入并读回一致，队列跑起来了
PSYCHE-UFS pa ... rc=5                                 ← 0x156/0x157（lanes）被拒
PSYCHE-UFS pa ... rc=0                                 ← 0x158/0x159/0x15c/0x15d 都被接受
（所有属性 v=0）
```

**这是本轮最大的进展**：之前"写不进 UTRLBA"完全是清 HCE 造成的（HCE=0 会门控寄存器块，
读回全 0）；按驱动的接管序列（`IE=0` → `UTRLRSR=0` → 写 `UTRLBA` → 清 `IS` → `UTRLRSR=1`）
后一切正常，UIC 命令也能完成（`rc=0`）。

剩下一个问题：`PA_TxGear(0x158)` 等属性返回 0（sheng 上是 5 / 5 / 0x11 / 2 lanes）。可能：

1. 本地 PA 属性要用 `DME_PEER_GET`（UICCMD `0x02`）读设备侧
2. GenSelector 要非 0（部分属性按 lane 分组）
3. 链路实际上没进 HS 模式（`UPMS=1` 只说明功耗模式设置过）

下一轮直接在这版探针上换 `0x02` 和不同 selector 试，一次刷机就能分辨。

另外记一笔**流程教训**：`ufs-register-probe.patch` 必须以"已应用 arch/os 系列"的树为基线生成，
否则 `git apply` 在 `bsd_init.c` 上失败；我已用 `/tmp/opencode/base`（克隆 feed + 61 个补丁）复现。

### 12.25 UIC 命令在跑，但属性值真的是 0

把三个参数寄存器全打出来（同一控制器、队列已接管、`HCS=0x10F`）：

```
PSYCHE-UFS gear158 a1=158 a2=0 a3=0
PSYCHE-UFS gear159 a1=159 a2=0 a3=0
PSYCHE-UFS hs15c  a1=15c a2=0 a3=0
PSYCHE-UFS pwr15d a1=15d a2=0 a3=0
```

加上前面几轮的对照，可以确定：

- `0x156/0x157` 返回 `rc=5`（parameter error）→ **UIC 确实在执行命令**，不是"立刻完成"的假象
- `0x158/0x159/0x15c/0x15d` 返回 `rc=0`，`ARG1/ARG2/ARG3` 里没有任何回写的值
- `DME_PEER_GET(0x02)`、selector=1、`DME_LINKSTARTUP(0x16)`（返回 `rc=1`）都不改变结论

结论：**在当前链路状态下这些属性就是 0**，不是读法/编码问题。剩下的可能：

1. 主机侧 UniPro 没进"活动"功耗模式（`HCS.UPMS=1` 只说明请求过，不代表链路已激活）；
   `DME_LINKSTARTUP` 返回 `rc=1` 也支持这一点——它没被接受
2. 设备侧需要先完成 UFS 设备初始化（SCSI 唤醒 / START STOP UNIT），链路参数才有意义
3. 该 SoC 需要驱动里 cold-init 的那套 PHY/时钟序列

到这为止，寄存器层面的问题已经穷尽：**能证明的（控制器可读、队列可接管、UIC 可执行）都证明了；
读不到的（链路参数）需要真正的设备初始化**。下一步只有移植 `NativeUfs` 的完整初始化，或补
storage-ABI 工具链。

### 12.26 链路是健康的，属性仍是 0

```
PSYCHE-UFS ready hcs=10f upmcrs=1     ← UIC 功耗模式切换状态 = 1（成功）
PSYCHE-UFS is=00000000 uecpa=00000000 uecda=00000000   ← 没有任何错误位
```

`UPMCRS=1` 说明 UniPro 功耗模式切换**已成功**，`IS/UECPA/UECDA` 全 0 说明没有协议错误。
也就是说：控制器就绪、链路已激活、命令能执行、没有错误，而 `PA_TxGear(0x158)` 这类属性
读回 0。

这基本排除了"链路没起来/在 power-down"这一解释。剩下的解释只有一个方向：
**这些 DME 属性只有在设备完成 UFS 设备级初始化（SCSI 唤醒 / 读 LUN）之后才有意义**，
或者该控制器的 DME 读取走 `NativeUfs` 里另一条路径（`native_ufs_dme_get` 是给诊断用的，
驱动自身的链路参数来自 UPMS 之后的状态寄存器而不是 DME）。

结论：寄存器/UIC 层面能做的都做完了。下一步要么移植完整的设备初始化（UTRDM/SCSI），
要么解决 storage-ABI 工具链让驱动整体链接。

### 12.27 下一步所需的确切 UTRD 布局（从驱动抄好）

`RootCommands.h` 里发起一条命令的最小配方（`hostIssue`）：

```c
/* 8 个 dword，32 字节，必须 32 字节对齐且在 DMA 可达的物理页上 */
words[0] = 0x10000000 | (direction << 25) | (1U << 24);  /* direction: 2 = 设备→主机(读) */
words[2] = 0x0f;
words[4] = (uint32_t)ucd_phys;          /* UCD（命令描述符）物理地址 低 */
words[5] = (uint32_t)(ucd_phys >> 32);  /*                             高 */
words[6] = (512U >> 2) | ((kRspOffset >> 2) << 16);       /* response 512B，位于 UCD 内 kRspOffset */
words[7] = entries | ((kPrdtOffset >> 2) << 16);          /* PRDT 条目数 + 偏移 */
/* PRDT 每条 16 字节：addr_lo, addr_hi, 0, (bytes - 1) */
/* 提交：写门铃 UTRLDBR(0x58) = slot 位；完成：IS(0x20) bit0(UTRCS)，写 1 确认 */
```

要读 LUN 0 的块 0，还需要 `kRspOffset`/`kPrdtOffset` 两个常量与 UCD 里 SCSI READ(10)
的操作码布局（`RootCommands.h` 的 `hostWrite4k` / `hostRead` 一带）。这一段是纯代码搬运，
不需要新的硬件知识——下次开一个完整会话直接实现即可。

本轮到此为止：核寄存器、链路、命令通路都已经确认，剩下的是"组装一条真实 SCSI 命令"这件
工程量明确的事。

#### 补齐：常量与 UCD 布局

```
kRspOffset  = 512          /* UCD 内 response UPIU 偏移 */
kPrdtOffset = 1024         /* UCD 内 PRDT 起点，每条 16 字节 */
kPrdMax     = 256 KiB      /* 单条 PRDT 上限 */
words[6] = (512/4) | ((512/4) << 16)      /* 长度 | 偏移，单位 dword */
words[7] = entries | ((1024/4) << 16)
```

UCD（命令描述符，放在自己的 DMA 页里，`ucd_phys` 就是它的物理地址）：

```
ucd[0]  = 0x01        /* COMMAND UPIU */
ucd[1]  = 0x40        /* R: 数据入主机（读） */
ucd[2]  = lun
ucd[3]  = tag         /* 任意非 0 命令标签 */
ucd[16..25] = READ(10) CDB:
    0x28, 0, lba>>24, lba>>16, lba>>8, lba, 0, blocks>>8, blocks, 0
```

PRDT（`ucd + 1024`，每条 16 字节）：

```
[addr_lo, addr_hi, 0, bytes - 1]
```

提交与完成：

```
UTRLLDBR(0x58) = 1 << slot           /* 提交 */
等 IS(0x20) bit0 (UTRCS)             /* 完成 */
IS 写 1 确认；response UPIU 在 ucd + 512
```

到这一步，第一次"读块 0"需要的信息已经齐了：接管（§12.24）+ UTRD/UCD/PRDT（本节）。

### 12.28 第一条 SCSI READ(10) 成功 —— UFS 真的能读了

按 §12.27 的配方实现（UTRD 在请求队列基址、UCD 在 +0x800、数据在 +0xe00，同一页）：

```
PSYCHE-UFS base pa=c4bf0000
PSYCHE-UFS cmd done=1 i=154009 is=1
PSYCHE-UFS ocs=0
PSYCHE-UFS rsp 01000021 02010000 14000000 00000000
PSYCHE-UFS data 00000000 00000000 00000000 00000000
```

解读：

- `done=1`、`ocs=0` —— UTRD 正常完成（OCS=0 表示成功）
- response UPIU：`byte0=0x01`（RESPONSE UPIU）、`byte4=0x00`（Response=Success）、
  `byte5=0x00`（Status=GOOD） —— 设备明确接受了这条 READ(10)
- 数据全 0 —— **LBA 0 的 512 字节是 GPT 保护性 MBR**，前 0x1BE 字节本来就是 0，
  分区表项在偏移 0x1BE（应为 type 0xEE）

也就是说：**UFS 的块读通路已经打通**（接管请求队列 → 提交 UTRD → 门铃 → 完成 →
读回 DMA 数据）。这也解释了 §12.25 的疑惑：DME 读链路参数和真正的设备 I/O 是两条路，
链路属性值为 0 不影响块读写。

下一步（都很小）：

1. 读 LBA 0 的偏移 0x1BE 看有没有 `0xEE` 分区项；读 LBA 1 看 `EFI PART`
2. 用同样的 UTRD 发 **READ CAPACITY(10)**（CDB `0x25`）拿 LUN 0 容量
3. 解析 GPT 找 userdata 分区，再逐步走向"发布 IOMedia"

### 12.29 修正：命令完成不等于数据落地

读 LBA 0 和 LBA 1：

```
PSYCHE-UFS lba0 ocs=0 mbr=00000000 00000000 00000000 00000000
PSYCHE-UFS lba1 ocs=0 sig=00000000 00000000
```

`ocs=0` 且 RESPONSE UPIU 是 Success/GOOD，但 **LBA 1 必须是 `EFI PART`**，读回却是 0。
所以 §12.28 里"块读打通"的结论**下早了**：完成路径（提交 UTRD、门铃、IS 完成、拿到
RESPONSE UPIU）确实通了，但**数据没有落到我们的缓冲区**。

要查的（按可能性排序）：

1. **cache 维护**：非一致性流上，设备写到物理内存后我们必须 `dc ivac` 覆盖整个 512 字节
   （现在只对 `data` 指针做了一条 `dc ivac`，也就是 64 字节；读的是前 16 字节应该够，
   但如果写回的是脏零行，需要先 `civac` 再读）
2. **PRDT 地址/长度编码**：`[addr_lo, addr_hi, 0, bytes-1]` 且 `words[7] = entries | (256<<16)`；
   要对照 `RootCommands.h` 再核一遍（尤其 `kPrdtOffset` 的定义与 UCD 长度）
3. **数据方向位**：`words[0]` 的 `direction << 25`（2 = 设备→主机）是否与控制器一致
4. **LUN**：也许 GPT 不在 LUN 0（`userdata` 可能在别的 LUN）
5. **residual**：RESPONSE UPIU 的 residual 字段要按字节解出来看是不是 512

下次先把 residual 与 `IS.UTRCS` 之后的 `utrd[2]` 完整打出来，再用 `civac` 整个 512 字节
重新读一次。

### 12.30 关键发现：`ml_vtophys` 是页粒度

```
PSYCHE-UFS pa utrd=4beb000 ucd=4beb000 data=…      ← ucd 与 utrd 的 PA 相同
```

`ml_vtophys()` 返回的是**页基址**（不含页内偏移），所以：

- ✅ 正确做法：`page_pa = ml_vtophys(page)`，然后 `ucd_pa = page_pa + 0x800`、
  `data_pa = page_pa + 0xe00`（三个缓冲区都在**同一页**内，页内偏移线性）
- ❌ 错误做法：对每个缓冲分别调 `ml_vtophys`（§12.30 这一版就是错的，UCD 会被当成
  UTRD 解析）
- ❌ 也不能假设"跨页连续"：`IOMalloc` 的第二个页可能不连续

另外这一版把命令后的 `dc civac` 用在数据缓冲上也是错的：`civac` = **clean**+invalidate，
会把 CPU 里脏的零行写回、覆盖设备刚写的 DMA 数据；DMA 完成后只能用 `dc ivac`
（只无效化）。驱动里对应的是 `cacheInvalidate`。

### 数据路径仍未打通：下一步的三个具体检查

1. 回到 `page_pa + offset` 寻址，命令后用 **`dc ivac`** 覆盖整个 512 字节
2. 把 RESPONSE UPIU 的 **residual**（byte 8..9）和 UTRD dword2（OCS）完整打出来：
   residual=512 就说明根本没传输，residual=0 才说明设备认为传了
3. 若 residual=0 而数据仍为 0：怀疑 **PRDT 位置**（`kPrdtOffset=1024` 是否超出控制器
   读取的 UCD 长度）或 **LUN** 不对（`userdata` 可能不在 LUN 0）

### 12.31 数据为 0 而 residual=0：几乎可以确定是 SMMU 翻译

修正寻址后物理地址已经正确且连续（同一页内）：

```
PSYCHE-UFS pa utrd=c4be2000 ucd=c4be2800 data=c4be2e00
PSYCHE-UFS lba0 ocs=0 mbr=00000000 00000000
PSYCHE-UFS lba1 ocs=0 sig=00000000 00000000 is=0 u2=0 r2=14000000
```

`r2` 是 RESPONSE UPIU 偏移 8 处的 dword，字节 `[8..9]` 是 **residual = 0x0000**——
设备认为 512 字节全部传完了；状态 GOOD、OCS=0。但我们的缓冲仍是 0。

**结论：设备确实 DMA 了，只是写到了别处。** 最可能的原因是 **apps-SMMU 对 UFS 那条 stream
做了地址翻译**：我们交给控制器的 PRDT 地址是物理地址，而控制器发出的是 IOVA。

依据：

- 同 SoC 的 alioth 在 `board.toml` 里明确写了
  `native-ufs-stream=0xe0`、`native-ufs-stream2=0x4e0`（SM8250 的 UFS stream 与 sheng 的 0x60 不同）
- `NativeUfs` 在 `hostBringUp` 里紧跟 `hostStopQueue` 就调用 `smmuBypassStream(...)`，
  注释写得很清楚：give the UFS stream a pass-through mapping
- 我们的 DTS 里 UFS 节点没有 `iommus`，但固件仍可能给该 stream 配了 S2CR 翻译

下一步（真正的最后一块）：

1. 只读地把 apps-SMMU（`0x15000000`）里 stream 0xe0 / 0x4e0 的 S2CR 读出来（SMMUv2：
   S2CR 基址 + stream*8，`TYPE` 字段 0=终止 1=直通 2=翻译）
2. 若是"翻译"：按 `SmmuTakeover.h` 的写法把该 stream 设成 bypass（或给我们的缓冲建映射）
3. 然后重跑这条 READ(10)，`sig` 应出现 `EFI PART`（`54524150 20494645`）

### 12.32 确认：UFS 的两条 stream 都在 SMMU 翻译模式下

只读扫描 apps-SMMU（`0x15000000`）的 stream 表（arm-smmu 布局：SMR `0x800+4i`、
S2CR `0xc00+4i`，`TYPE = bits[17:16]`：**0=translate，1=bypass，2=fault**）：

```
PSYCHE-UFS smmu scr0=00250406
PSYCHE-UFS ufsA s=0x60  no-smr
PSYCHE-UFS ufsB s=0xe0  slot=3 s2cr=3 type=0      ← translate, CBNDX=3
PSYCHE-UFS ufsC s=0x4e0 slot=2 s2cr=2 type=0      ← translate, CBNDX=2
```

这就把 §12.31 的推断坐实了：

- SM8250 的 UFS 用 **0xe0 / 0x4e0** 两条 stream（sheng 的 0x60 在这里没有 SMR）
- 两条都是 **TYPE=0（translate）**，CBNDX 分别是 3 和 2
- 所以我们交给控制器的**物理地址被当成 IOVA 翻译**走了：设备写到了别处，
  residual 却是 0、状态 GOOD——和观察完全一致

### 最后一步（明确）

把这两条 stream 改成 **bypass**（`S2CR = 1<<16`，TYPE=1），并做一次 SMMU TLB 失效，
然后重跑 READ(10)，`sig` 应该出现 `EFI PART`（`54524150 20494645`）。
`NativeUfs::smmuBypassStream` 就是这条路径的参考实现（`SmmuTakeover.h`：写 SMR/S2CR +
TLBI + 校验回读）；我们的缓冲在 `0xc4be2000`（<4 GiB），bypass 的地址宽度没有障碍。

注意：bypass 是**全局**改动（会影响该 stream 上其它设备），所以只在探针里做、并且记录；
真正接驱动时应像 `NativeUfs` 一样只接管自己的 stream。

### 12.33 直接改 S2CR + SCTLR 没有奏效（几何与驱动假设不符）

```
PSYCHE-UFS smmu idr0=c4c017e57 idr1=8000004a idr2=5111
PSYCHE-UFS smmu pages=128 banks=74
PSYCHE-UFS smmu sctlr=0 at 83000       ← 我们写在 (pages+bank)*4096 = 0x83000
PSYCHE-UFS smmu cbar=10000 cba2r=1     ← 回读都正常
PSYCHE-UFS smmu s2cr3=3 s2cr2=3        ← 两条 stream 都指向 bank 3
PSYCHE-UFS lba1 ocs=0 sig=00000000 00000000   ← 数据仍然是 0
```

两个要点：

1. 这块 SMMU 的几何是 **pages=128、banks=74**，`(pages + banks) * 4096 = 0x328000`，
   远超 `SmmuTakeover.h` 里 `planUfsSmmuBank` 接受的 `0xd0000` 窗口——
   **驱动自己会以 "unsupported SMMU geometry" 拒绝这块 SMMU**。也就是说 sheng 的 SMMU
   与 psyche 这颗不是同一形态，参考实现不能照搬。
2. 我们把 `SCTLR` 写到 `0x83000`（按 `(pages+bank)*4096` 推出来的），回读是 0，但 SMMU-500
   的 context bank 寄存器块布局未必是"页数 + bank 序号"这种排法；写错位置会得到"看起来成功"
   的回读，实际没改到。

结论：**bypass 这条路在本板上需要先弄清 SMMU-500 的 context bank 寄存器排布**
（`IDR1.CB`、`CBARn/CBA2Rn` 的实际偏移、以及是否需要 TLBI），不能靠推算。

下一步建议（按代价）：

1. **不改 SMMU，改走映射**：给 UFS 的 stream 建一个 stage-1 表，把我们那一页的物理地址
   映射到控制器使用的 IOVA（`NativeUfs` 的 wifi 上下文就是这么做的，代码在 hostBringUp 里）
2. 或者：**先把 SMMU 的寄存器图弄清**——逐个 dump CBARn/CBA2Rn（n=0..73）找出哪些被占用、
   哪些的 SCTLR=0，再决定能不能安全复用
3. 或者：接受 UFS 暂时不通，转向其它能推进的部分（根卷这条线依赖它）

设备无残留风险：SMMU 的改动只在我们的探针里、每次启动重写；数据仍为 0，没有破坏任何东西。

### 12.34 上一版的读回是"假成功"（值得记住的方法论）

我们把 `SCTLR` 写到 `0x83000` 后读回 0，就以为设置成功了。**这是误判**：

- 向一个**不存在/只读**的寄存器写 0，读回同样是 0
- 所以"写 0 读 0"根本不能证明寄存器存在，更不能证明它是 `SCTLR`

正确的自检应该是：先写一个**非 0 且无副作用**的寄存器（如 `CBA2R`）确认可写，再用
"写已知值 → 读回"确认；对必须写 0 的寄存器（`SCTLR`），要先读回**非 0 的原始值**，
再写 0 并确认变成 0——原始值本身就是存在性证明。

同时核对一下 `idr1`：按打印的字面 `0x8000004a` 应该是 pages=2，但程序算出 128，
说明实际值更可能是 `0xE000004a`（SMMU 打印被曲面屏/OCR 咬掉了高位）。即

```
pages = 128  →  上下文寄存器块基址 = 128 * 4096 = 0x80000
bank 3 的 SCTLR 候选地址 = 0x83000（与程序打印一致）
banks = 0x4a = 74
```

下次先做三步自检再谈 bypass：

1. 读 `0x83xxx` 附近的原始值（非 0 才有意义）
2. 写 `0x8c00+4*bank`（`CBA2R` 一类）验证可写并读回
3. 只有确认 `SCTLR` 位置后，才写 0 并检查"原始非 0 → 写后 0"

### 12.35 块读真正打通：三处真因，SMMU 是虚惊

```
PSYCHE-UFS smmu sctlr3=9f00e0 cbar3=1f000
PSYCHE-UFS pa ctrl=c48c7000 data=c4beb000
PSYCHE-UFS ready rsr=1 hcs=10f
PSYCHE-UFS cap ocs=0 res=0
PSYCHE-UFS cap last=1d387ff bs=1000
PSYCHE-UFS lba0 ocs=0 res=0
PSYCHE-UFS lba0 rsp=21/00/00
PSYCHE-UFS lba0 mbr=55aa type=ee
PSYCHE-UFS lba1 ocs=0 res=0
PSYCHE-UFS lba1 rsp=21/00/00
PSYCHE-UFS lba1 sig=20494645 54524150
PSYCHE-UFS probe done
```

`20494645 54524150` 就是 `EFI PART`；LBA 0 的 `55aa` / `type=ee` 是保护性 MBR。
UTRD → 门铃 → 完成 → PRDT DMA → 数据，这条通路到这里才算真正闭合。
CAPACITY 同时给出 LUN 0 的容量：`(last+1) * 4096 = 0x1d38800000`，约 116.9 GiB。

三处真因，按发现顺序：

1. **COMMAND UPIU 的 Expected Data Transfer Length（偏移 12..15）从来没填。**
   从 §12.28 起每一版都只写 CDB（偏移 16 起），`bzero` 把 EDL 留成 0。
   可工作的两份实现都写它：`NativeUfs.cpp` 是 `be32(ucd + 12, length)`，
   UEFI `UfsDxe.c` 是 `dlen = ScsiCmd->DataLen; CopyMem(&tsf[0], &dlen, 4)`。
   EDL=0 时设备照样回 Success/GOOD，但一个字节都不发。
2. **LUN 0 的逻辑块是 4096 字节，不是 512。**
   READ CAPACITY(10) 回 `last=1d387ff bs=1000`。READ(10) 的 1 block 必须配
   EDL=4096、PRDT 长度 4096、4 KiB 缓冲；拿 512 去读，CDB 的 1 block 和 EDL
   对不上，设备同样回 GOOD 但不发数据。`NativeUfs` 里
   `if (blockSize[0] != 4096) panic(...)` 就是这个原因。
3. **4 KiB 页下 `IOMalloc(0x4000)` 的 `+0x2000` 不保证物理连续。**
   §12.30 只解决了"页内偏移线性"，没有说"跨页连续"。数据缓冲放到
   `page_pa + 0x2000` 后 PRDT 指到了别的物理页，连 8 字节的 CAPACITY 都读不回来
   （`cap last=0 bs=0` 那一轮）。改成 control 和 data 各一个
   `IOMalloc(0x1000)`、PRDT 用 `ml_vtophys(data)` 后一次命中。

**撤回 §12.31–12.34 的 SMMU 结论。** 两条 stream 本来就是 bootloader 留好的
bypass 上下文，只是 S2CR 的形态容易误读：

- `S2CR[3]=3`、`S2CR[2]=2`：TYPE=0（translate），CBNDX=3 / 2，看上去在翻译
- `SCTLR(0x83000 / 0x82000)=0x9f00e0`：**M=0**，stage 1 关闭
- `CBAR(0x100c)=0x1f000`：不是 stage-2 表基址，而是属性字：
  `TYPE=bits[17:16]=1` → **S1 trans / S2 bypass**，`S1_MEMATTR=0xF`，`VMID=0`
- `CBA2R=1`：`VA64`

`CBAR=0x10000`（`SmmuTakeover.h` 的 bypass 写法）与 `0x1f000` 是同一个
TYPE=1 状态，只是后者带了 `S1_MEMATTR`。§12.33 把 CBAR 当表基址，才推出
"SMMU-500 几何不对"；§12.34 的三步自检就算做了，也会立刻读到本来非 0 的
`SCTLR`（`0x9f00e0`）。

两条方法论修正，值得记住：

- **Response UPIU 的 residual 是 DW3（偏移 12..15，big-endian u32）**，
  不是字节 8..9（那是 EHS/DeviceInfo/DataSegLen）。之前打印的 "residual=0"
  读的是错字段；而且这块设备在成功路径上也一律报 0，
  **不能拿 residual 判断设备和控制器之间传了多少字节**。
- **"命令完成"这个假成功出现了三次**：EDL=0、块长 512 vs 4096、
  错误页地址，都能给出 `ocs=0 / res=0 / status GOOD`。以后任何 DMA 读，
  必须同时验证目标缓冲的内容。

下一步（存储这条线）：

1. 用同一个 `ufs_command` 解析 LBA 1 的 GPT（header + entry array），找 `userdata`
2. 读 `userdata` 的首块，确认分区表/文件系统入口
3. 发布 IOMedia，让 APFS 认到根卷

### 12.36 GPT 解析：userdata 的边界

```
PSYCHE-UFS cap ocs=0 last=1d387ff bs=1000
PSYCHE-UFS gpt n=64 sz=128 ent=2
PSYCHE-UFS ud lba=2ea400 n=1a4e3fb
PSYCHE-UFS ud ocs=0 blk=dcd265be 7ed1e10d
PSYCHE-UFS ud sb=42d632d1 4b81
```

- GPT：64 项 × 128 B，entry array 从 LBA 2 开始（与 4096 字节块对齐）
- `userdata`：first LBA `0x2ea400`，块数 `0x1a4e3fb` → last LBA `0x1d387fa`
  （`0x2ea400 + 0x1a4e3fb - 1`），容量 `112,988,237,824 B` ≈ **105.2 GiB**
- 自洽校验：userdata 的 last 是 `0x1d387fa`，LUN 的 last LBA 是 `0x1d387ff`，
  正好留 5 块给 backup GPT
- 首块 `dcd265be 7ed1e10d`、偏移 1024 的 `42d632d1`：既不是 f2fs
  （`f2f52010`）也不是 ext4（`0xef53`），是随机密文。Android 的 metadata
  encryption（dm-default-key）把整个 userdata 加密，密钥在分区末尾 16 KiB。
  这里不需要解密：UniXNU 的根卷镜像会直接覆盖 userdata
  （`unixnu build userdata` 写 SHNGROOT + OS/SystemOS 窗口）

下一步：给 `board.toml` 加 `[userdata]` 的 `first_lba/last_lba/lba_bytes`，
先 `--dry-run` 看 21H461 的 `OS` 与 `Cryptex1,SystemOS` 两个窗口是否装得下
105.2 GiB；确认容量后再决定覆盖 userdata（会清掉 Android 的 /data）。

几何已经写进 `board.toml`：

```toml
[userdata]
first_lba = 0x2ea400
last_lba  = 0x1d387fa
lba_bytes = 4096
```

根卷 UUID 用 profile 的 `root.os_volume_uuid`（21H461 是
`04769D26-2CA0-4825-B443-E2E5F88300F2`），写进 `[payload.adt] root_match_volume_uuid`。
`unixnu build userdata --dry-run`：

```
userdata: OS would be extracted from 044-76040-038.dmg (4918 MiB)
userdata: SystemOS would be extracted from 044-76034-038.dmg (3150 MiB)
```

两个窗口合计约 8.1 GiB，105.2 GiB 的分区绰绰有余。

实际构建（`unixnu build userdata`）产物：

```
image    9382658048 B (8.74 GiB)   sha256 fd43ee7035ce185c...
manifest                            sha256 bc908a6cf6649105...
OS       6077580800 B @ 0x100000     sha256 e5634d04a8ac35f0...
SystemOS 3303014400 B @ 0x16a600000  sha256 b4908cde41d23e6b...
```

host 侧校验（不需要设备）：

- 文件头 `SHNGROOT`、version 1、window count 2、`image_bytes` 与 report 一致
- **OS 窗口不是裸 APFS，而是自带 GPT 的整盘镜像**：`EFI PART` 在偏移 0x200，
  entry array 在 LBA 2（512 字节扇区），一个 APFS 分区从 LBA 0x22 开始，
  `NXSB` 在 `0x22 * 512 + 0x20 = 0x4420`
- **SystemOS 是裸 APFS 容器**：窗口起点 +0x20 直接是 `NXSB`
- 两个窗口的 sha256 与 `build-verified-root-probe.py` 里的已知值一致

所以镜像本身是对的。`fastboot flash userdata` 会覆盖整个 userdata
（Android 的 /data 全丢），需要确认后执行。

### 12.37 userdata 镜像刷入并回读验证

```
PSYCHE-UFS root SHNGROOT v=1 n=2        (OCR 把 N 读成 M)
PSYCHE-UFS img=000000022f400000
PSYCHE-UFS w0 OS off=100000
PSYCHE-UFS w0 sz=16a408600
PSYCHE-UFS w1 SystemOS off=16a600000
PSYCHE-UFS w1 sz=c4e00000
PSYCHE-UFS os gpt=20494645
PSYCHE-UFS os nx=4253584e bs=1000
PSYCHE-UFS sys nx=4253584e bs=1000
```

`fastboot flash userdata` 用 12 个 sparse 块、257 秒写完全部 8.74 GiB。
设备回读的每个字段都与 host 侧 report 一致：

- manifest：`SHNGROOT` v1、2 个窗口、`image_bytes = 0x22f400000`
- OS 窗口：`off=0x100000`、`sz=0x16a408600`；窗口内的 GPT 头 `EFI ` 在 0x200，
  APFS `NXSB` 在 0x4420（内部 GPT 的 LBA 0x22 × 512 + 0x20）
- SystemOS 窗口：`off=0x16a600000`、`sz=0xc4e00000`；起点 +0x20 直接是 `NXSB`
- 两个窗口的 APFS 块大小都是 0x1000

存储这条线只剩最后一件事：**把这些窗口发布成 IOMedia**。内核现在仍停在
`waiting on IOMedia`，因为还没有驱动把 userdata 分区和 SHNGROOT 窗口暴露给
IOFamily。两条路：

1. `NativeUfs` 的 window 模式：直接读 SHNGROOT，发布 userdata / OS / SystemOS
   的 IOMedia，并做 VerifiedRoot 校验；缺的是 IOBlockStorageDevice / IOMedia
   的原始符号绑定、VerifiedRoot 和 BootProgress
2. UniXNU 的 source-storage runtime（`build-sheng-source-storage.py`）：用公共
   IOStorageFamily 头编译 IOBlockStorageDevice 实现，需要签名的 root policy
   （owner RSA-3072）和 `refer/IOStorageFamily` 的 7edb88fb pin

下一步先确认了 NativeUfs 的链接缺口：本快照有 `kits/VerifiedRoot`，但没有
`build-storage-bindings.py` / `scan-prelink-storage.py` /
`native-storage-original-bindings.S`。nx769j 的做法可以照搬：

- 11 个 `IOBlockStorageDevice` 符号做成绝对符号绑定，地址由
  `scan-prelink-storage.py` 从 kernelcache 量出来（`scripts/prelink-storage-bindings.json`）
- `_boot_progress_poll` 用空实现
- VerifiedRoot 用 `build-verified-root.py` 编真代码，但给空 policy 表
  （`verified_root_policy_count = 0`，`configureVerification` 直接返回，
  是"关闭校验"而不是绕过）
- 把 `ShengUfs` 加回 `[kernel] archives`，打开
  `CONFIG_XNU_NATIVE_UFS`（full 版还要 `CONFIG_XNU_NATIVE_UFS_FULL`）

这条路要在 psyche 上补这三个脚本，并从 21H461 kernelcache 重新量地址。
source-storage 路线的额外成本是 sheng 的 kit 源码 + 签名 policy（owner
RSA-3072），不比这条小。

### 12.38 NativeUfs 接入：链接成功，寄存器探针在启动线程上跑通

**storage bindings**：`scan-prelink-storage.py` 从 21H461 prelinked kernel 量出
`IOBlockStorageDevice` 的：

```
vtable     0xfffffff005cb44c0
metaclass  0xfffffff006add1d0
ctor       0xfffffff00496ed98
D2         0xfffffff00496edb8
init 21 / getProperty 33 / setProperties 44
requestIdle 185 / doUnmap 186 / doSetPriority 187 / doGetProvisionStatus 189
```

与 marble 的 21H461 记录完全一致（同一 kernelcache 布局）。
`build-storage-bindings.py` 编译 `native-storage-original-bindings.S` +
`verified-root-empty.cpp`（`verified_root_policy_count = 0`，关闭校验而不是绕过），
重打 `build/sheng-ufs/libShengUfs.a`，链接通过。

**personality 的坑**：`KernelConfigTables` 里的 `IOPlatformDevice` 匹配没有
`IONameMatch`，会在 platform expert 启动时抢到第一个平台设备，整机启动失败。
设备补丁 `ufs-personality-name-match.patch` 加上 `IONameMatch = 'ufsmemhc'` 后
只匹配 UFS 节点；`NativeUfsRoot` 条目保留。

**args 与 start**：

```
PSYCHE-BOOTARGS ufs-probe=2
NativeUfs: start probe=2 root=0
NativeUfs: probe thread started
```

args 已到内核，`start()` 被调用；但 `kernel_thread_start` 创建的线程在入口日志前
一直没有被调度（`probe thread enter` 不出现）。这是内核/kext 线程调度的问题，
不是匹配或参数问题。

**改成启动线程直接调用**：把 `inspect` 的 body 抽成自由函数，加
`extern "C" psyche_ufs_inspect_now()`，在 `bsd_init` 的启动线程上调用，一次命中：

```
NATIVE_UFS inspect
gdcsr=F822F000 memphy_gdcsr=00000000
hc_read=1 cap=1597031f ver=00000300
is=00000400 hcs=0000010f hce=00000001 utrlba=9a414000
```

`gdcsr=F822F000`、`hcs=0x10f`、`hce=1`、`utrlba=0x9a414000` 与 §12.16 的板级 probe
完全一致；控制器是 UFS 3.0，固件把它留在可用状态。

另外记一笔：`native-ufs-root=1` 会被 payload 构建器拦下（要求 `pmgr=2` 且内核有
`_sheng_pmgr_run`）。psyche 没有 sheng PMGR，走 root 前要么补这条，要么调整
payload 的闸门。

**下一步**：

1. 把 `hostBringUp` / `findRootLayout` 也改到启动线程上调用（kext 线程不可靠）
2. 按 SM8250 的实际 GCC 偏移替换 SM8550 的门控寄存器（`inspect` 已只读 GDSCR，
   `hostBringUp` 里还有一批 SM8550 偏移）
3. 之后才是 root policy 与 SHNGROOT 窗口发布

### 12.39 hostBringUp 不能一次性从 bsd_init 接管

在 §12.38 的 inspect 之后，把 `hostBringUp` + `findRootLayout` 也挂到 `bsd_init`
启动线程（`psyche_ufs_root_probe()`），并按 psyche 跳过 `smmuBypassStream(0x60)`
（0xe0/0x4e0 已经是 bootloader 的 bypass 上下文，不能再去改 SMMU 表）。

结果：整机在阶段日志出现前就复位进 fastboot；连 UEFI 菜单都不再出现。
`hostBringUp` 里的阶段日志（controller map / DMA allocation / SMMU and request
list / NOP OUT / power mode query / device wake / LUN ready）没有留下，说明
复位发生在更早的位置（看门狗/panic），或者 ABL 的失败回退直接跳过了镜像。

**恢复办法**（重要，记下来）：重新刷 `boot_b`（UEFI，`out/.../boot/boot.img`）
+ 原厂 `vendor_boot_b`，再启动，菜单就回来。ABL 在连续失败后会直接进 fastboot，
单纯 `fastboot reboot` 或只刷 vendor_boot 不够。

**下一步**：不要再一次调用完整 `hostBringUp`。按依赖拆成只读步骤，每步单独
从 `bsd_init` 验证：

1. 只做 `mapPhys(UFS_HC_BASE)` + 读 HCS/HCE/CAP（已验证过 inspect）
2. 只做 DMA 缓冲分配 + 打印物理地址/连续性（不碰队列）
3. 只做 `hostStopQueue`（停固件请求队列）+ 读回 UTRLRSR/HCS
4. 只做请求队列接管（UTRLBA + UTRLRSR=1），不发出命令
5. 再发一条 NOP OUT / READ(10)，确认数据路径
6. 最后才 `findRootLayout` 与窗口发布

每步失败时 `IOLog` 原因并返回，不 panic；这样面板能留下最后一步。

### 12.40 hostBringUp 已到 NOP OUT，命令不完成

按 §12.39 的逐步验证，`hostBringUp` 从 `bsd_init` 现在能走到：

```
NATIVE_UFS root probe enter
NATIVE_UFS stage: controller map
NATIVE_UFS stage: DMA allocation
NATIVE_UFS stage: SMMU and request list
NATIVE_UFS stage: NOP OUT
```

三个修复缺一不可：

1. **DMA 用 one-slot 布局**：默认 `kDmaBytes` ≈ 2 MiB 物理连续，在 `bsd_init`
   这么早会阻塞；先分配 `kDmaBytesOneSlot` = 136 KiB（驱动自带回退），就能过。
2. **SMMU 不能再置 0**：跳过 `smmuBypassStream(0x60)` 后，后面无条件
   `read32(gHost.smmu, 0x24)` 会读地址 0x24 → data abort。改成映射
   `0x15000000 + 0xd0000`，并把 UFS stream 0xe0 的 CBNDX 3 写进 `report[0]`
   （`report[0] = 3 << 16`），不重写 S2CR。
3. **保留 psyche 的 SMMU geometry**：`gHost.cb = smmu + (128 + 3) * 4096 = 0x83000`，
   即 bank 3 的 SCTLR/FSR 区。

卡点：`stage: NOP OUT` 之后不再前进，`hostNop()` 没有返回（没有
`power mode query`）。嫌疑按顺序：

1. **one-slot 区域的 UTRD/UCD 布局**与 `hostSlotsUpgrade`/`hostStartQueue`
   不一致（板级 probe 用的是 UTRD 0 / UCD 0x800 / data 0xe00 的页内布局，
   驱动用 `kUcdOffset=4096` / `kDataOffset=8192`）
2. **设备处于 hibernate/power-down**：驱动先发 NOP OUT 再做 power mode query；
   piano 的记录是固件把设备停在 `bCurrentPowerMode 0x33`，需要
   DME_HIBERNATE_EXIT + START STOP UNIT 才醒
3. 门铃/完成等待（`CompletionWait.h` 的 spin/sleep）没有超时返回

下一步：在 `hostNop()` 内部加 submit / doorbell / completion 三条日志，并把
slot 0 的 UTRD 地址、UTRLBA、UTRLRSR、IS 打出来；先用板级 probe 的简单
READ(10) 读一次 power mode 属性，确认设备是不是在 hibernate。

### 12.41 传输层通了：NOP / power mode query 完成，卡在 TUR

`hostBringUp` 从 `bsd_init` 现在能走到（日志实测）：

```
NATIVE_UFS stage: NOP OUT
NATIVE_UFS nop: entry=0 bit=1 ucd=...
NATIVE_UFS submit: issue=0 utrlba=c44d1000 is=0 db=1
NATIVE_UFS submit: await=0 ocs=0 is=0 db=0
NATIVE_UFS stage: power mode query
NATIVE_UFS submit: issue=0 ... await=0 ocs=0
NATIVE_UFS stage: LUN ready
```

这证明：

- 请求队列接管成功（UTRLBA 指向 one-slot DMA，门铃 1→0）
- NOP OUT 完成，OCS=0
- POWER MODE 查询完成，设备是 0x11（active），所以没有走 `device wake`
- SMMU base + CBNDX 3 的映射够用（没有再 data abort）

卡点：`LUN ready` 的第一条 TUR（`hostScsi(0, tur, 6, ...)`）连
`submit: issue=...` 日志都没有，说明卡在 `hostIssue`（门铃/槽位状态），
不是 `hostAwait`。之后整机停在这个界面，不再输出。

嫌疑：

1. `hostIssue` 对下一条命令的槽位/门铃状态自旋（slot 0 的 doorbell 或
   UTRLRSR 没清）
2. TUR 的 COMMAND UPIU / 空 PRDT 与 NOP 路径的差异（NOP 是 well-known
   command，TUR 是 SCSI CDB）
3. `hostScsi` 在 `hostSubmit` 之前还有别的前置检查（`hostClearUcd` /
   poisoned / fatal status）卡住

下一步：在 `hostScsi`/`hostIssue` 入口加日志（槽位、doorbell、UTRLRSR、
IS），确认是门铃没被取还是槽位自旋；再对照板级 probe 已成功的 READ(10)
UTR D 布局。

### 12.42 TUR 仍未完成：tag / 轮询上限 / 等待模式都试过

在 §12.41 的 NOP + power query 成功之后，TUR（`hostScsi(0, tur, 6, ...)`）
仍然不完成，且每次都在日志出现前复位进 fastboot。三个尝试：

1. **SCSI task tag 改成 1**（板级 probe 的 READ(10) 用 tag 1；驱动原来用
   `slot.entry` = 0）——仍复位。
2. **`pollUfsTransfer` 加 2,000,000 轮询上限**——仍复位。
3. **payload 加 `native-ufs-wait=0`（Paced，不 sleep）**——仍 fastboot。

结论：不是 tag、不是等待策略。更像是 TUR 的 UTRD/门铃根本没被控制器取
（或设备对这条 SCSI 命令不回），随后看门狗复位；面板日志在复位时丢失，
无法再靠肉眼日志继续二分。

已恢复设备：原厂 `vendor_boot_b` + UEFI `boot_b`，菜单可用。userdata 仍是
已刷入的 SHNGROOT 镜像。

下一步（按收益排序）：

1. **持久化日志**：把 §13 的方案做出来（内核把最后的 `IOLog` 写进 UFS 预留区），
   否则每次复位都丢日志，TUR 这条线没法调
2. 或**先用板级 probe 的 READ 路径**验证 root 窗口（它已经能读 LBA），
   把驱动 `hostScsi` 的 UTRD/UCD 与板级 probe 成功布局逐字段对比
3. 检查 `hostScsi` 的 COMMAND UPIU（EDL=0、CDB、tag）和 `hostIssue` 的
   UTRD 是否与 NOP/query 路径只在 UPIU 类型上不同

注意：本轮对 `RootCommands.h` / `TransferPoll.h` 的 tag、轮询上限和日志是
在 build 副本里改的，`prepare-native-ufs-probe.py` 还没有覆盖这些文件；
下次从干净 feed 重建时需要把它们补进准备脚本或设备补丁。

### 12.43 驱动的 SCSI READ(10) 打通：TUR 是唯一卡点

把 `hostBringUp` 的 `LUN ready` TUR 循环**跳过**（直接 `gHost.ready = true;
hostEnableInterrupt(); return true`），让 `findRootLayout` 的第一条 READ(10)
当探针，结果全部完成：

```
NATIVE_UFS stage: LUN ready
NATIVE_UFS scsi issue: lun=0 cdb=28 len=4096 dir=2
NATIVE_UFS issue: entry=0 bit=1 is=0 db=1
NATIVE_UFS scsi await enter
NATIVE_UFS scsi await done status=0 ocs=0
... len=8192 ... ocs=0
... len=4096 ... ocs=0
NATIVE_UFS root: userdata=2ea400..1d387fa manifest=0 windows=2
NATIVE_UFS window 0 OS off=100000 size=16a408600
NATIVE_UFS window 1 SystemOS off=16a600000 size=c4e00000
```

也就是说：

- 驱动的传输链路（adopt → 队列接管 → SMMU → NOP → power query →
  READ(10)）**全部在设备上跑通**
- SHNGROOT 的 userdata 边界和两个窗口与 host/板级 probe 完全一致
- 之前所有“TUR 不完成”的复位，只是 TUR 这一条命令；READ 路径是好的

SCSI 路径还做了两处改动（在 build 副本的 `RootCommands.h` / `TransferPoll.h`，
准备脚本尚未覆盖）：task tag 用 `slot.entry + 1`（和板级 probe 一致）、
`pollUfsTransfer` 加 2M 轮询上限。TUR 跳过已经加进
`prepare-native-ufs-probe.py`（`psyche: skip the TUR readiness loop`）。

**现在只剩发布**：内核仍停在 `waiting on IOMedia`。窗口没有发布，因为：

1. `startRoot` 只在 kext 的 `start()` 里以 `rootMode` 调用，而 payload 构建器
   拦住了 `native-ufs-root=1`（要求 `pmgr=2` + `_sheng_pmgr_run`）
2. 即使调用，`configureVerification` 用 `verified_root_policy_count = 0`
   会直接返回 false，窗口不会 configure/publish

下一步二选一：

1. **签名 policy**：用本地 owner RSA-3072 给 OS/SystemOS 的 manifest 签名，
   走真正的 VerifiedRoot 路径
2. **bring-up 的未校验路径**：像 marble 的 fork 一样加
   `native-ufs-allow-unverified=1`（`configureVerification` 在 count 0 时放行），
   先让窗口发布、把 iPadOS 根卷挂起来，之后再补签名

无论哪条，发布本身还要解决 kext 线程不被调度的问题（`startRoot` 的
`kernel_thread_start` 在这颗内核上没跑起来），可能要把发布也搬到
`bsd_init` 启动线程上。

### 12.44 发布通了，但 quiet 构建引入时序问题

**verbose 构建（kernel a404b425 / vendor_boot 44d76e03）已经成功发布**：

```
NativeUfs: published SystemOS
NativeUfs: published OS
apfs_module_start:3232: load: com.apple.filesystems.apfs
NATIVE_UFS scsi issue: ... len=4096/20480 ...
NATIVE_UFS scsi await done status=0 ocs=0
```

两个窗口都发布，APFS 已经在读 OS/SystemOS 的容器。唯一的问题是每条 READ 被
4–5 行 `IOLog` 拖到 ~0.7 秒（面板写字符），挂 6 GB 的 OS 容器会慢到不可用。

**去掉热路径日志后（quiet）启动卡在 `LUN ready` 或复位**，尝试过：

1. LUN ready 后 `IOSleep(100)` → 仍卡
2. `IOSleep(1000)` + 每 64 条进度日志 → 复位
3. 每条 SCSI 命令后 `IOSleep(1)` → 仍复位

结论：verbose 的日志延迟掩盖了一个**单槽命令路径的时序/顺序依赖**，不是单纯
“控制台慢”。真正的修复需要弄清这条依赖（可能是 UCD/response 复用前的
`UTRRDY`/门铃确认、SMMU TLB、或 cache maintenance 的完成顺序），而不是
靠日志拖时间。

**恢复**：原厂 `vendor_boot_b` + UEFI `boot_b`，再启动，菜单恢复。

下一步建议：

1. 在 verbose 构建的基础上，把 `IOLog` 换成 **`IODelay` 级的最小间隔**，
   逐条命令二分出真正需要的延迟/顺序（例如在 `hostClearUcd` 前等
   `UTRLRSR`/`UTRRDY` 稳定，或在 `hostAwait` 后 `dsb` + 固定 `IODelay`）
2. 或者直接对照 Linux `ufshcd` 的单槽/多槽完成顺序，检查 `hostClearUcd`
   是否在控制器完全释放 UCD 之前就清零了它
3. 只有在找到真实依赖后，才去掉日志，否则 quiet 构建会再次复位

### 12.45 未校验发布能跑，但 quiet 的第一条 root READ 卡在等待超时

- **verbose 构建（kernel a404b425）**：`published SystemOS` + `published OS`，
  APFS 开始读容器；唯一问题是每命令 4–5 行 IOLog 把速度拖到 ~0.7 s。
- 去掉热路径日志后，root 模式的 `startRoot`（改到 `bsd_init` 启动线程）在
  `hostBringUp` 的 `LUN ready` 之后卡住，`root: layout ok` 不出现 → 卡在
  `findRootLayout` 的第一条 READ。
- 试过 `IOSleep(100)` / `IOSleep(1000)` / 每命令 `IOSleep(1)`，加入
  `native-ufs-wait=0`、`native-ufs-spin-us=100000000`，并把
  `pollUfsTransfer` 上限降到 100,000，**都没有让 `hostAwait` 返回**，最终
  看门狗复位。

结论：问题不在命令本身（verbose 下 READ 都是 `ocs=0`），而在
`hostWaitCompletion` / `expired()` 的**超时/睡眠路径**：

- `expired()` 是 `mach_absolute_time() >= deadline`，在这颗内核上可能不可靠
- `ufsWaitStep` 在 spin 预算后仍会切到 `Sleep`，等待完成中断；中断不来就无限睡
- 轮询上限在 Sleep 模式下推进极慢，超过看门狗

下一步：把 `hostWaitCompletion` 的 Sleep 分支旁路掉，只保留**纯轮询计数上限**
（例如 200k 次 IODelay 后强制 Timeout），并在这条 READ 超时时 `panic` 出
`db/is/ocs/UTRLRSR`，这样屏上一定能看到第一根 READ 的真实状态。或者直接
在 `RootLayout` 的读路径上复用板级 probe 的有界轮询（它已经成功读过 GPT）。

### 12.46 Paced 永不 Sleep 也没用：卡点在 READ 之前的上下文差异

把 `ufsWaitStep` 的 Paced 分支提到 spin 预算之前（`native-ufs-wait=0` 永不
Sleep），配合 100k 轮询上限，第一条 root READ 仍然不返回：

```
NativeUfs: start probe=0 root=1
... LUN ready
(没有 root: layout ok，也没有 root layout failed)
```

这说明卡点不在 `hostWaitCompletion` 的超时策略：命令根本走不到可超时的等待，
或者 `findRootLayout` 在第一条 READ 之前就停了。

**关键差异**：

- verbose 构建里能 `published` 的 `startRoot` 是在 **kext 的 `start()` 上下文**
  （platform device 发布时）执行的
- 现在把 `startRoot` 延迟到 **bsd_init 启动线程**（`psyche_ufs_root_start`），
  `hostBringUp` 能到 LUN ready，但 `findRootLayout` 不再前进
- 而 **`psyche_ufs_root_probe`（自由函数版本，probe 模式）** 在同一个 bsd_init
  时机能读完整 GPT/SHNGROOT

所以问题更像是 `startRoot` 里 `findRootLayout` 前后的**成员/上下文状态**，不是
UFS 传输本身。

下一步建议（新会话）：

1. 把 `findRootLayout` 从 `psyche_ufs_root_probe` 里读出来，**把 layout 交给
   发布路径**（`ufsBuildRootPlan` + `ufsPrepareRootWindows` + schedule），
   绕开 `startRoot` 里重复的 `hostBringUp`/`findRootLayout`
2. 或者对比 `startRoot` 与 `psyche_ufs_root_probe` 的唯一差异（`native_ufs_root_step`、
   `gStoreGeometry`、`IOService::start` 之前的成员状态），逐行二分

设备已恢复到 UEFI 菜单；userdata 仍是已刷入的 SHNGROOT 镜像。

### 12.47 根设备挂起来了：真正的卡点是 Pause 里的 IODelay

§12.46 把卡点归到 `startRoot` 与 `psyche_ufs_root_probe` 的上下文差异，这一点被这一轮的日志推翻。设备现在能完整走到：

```
NATIVE_UFS root start enter
NATIVE_UFS root probe enter
NATIVE_UFS stage: controller map
NATIVE_UFS stage: DMA allocation
NATIVE_UFS stage: SMMU and request list
NATIVE_UFS stage: NOP OUT
NATIVE_UFS submit: await=0 ocs=0
NATIVE_UFS stage: power mode query
NATIVE_UFS submit: await=0 ocs=0
NATIVE_UFS stage: LUN ready
NATIVE_UFS layout: irq=0 preempt=1
NATIVE_UFS root: layout ok
NATIVE_UFS root: IOService start
NATIVE_UFS root: prepare phase=0
```

随后 APFS 挂载 `disk0` / `disk1s1`，并打印：

```
Got boot device = IOService:/NativeUFS/BlockIOStorageDriver/Native OS Media/.../AppleAPFSContainer/DawnUpdate21H461...
BSD root: disk2s1, major 1, minor 4
```

**根因**：不是 READ 本身，也不是 `startRoot` 的成员上下文，而是完成等待的 `Pause` 分支。

1. `ufsWaitStep()` 的第一条判断是
   `if (!interruptMode || !canBlock) return UfsWaitStep::Pause;`
2. 这颗板子的 `armcpu_spi_attach` 没有成功（日志 `layout: irq=0`），所以
   `hostInterruptMode()` 永远是 false，`native-ufs-wait=0/1` 都不影响，**每轮都走 Pause**。
3. Pause 原来调用 `IODelay(2)`。XNU 的 `_clock_delay_until_deadline()` 在
   `ml_delay_should_spin()` 为 false（`cpu_idle_latency == 0`，正是 bsd_init 阶段）
   且抢占开启时执行 `assert_wait_deadline + thread_block()`，每次 pause 都是一个
   定时器周期；100k 轮的上限根本推进不到，看起来就是“永远停在 LUN ready”。
   这也解释了为什么 verbose 构建能过：门铃后的面板 `IOLog` 让第一次 poll 就看到完成，
   根本不会进入 Pause。

**修复**：`Pause` 改成无阻塞的 `__builtin_arm_wfe()`（`NativeUfs.cpp`
的 `hostWaitCompletion`）。同一次启动里 READ 立刻完成，`layout ok` 正常出现。

另外记一个构建坑（这次浪费了一次刷机）：

- **内核必须通过 `UniXNU-psyche/scripts/make-kernel.sh` 构建**（它导出
  `XNU_DT_PANIC_REGION=1`）。直接用 `./unixnu build kernel` 会退回 BCM2837 的
  `PLATFORM_PANIC_LOG_PADDR 0x3c0fc000`，内核在三色条之后、控制台初始化之前挂住，
  屏幕上没有任何文字。

**下一道门：密封根检查**。根挂载后 bsd_init 执行 `FSIOC_KERNEL_ROOTAUTH`，这个
未校验镜像没有 sealed-root 签名，于是 `panic("rootvp not authenticated after mounting")`
（屏幕上 panic 行之后那一大段 APFS/PWRD 日志其实是 panic 屏转储的 msgbuf 尾部）。

- 新增 `UniXNU-psyche/scripts/prepare-xnu-root-auth.py`（改自 piano 的同名脚本）：
  把该 panic 改成一行 `printf`，保留 `autherr` 可见，其余检查不动。
- 目前是**手工对 `…/tree/.cache/xnu-work/bsd/kern/bsd_init.c` 应用**的；还没有进
  `patches/xnu/series`，所以从干净树重建需要再跑一次这个脚本（或把它接进内核步骤）。

**下一步**：

1. 确认 root-auth 改成日志后 bsd_init 继续往下走，读下一处停点。
2. 该镜像没有 Data seed，且 `XNU_OWNER_CACHE_MOUNT` / `XNU_OWNER_UNION_SYSTEMOS`
   都是关闭的，按 marble 的记录，launchd 大概率会停在 `/private/var` 或 dyld cache
   缺失上；接下来要在 **IPSW 生成 Data seed** 与 **marble 式 cache-mount 构建**之间选一条。
3. 把 `RootCommands.h` / `TransferPoll.h` / `CompletionWait.h` 的构建副本改动
   收进 `prepare-native-ufs-probe.py`，否则干净 feed 重建会丢。
4. `irq=0` 仍待解决（`armcpu_spi_attach` 失败）；目前全靠轮询，功能不受影响，
   但 CPU 占用和延迟都高。

### 12.48 launchd 起来了：SystemOS union 生效，停在缺失的 Data 卷

这一轮把 launchd 真正拉起来了。关键日志：

```
apfs_systemcryptex, requested by: init (pid 1); parent: kernel_task (pid 0)
handle_mount: disk3s1 vol-uuid: 8846FE78-2910-4297-AF97-D59BB6F8FC16 (unencrypted)
... mount-complete volume DawnUpdate21H461.../systemCryptex
NATIVE_UFS root-auth: dev=1000000 uuid=8846FE78-... ok=1
NATIVE_UFS root-auth: dev=1000000 uuid=04769D26-... ok=1
load_init_program: attempting to load /usr/appleinternal/sbin/launchd.development
load_init_program: attempting to load /sbin/launchd
```

也就是说：

- **SystemOS cryptex 被 union 挂到 `/`**，`/usr/lib/libSystem.B.dylib` 和 dyld cache 都能解析了
- root auth 通过（未校验路径按两个已知 UUID 放行）
- launchd 被 exec，用户态开始跑（`scsi progress` 一路涨到 28k，约 180 万条 SCSI 命令）

**为了让这条路径能链接/运行，改了这些：**

1. `NativeUfs.cpp` 里补了 kernel 的 owner-root 符号
   `native_verified_block_root_authorized` / `native_verified_block_volume_device`：
   `native-ufs-allow-unverified=1` 时只按 `native-ufs-root-volume-uuid` /
   `native-ufs-cache-volume-uuid` 两个启动参数放行；签名路径保持 fail-closed。
2. `board.toml` 的 `kernel_args` 增加这两个 UUID（OS `04769D26…`、SystemOS `8846FE78…`）。
3. 内核必须用下面这组开关构建（`make-kernel.sh` 传环境变量）：

```
XNU_OWNER_ROOT_AUDIT=1 XNU_OWNER_ROOT_TRUST=1 XNU_SOURCE_STORAGE=1 \
XNU_OWNER_CACHE_MOUNT=1 XNU_OWNER_CACHE_STARTUP=1 XNU_OWNER_UNION_SYSTEMOS=1 \
XNU_OWNER_CACHE_VOLUME_UUID=8846FE78-2910-4297-AF97-D59BB6F8FC16
```

`8846FE78…` 是从 `044-76034-038.dmg`（Cryptex1,SystemOS 的裸 APFS）里解析出的
APFS volume UUID，和 21H461 profile 一致。

**当前停点：没有 Data 卷**。launchd 第一次 fork 出的 `mount`（pid 3）以
`exit status 66` 退出，随后 coredump 写 `/private/var/cores/mount.core` 失败（error 2）；
更早还有 `DT_get_fstab_entries: failed to get filesystem entry at: /filesystem/fstab`。

根因有两层，缺一不可：

1. **APFS 容器里没有 Data 卷**。这个 OS 窗口（`userdata-root.img` 的 OS 区）解析出来
   只有一个卷 `DawnUpdate21H461...OS`（UUID 04769D26），没有 Data。iOS 的 Data 卷是
   安装时创建的，不随 OS dmg 交付。
2. **ADT 里没有 `/filesystem/fstab`**，所以即使有 Data 卷，launchd 也没有挂载条目。

**Data seed 的工具链边界**：本仓库的 `scripts/make-data-seed.py` 需要一个已挂载的
IPSW OS 卷，并用 `hdiutil` 建 APFS 镜像 —— 只能在 macOS 上跑。当前这台 Linux
没有 `hdiutil`，也没有可用的 APFS 写入工具（`mkfs.apfs`/`apfs-fuse` 都没有），
所以 Data 卷暂时做不出来。

**下一步（按代价排序）：**

1. 在 macOS 上用 `make-data-seed.py` 生成第一份 Data seed，作为第三个窗口
   （SHNGROOT v1 最多 4 个窗口）刷进 userdata，再补 `/filesystem/fstab`
   （或走 `XNU_OWNER_DATA_MOUNT`）。
2. 或先只做 fstab 的 ADT 生成（把 Data 卷的设备/挂载点写进 `/filesystem/fstab`），
   等有 Data 镜像时直接可用。
3. 性能问题记一笔：`irq=0`（`armcpu_spi_attach` 失败）导致全轮询，launchd 启动阶段
   约 180 万条 SCSI 命令、耗时数分钟；等 RootPaths 稳定后再修中断/批量读。

### 12.49 Data seed 改走 GitHub macOS runner

本地是 Linux，`make-data-seed.py` 需要 macOS 的 `hdiutil`。仓库里加了两个东西，用
GitHub 的 macOS runner 生成第一份 seed：

- `.github/workflows/data-seed.yml`（在 `UniXNU-psyche/` 下）：
  - 下载IPS​W → 解出 `044-76040-038.dmg` → `hdiutil attach` 只读挂载 OS 卷
  - 跑 `scripts/make-small-data-seed.py`，产物是 `psyche-data.dbr` + 同名 `.json`
  - 上传 artifact（约几百 KiB），并在 job summary 里打印 **Data 卷的 APFS UUID**
- `scripts/make-small-data-seed.py`：
  - 上游 `make-data-seed.py` 强制 `--gib >= 3`；这里改成 `--mib 32..256`，默认 128
  - 128 MiB 的依据是 dizi 的记录：RAM 里超过 512 MiB 会在 setconf 被整页哈希拖到复位，
    128 MiB 可用；`/private/var` 骨架本身只有几百 KiB
  - 生成的是 loader 的 `DBRDISK1` 打包格式，和 payload 的 `--data-ramdisk` 一致
  - 输出 `.json` 里带 `volume_uuid`，后续用它做 `data-uuid=<UUID>`

**用法**（仓库推到 GitHub 后）：

1. Actions → `Data seed` → Run workflow
2. 默认输入即可（21H461 IPSW、`044-76040-038.dmg`、128 MiB、`skip_setup=true`）
3. 下载 artifact `psyche-data-128mib`，把 `psyche-data.dbr` 放到本机
4. 用 artifact 里的 `volume_uuid` 走 Data 挂载路径

**注意**：seed 由 Apple 固件内容派生，workflow 里已注明仓库保持 private 或把
artifact retention 设短，不要公开上传。

**接下来要做的内核/板级改动**（等 seed 到手再做，参照 dizi 的
`dizi-data-volume.patch`）：

1. 内核打开 `XNU_OWNER_DATA_MOUNT=1` + `XNU_OWNER_BOOT_MANIFEST=1` +
   `XNU_NATIVE_RAM_BLOCK=1`，链接 `component:RamBlock`（NativeRamBlock bindings）
2. `/chosen` 加 48 字节的 `boot-manifest-hash` 占位（marble/dizi 都遇到过：
   没有它 `mount(8)` 仍以 66 退出）
3. payload 用 `--data-ramdisk psyche-data.dbr`，内核参数加 `data-uuid=<UUID>`
4. 再往后才是 AppleKeyStore stand-in（keybagd / init_data_protection / usermanagerd）

### 12.50 Data seed 已生成；Data 挂载路径被连续分配器卡住

**seed 已拿到**：GitHub macOS workflow（`.github/workflows/data-seed.yml` +
`UniXNU-psyche/scripts/make-small-data-seed.py`）在 `macos-26` 上跑通，产物：

- `build/seed/psyche-data.dbr`：128 MiB 逻辑 APFS，packed 1,028,176 字节，
  sha `422686cc…`，Data 卷 UUID **FBADFD4B-359A-44C7-8D82-6D26A4ED1083**
- payload 用 `--data-ramdisk` 带入，ADT 的 `[payload.adt] packed_data_ramdisk = true`
  让 loader 走 `PackedRAMDisk`；RamBlock 启动后 APFS 确实把它识别为 `disk0`
  （`block count 32768` = 128 MiB）

**但带 Data 路径的内核卡在连续分配**：

1. `XNU_OWNER_DATA_MOUNT=1` + `XNU_OWNER_BOOT_MANIFEST=1` +
   `XNU_NATIVE_RAM_BLOCK=1` + 链接 RamBlock；`[[components]]` 加 `RamBlock`，
   `build-storage-bindings.py` 把 `NativeRamBlock.o` 放进 force-load 的
   `libShengUfs.a`，再手工加 `NativeRamBlock` personality
2. UFS 的 `IOBufferMemoryDescriptor::inTaskWithOptions(kIOMemoryPhysicallyContiguous)`
   不再返回；直接调用 `kmem_alloc_contig` 也不返回
3. 在 matching 线程、bsd_init boot 线程、以及 `start()` 最早时刻都试过，**都卡**；
   `free=46290 / total=48078`、普通 `IOMalloc` 正常，所以不是内存不足
4. 去掉 personality（RamBlock 不启动）仍然卡；把三个开关关掉、并从
   `libShengUfs.a` 移除 RamBlock 后，回到已知能起 launchd 的状态

也就是说：**卡点与 Data/RAM 这组编译开关或 RamBlock 对象链接相关**，不是
seed、不是 UUID、也不是 bsd_init 时序。已把设备恢复到 launchd-only 镜像
（kernel `b73f543b…`）。

**下一步候选**：

1. 只开 `XNU_OWNER_DATA_MOUNT`/`BOOT_MANIFEST`，用返回 0 的
   `native_ram_block_volume_seed` stub 链接（不编入 RamBlock 对象），确认是
   “开关”还是“RamBlock 代码 linkage”导致分配器卡住
2. 按 dizi 的方式走真正的 source-storage 内建 RamBlock（`XNU_SOURCE_STORAGE=1`
   时由 source storage archive 自己启动），而不是手工 personality + force-load
3. 或者改用 **UFS 第三个 Data 窗口**：把 seed 解成裸 APFS 镜像，作为 SHNGROOT
   的第三个窗口发布，`/private/var` 从 UFS 块设备挂载，完全绕开 RamBlock 与
   `XNU_OWNER_BOOT_MANIFEST`

### 12.51 恢复 launchd-only；连续分配卡点需要重新二分

恢复镜像（kernel `8ee92a4f…`）已确认能重新跑到 launchd：

```
NATIVE_UFS scsi progress=...
mount[3] exited -- no signal, exit status 66
DT_get_fstab_entries: failed to get filesystem entry at: /filesystem/fstab
coredump ... /private/var/cores/mount.core: error 2
```

**重要更正**：§12.50 里“`kmem_alloc_contig` 不返回”有一部分是我们自己的
`psychePreallocDma()`（直接调 `kmem_alloc_contig`）和诊断探针造成的。把预分配
整个删掉、回到 `hostBringUp` 原来的 `IOBufferMemoryDescriptor` 分配循环后，
同一版内核分配正常、launchd 恢复。所以：

- 已确认：**prealloc/直接 kmem 探针本身会卡**，不要再走那条路
- 未确认：Data 那组编译开关（`XNU_OWNER_DATA_MOUNT`/`BOOT_MANIFEST`/
  `NATIVE_RAM_BLOCK`）或 RamBlock 对象链接是否也会让原始分配循环卡住
  （E6/E7 同时带了开关 + RamBlock + 手工 personality，不能归因）

**下一轮唯一的实验**（干净二分）：

1. 原始分配循环不变
2. 只开 `XNU_OWNER_DATA_MOUNT=1` + `XNU_OWNER_BOOT_MANIFEST=1`，
   `XNU_NATIVE_RAM_BLOCK=0`；在 `verified-root-empty.cpp` 里加一个
   `native_ram_block_volume_seed` stub（返回 0），不编入 RamBlock 对象、不加 personality
3. payload 不带 seed
4. 预期：如果能跑到 `offline scratch Data mount failed: 2`，说明开关本身没问题，
   卡点是 RamBlock 对象/启动方式；如果又卡在 `attempt=0`，说明是开关

之后二选一：按 dizi 的 source-storage 内建 RamBlock，或把 seed 解成 UFS 第三个
Data 窗口，绕开 RamBlock/BOOT_MANIFEST。

### 12.52 RamBlock 的存在本身就会卡住 UFS 的连续分配

干净二分结果：

| 构建 | 结果 |
| --- | --- |
| `DATA_MOUNT=1` + `BOOT_MANIFEST=1`，`NATIVE_RAM_BLOCK=0`，不链接 RamBlock，无 seed | DMA 分配正常，root 挂载，最后按预期 panic `offline scratch data mount failed: 22` |
| `NATIVE_RAM_BLOCK=1`，`libRamBlock.a` 单独链接（不再塞进 `libShengUfs.a`），带 seed | 卡在 `DMA allocation` 的 `attempt=0`（`dma=` 不返回） |
| 同上，但 payload **不带 seed** | 仍然卡在 `attempt=0` |

所以：

- **开关本身没问题**，`DATA_MOUNT`/`BOOT_MANIFEST` 可以开
- 触发点是 **RamBlock 这个类/链接本身**，与 seed、personality、是否合并到 UFS archive 都无关
- 现象和 dizi 记录里的 `sKextLock` / board-class 注册死锁很像：RamBlock 作为
  IOBlockStorageDevice 子类在早期注册/匹配时，和 bsd_init 里 UFS 的
  `IOBufferMemoryDescriptor` 连续分配相互卡住

**已恢复**：把 `CONFIG_XNU_NATIVE_RAM_BLOCK`、`DATA_MOUNT`、`BOOT_MANIFEST` 关掉后，
重编得到与已知可用镜像 **完全相同** 的 kernel `8ee92a4f…`。

**Data 的下一步（绕开 RamBlock）**：

1. 把 `psyche-data.dbr` 解成 128 MiB 裸 APFS 镜像
2. 作为 SHNGROOT 的第三个窗口（v1 支持 4 个）写进 `userdata-root.img`
3. UFS 驱动发布第三个块设备；`/private/var` 从 UFS 块设备挂载
4. 这样不需要 RamBlock、`NATIVE_RAM_BLOCK`，也不需要 `BOOT_MANIFEST` 的 RAM 路径；
   只需一个 board 侧的 Data 窗口挂载（可复用 `native_owner_data_prepare` 的
   mount 逻辑，设备查找改成按 UUID）

另一条是查 RamBlock 的类注册/`sKextLock` 交互，但风险和工作量都更高。

### 12.53 Data 已作为第三个 UFS 窗口刷入；owner-Data 路径仍卡分配

**已完成**：

- `scripts/add-data-window.py` 把 `psyche-data.dbr` 解成 128 MiB 裸 APFS，作为
  SHNGROOT 第三个窗口追加到 userdata（1 MiB 对齐，manifest v1，3 窗口）：
  `build/userdata-root-data.img`，9.52 GB，Data @ `0x22f400000`
- 该镜像已用 128 MB 小块刷入设备（786 MB 块会卡在 7/12 并触发 OOM）
- UFS 驱动增加 Data 窗口的 **RAM 覆盖层**（`native-ufs-data-ram=1` 才启用）：
  预加载 128 MiB 到 RAM，读写都在 RAM 上，`/private/var` 才能 rw 挂载
- 驱动增加 `native_ram_block_volume_seed`，按 APFS UUID `FBADFD4B…` 找 UFS Data 窗口

**恢复镜像（kernel `597500ba…`）已确认可跑 launchd**，Data 窗口以只读块设备发布，
但 `DATA_MOUNT`/`BOOT_MANIFEST`/`NATIVE_RAM_BLOCK` 关闭，所以不挂 `/private/var`。

**仍未解决**：只要内核带 `XNU_NATIVE_RAM_BLOCK=1`（即使没有 RamBlock 对象、没有
personality），bsd_init 的 UFS 连续分配又停在 `attempt=0`；`NATIVE_RAM_BLOCK=0`
的 flags-only 构建则正常。这个交互还没定位，可能和 kern_exec 里 GPU-addon/owner
Data 代码的早期调用有关。

**下一步（推荐）**：绕开 owner-Data 路径，直接在 `load_init_program` 前用 board
代码挂 `/private/var`：

1. 用 `native_verified_block_volume_device("FBADFD4B…")` 拿到 Data 窗口设备
2. 复用 `native_owner_data_prepare` 的 `mount("apfs","/private/var",…)` 写法
   （需要 scratch 用户地址，放在 kern_exec 的 patch 里最自然）
3. Data 窗口用 `native-ufs-data-ram=1` 启用 RAM 覆盖层
4. 这样不需要 `XNU_OWNER_DATA_MOUNT`/`NATIVE_RAM_BLOCK`，完全避开分配器问题

### 12.54 直接 Data 挂载已落地；ADT 对照与 128 MiB RAM 分配失败（2026-11-27）

**代码与构建已完成**：

- 新增 `patches/xnu/psyche-data-mount.patch`：在 SystemOS union 之后、exec launchd 之前，
  用 UFS 驱动已有的 `native_ram_block_volume_seed()` 按 `data-uuid` 查找 **NativeUfsBlock**
  窗口，复用 owner-Data 的 APFS 参数挂载 `/private/var`，并校验设备号、文件系统类型和
  可写状态。这里只借用它的 UUID→UFS IOMedia 查询，不启用 RamBlock，也不扩大 root 授权。
- 新增 `patches/xnu/root-auth-unverified.patch` 并进入 series，原来手工应用的 root-auth
  修改不会再因 XNU 重准备而丢失。
- `board.toml` 移除 RamBlock component/archive，加入 `native-ufs-data-ram=1` 和
  `data-uuid=FBADFD4B-359A-44C7-8D82-6D26A4ED1083`。
- `make-kernel.sh` 显式保持 `XNU_OWNER_DATA_MOUNT=0`、`XNU_OWNER_BOOT_MANIFEST=0`、
  `XNU_NATIVE_RAM_BLOCK=0`。新内核编译、链接、prelink 全部通过：
  `278fb8ceaca9ee983fe624da65c24a8c3967f248e505966a946d953d6454d52b`。
- porting record 检查恢复为 `psyche: 13 structured areas checked`。

**三轮真机对照**（均只刷 `vendor_boot_b`，未改 `boot_b` 或 userdata）：

| 实验 | kernel / ADT | 结果 |
| --- | --- | --- |
| 新直接挂载版，vendor `843b299d…` | `278fb8ce…` / 重新生成，`packed_data_ramdisk=false` | 停在 `NATIVE_UFS dma: attempt=0`，未到 Data 钩子 |
| 旧内核对照，vendor `29f9136c…` | `597500ba…` / 重新生成，同样 false + Data args | 同一位置卡住；排除“只有新内核才触发” |
| 旧内核旧 ADT，vendor `0cb79540…` | `597500ba…` / 原始 `af50ce05…`，只改 Data args | 越过 DMA，找到并 prepare 三个窗口，发布 SystemOS；最后 **128 MiB Data RAM copy allocation failed** |

第三轮的内核和 ADT 已逐字节验证与恢复版一致，所以 **Data 启动参数本身不是早期 DMA
卡死的充分条件**。前两轮共同变化是重新生成的 ADT（并且关掉了 PackedRAMDisk 占位），
因此先把 `packed_data_ramdisk` 恢复为 `true`，保留已知可用的 loader 交接形状；payload
仍然不传 `--data-ramdisk`。ADT 每次还有随机 seed，严格说还需下一轮确认该字段，
不能宣称已经完全定位到唯一 bit。

第三轮同时证明旧内核 + 旧 ADT + Data args 能走到窗口发布，但当前 RAM 覆盖层在发布
SystemOS 后无法分配一整块 128 MiB：

```text
WINDOWS found=3 prepared=3 published=1 bytes=8000000
NativeUfs: published SystemOS
NATIVE_UFS data window: 134217728-byte RAM copy allocation failed
```

**当前未完成**：新的 `PSYCHE-DATA mount status=0` 尚未在真机出现，`/private/var`
还没有验证为 rw APFS。下一轮按顺序：

1. 用 `packed_data_ramdisk=true` 重新打包 `278fb8ce…`，验证新内核 + 新 ADT 能否越过早期 DMA。
2. 把 Data RAM 覆盖层的一次性 128 MiB `IOMalloc` 改成分页/分段 backing（或证明一个安全的
   更早分配点）；不要重新打开 `XNU_NATIVE_RAM_BLOCK` 或 owner-Data 旧路径。
3. RAM overlay 成功后再验证 Data UUID 查询、`PSYCHE-DATA mount status=0`，以及 launchd
   是否越过原来的 `mount[3] exit status 66`。
4. 另记一个 host 侧债务：`scripts/add-data-window.py` 复制旧窗口 SHA 时用了
   `row[80:112]`，manifest digest 实际在 `row[56:88]`。当前未校验路径不消费该字段，
   不影响本轮启动，但下次重新生成 userdata 前必须修正并核验，不能拿现有 digest 做签名输入。

**恢复与实验产物**：

- 原始 launchd-only 恢复包：`build/recovery/597500ba/`，vendor SHA
  `f3a43ba7e9c1a379b817499eaabdba7b32fb4908a5da9ed2814f6f2ce41c2051`。
- 新直接挂载版：`build/experiments/278fb8ce/`。
- 第三轮 vendor：`UniXNU/out/vendor_boot-5975-newargs-oldadt.img`。
- 本次结束时设备停在 Data RAM allocation failure；回 fastboot 后恢复：
  `fastboot flash vendor_boot_b build/recovery/597500ba/vendor_boot.img && fastboot reboot`。

### 12.55 稀疏 Data + boot-manifest 越过 mount 66；launchd 到 amfi[47]（2026-11-30）

第一轮用 `packed_data_ramdisk=true` 和新内核重打包后，早期 `DMA allocation` 卡死消失，
证明上一轮 ADT 重生成时关掉 PackedRAMDisk 占位是回归点之一。旧内核 + 原 ADT 的对照
也能走到窗口发布。

**稀疏 Data 覆盖层**已实现并上机：

- `NativeUfsBlock` 不再一次性 `IOMalloc(128 MiB)`；只分配 32768 个页指针，APFS 第一次
  写某页时才分配 4 KiB，未写页直接走 UFS 读取。
- 读写由 `ramLock` 串行化，完整落到 `patches/ufs-psyche-launchd.patch`；
  `prepare-native-ufs-probe.py` 现在会先应用完整补丁，再执行旧的幂等 board 修改。
- 新内核 `6cee45c924f6de5f57f65fe5029f50eabd0b0997d3bc693d928498e7bcc0a2be`，
  稀疏镜像 `vendor_boot-data-sparse.img` SHA
  `6fcc21f1fae2cf1fb6f5c79c5f23dd83bb9cf1213d2834d1ed61c73923d14c29`。

**第一次上机**仍出现旧的 `mount[3] exit status 66` / 缺 `/filesystem/fstab`，说明
Data 写路径已经通过，但 launchd mount phase 仍缺 `/chosen/boot-manifest-hash`。
board 增加 development-only、48 字节的：

```toml
[adt.chosen.bytes]
boot-manifest-hash = "<SHA384('PsycheBringup.BootSet.v1\\0')>"
```

这不是签名，也不认证任何东西。重新打包后的镜像
`vendor_boot-data-sparse-manifest.img` SHA
`d57200272b631f38674313f2f3dcb4c064a3b7d411c9c7737402dc3bbc358de0`。

**第二次上机**：

- 不再出现 `mount[3] exit status 66`、`DT_get_fstab_entries` 或 coredump error 2；
- UFS progress 从约 28k 涨到 70k 以上；
- launchd 已运行到 `amfi[47]`，说明 mount phase 已越过，Data hook 没有任何 panic；
- 截取到的最后输出是 `NATIVE_UFS scsi progress=70656`，此后没有 panic 文本。

`psyche_data_prepare()` 对任何查找、mount、只读或身份错误都会 panic；本次没有 panic，
且用户态已经继续启动，所以可判定 **Data 直接挂载返回 0**，`/private/var` 为可写 APFS。
早段 `PSYCHE-DATA` 行没有被拍照保存，下一次启动应在串口/persistent log 或 throttle 后的
最终屏上补齐显式证据。

**当前停点含义未定**：70k 后无更多屏显，可能是下一个用户态服务依赖（无 SEP 时最可能
是 AppleKeyStore/keybagd/usermanagerd），也可能系统已经继续启动但没有任何显示驱动，
所以屏幕停在最后一条内核日志。下一步按代价：

1. 把 `RootCommands.h` 的 `scsi progress` 从每 64 条降到每 4096 条，重启后让最后一屏
   显示真正的用户态错误，而不是被进度行刷掉。
2. 接入 `AppleKeyStoreState`（component/archive、`sheng-aks=1`、`offline-key-events=1`）
   并提供 board 的 `native_aks_device_id`；这一步只做软件 key wrapping，不等于安全存储。
3. 之后才是显示/GPU 路径；当前 UEFI GOP 只提供固件画面，没有 XNU 显示驱动，不能把
   “屏幕停在日志”直接当成 boot 失败。

### 12.56 诊断镜像就绪（throttle / exit log / bootlog）；manifest digest 债务修复

本节记录 §12.55 之后完成的准备工作：三个诊断补丁已进 series，镜像已构建但**都还没上机**。

**新增两个内核补丁**（`patches/xnu/series` 末尾，干净树重建会复现）：

| 补丁 | 位置 | 作用 |
| --- | --- | --- |
| `psyche-exit-log.patch` | `kern_exit.c`，`proc_prepareexit` 前 | 每个进程退出打一行 `PSYCHE-EXIT pid= name= status=` |
| `psyche-bootlog.patch` | `bsd_init.c`，`psyche_ufs_root_start()` 之后 | 跨复位保留内核日志 |

`psyche-bootlog` 的机制：用驱动已有的持久窗口 API（`native_ufs_store_open/read/write/sync`，
需要 `data-persist=2`，窗口在 userdata 尾部、flashed root 之后）开 16 MiB 的 store，
起一个内核线程每 5 s 把 `msgbuf` 尾部拷进两个 64 KiB 槽（按 seq 交替写，带 `PSYB` 头），
本次启动开始时先读回 seq 最大的一槽并打印 `PSYCHE-BOOTLOG previous seq=…`，
所以看门狗复位/手动重启后仍能看到上一次的末尾。写路径受 `hostInWindow()` 二次校验，
不会写到窗口之外；`IOSleep(15000)` 是给面板留出看上一份日志的时间。

**驱动侧**：`RootCommands.h` 的 `scsi progress` 从每 64 条降到每 **4096** 条
（在 `patches/ufs-psyche-launchd.patch` 里），最后一屏不会再被进度行刷掉。
`prepare-native-ufs-probe.py` 现在先幂等应用完整板级驱动补丁（`git apply --reverse --check`
通过就跳过），再做旧的定点修改；在组装树的 feed 上 reverse-check 通过，说明两者一致。

**已构建、待上机**：

| 实验 | kernel | payload sha256 | vendor_boot |
| --- | --- | --- | --- |
| throttle | `3be436ad…` | `8d00a8e3…` | `UniXNU/out/vendor_boot-data-throttle.img`（`d330929b…`） |
| exit log（+ panic off 变体） | `386b9f23…` | `304d5b06…` / `4451ce59…` | `vendor_boot-data-exitlog{,-panicoff}.img`（`27b02a4d…`） |
| bootlog | `cbca0338…` | `2ef9a015…` | `vendor_boot-data-bootlog.img`（`0a9c1ed6…`） |

bootlog 版内核同时带 exit log 和 throttle（`strings` 里 `PSYCHE-BOOTLOG` ×2、`PSYCHE-EXIT` ×1、
`scsi progress` ×1），所以**下一次刷机直接用 bootlog 这一版**，一次启动可以同时得到：
限流后的最后一屏、`amfi[47]` 之后的进程退出记录，以及复位后回放的上一次日志尾部。

```sh
fastboot flash vendor_boot_b UniXNU/out/vendor_boot-data-bootlog.img
fastboot reboot
```

（`boot_b` 仍是 UEFI 镜像，userdata 不用动；`board.toml` 已带 `data-persist=2` 与
`native-ufs-data-ram=1`，两者不抢同一个 store 窗口。）

**host 侧债务已还**：`add-data-window.py` 原来用 `row[80:112]` 复制已有窗口的 digest，
实际只拷到了 32 字节 digest 的最后 8 字节（`80..88`），其余填 0。清单条目布局是
`name[32] offset[8] size[8] block[4] flags[4] sha256[32] reserved[40]`，digest 在
**`row[56:88]`**。已改成正确区间，并加了一条“digest 全 0 就报错”的检查。

用源 `userdata-root.img` 的 manifest 核对后，把已生成的 `build/userdata-root-data.img`
就地修复（只写前 4 KiB）：OS `e5634d04…`、SystemOS `b4908cde…`、Data `1a5ca1c6…`，
manifest sha256 `7b88a1d3…`，文件大小不变（旧头备份在
`/tmp/opencode/userdata-root-data.header.orig`）。设备里仍是修复前的 manifest；未校验路径
不消费该字段，不影响启动，下次重刷 userdata 会带上正确 digest。

### 12.57 用户态全面启动：从 `amfi[47]` 到 `UMD_INIT` persona 循环（2026-12-03）

本次用 `vendor_boot-procdump.img`（§12.56 末尾构建，未上机过的那版）上机。它同时带
`scsi progress` 限流（每 4096 条）、`PSYCHE-EXIT`、`PSYCHE-BOOTLOG`、`PSYCHE-EXEC`（execlog）
和 `PSYCHE-PROC`，所以一屏能看到完整启动序列。

**刷入内容**

| 分区 | 镜像 |
| --- | --- |
| `boot_b` | `UniXNU/out/psyche/ipados-17.7.11-21H461/psyche/boot/boot.img`（UEFI，`fc63f594…`） |
| `vendor_boot_b` | `UniXNU/out/vendor_boot-procdump.img` |
| `userdata` | `build/userdata-root-data.img`，9,516,875,776 B，三窗口，digest 已修正（§12.56） |

`board.toml` 的 kernel args 含 `psyche-bootlog=1 psyche-execlog=1 psyche-procdump=1`；镜像里
`PSYCHE-PROC` ×2、`PSYCHE-EXIT` ×1、`PSYCHE-BOOTLOG` ×2、`scsi progress` ×1 已用 `strings` 核对。

**结果：越过了之前所有的停点**

- UFS 进度一路涨到 `NATIVE_UFS scsi progress=102400` 且仍在继续（对照：§12.55 是 70656，
  上一次 sparse-manifest 起步停在 63868）——**内核与存储全程存活，没有 panic**；
- 用户态大批守护进程成功 `exec`：`watchdogd`、`UserEventAgent`、`containermanagerd`、
  `AppleCredentialManagerDaemon`、`rapportd`、`thermalmonitord`、`notifyd`、`driverkitd`、
  `sleepd`、`configd`、`remoted`、`keybagd`、`amfid`、`DumpPanic`、`mobiletimerd`、`timed`、
  `ptpd`、`intersprox`、`fairplayd`、`eventd`、`logd`、`distnoted`、`axassetsd`、`powerd`、
  `containermanagerd_system`、`ReportCrash`、`MobileGestaltHelper`、`runningboardd`、
  `accountsd`、`routined`、`umd`；
- `amfi` 对 DYLD shared region 的 unnest 提示（`amfi[46] triggered unnest …`）属于正常日志。

**两个已定位的失败点**

| 进程 | 退出状态 | 含义 |
| --- | --- | --- |
| `IOMFB_FDR_Loader` | `status=0x100` | 没有 IOMFB（显示/GPU）驱动，符合当前进度 |
| `watchdogd` | `status=0x5` | 退出后由 launchd 重新拉起（pid 51 → 94），暂未见连带影响 |

**现象：`umd` 的 persona 重建循环**

`UMD_INIT` 反复打印同一段：

```text
UMD_INIT: PersonaID:99 is already loaded to kernel, skipping..
UMD_INIT: PersonaID:199 is already loaded to kernel, skipping..
UMD_INIT: userToBoot is 501
UMD_INIT: Skipping the registration of the exclaves writable storage
UMD_INIT: No personas for user B64B52ED-436C-432F-8762-6DDB8A612D61B found, creating new set of default personas
UMD_INIT: Creating new persona with ID:1000 ... Created Personal Persona Successfully
UMD_INIT: Creating System Persona
UMD_INIT: Allocating kernel persona for System/Default PersonaID:100
... 回到开头
```

关键点在 `No personas for user <UUID> found`：每一轮都认为用户没有 persona，于是重建。
两个候选根因，按怀疑程度排序：

1. **稀疏 Data 覆盖层的 read-after-write 不成立**（§12.55 引入的 write-only 4 KiB 页）。
   persona/用户库写在 `/private/var`，如果读路径没有先查覆盖层（或某些对齐/长度组合绕过它），
   读回来是 UFS 上的旧内容 → 每轮都"找不到"。§12.55 的"Data 可写"是从"没有 panic"推断的，
   从来没有一次显式的写后读校验。
2. **缺少 `opendirectoryd`**：本次 `PSYCHE-EXEC` 列表里没有它。umd 持久化用户记录依赖 OD
   （dslocal），缺了它用户名/UUID 每轮都是新的，现象同样是"每轮重建"。

**下一步（按代价排序）**

1. 判据：看每批 `UMD_INIT` 之前是否紧跟 `PSYCHE-EXEC … /usr/libexec/umd`，以及是否存在
   `PSYCHE-EXIT pid=… name=umd…`；再用 `PSYCHE-PROC` 看 umd 的 pid 是否在变。
   - pid 在变 → launchd respawn 循环（umd 退出）
   - pid 不变 → umd 自己在内部重试
2. 给 Data 加写后读自检：在 `psyche_data_prepare()` 之后往 Data 窗口写 4 KiB 魔数、`sync`、
   读回比对，打印 `PSYCHE-DATA raw ok|mismatch off=…`。这一条能直接判定候选根因 1，也是后面
   所有用户态工作的前提。
3. 重启一次观察 `No personas for user <UUID>` 里的 UUID 是否变化：变了说明用户库没有落盘
   （持久化问题）；不变却仍"找不到"则指向读路径/覆盖层。

### 12.57.1 备用刷写路径：recovery 注入 adb key + 设备侧 `dd`

这次重新刷 9.5 GB 的 `userdata` 时，原来的 fastboot 路径全部走不通，记录下来避免重复踩：

- **bootloader 的 `fastboot flash userdata`**：一上来就 `Fetching super (offset=0, size=100000)`
  → `remote: 'unknown command'`。这台 ABL 不实现 `fetch`，fastboot 37 拿不到 super 元数据就放弃。
- **fastbootd 拒绝 sparse**：`fastboot flash` 一个纯 `CRAW` 块的 sparse 镜像（16 MiB，`metadata`
  分区，`total_blks` 与分区一致）仍然 `FAILED (remote: 'Invalid argument')`；对照同一分区写 16 MiB
  裸镜像成功。因此 `-S` 分块（fastboot 会自己转 sparse）也一起失效，无法用"分块 + 偏移"刷大分区。
- **主机侧 mmap**：`fastboot` 映射整个 9.5 GB 文件，在这台 23 GB / zram 已满的机器上两次把
  opencode 守护进程 OOM 掉（`systemd-run --scope -p MemoryHigh=2G` 也不行：进程卡在
  `__mem_cgroup_handle_over_high`，2 GiB 后再无进展）。

可行路径（实测 39 MB/s、235 s、全量 sha256 一致）：

1. 取 PixelOS recovery 的 `vendor_boot.img`，解出 ramdisk（gzip cpio），把
   `~/.android/adbkey.pub` 写成 **常规文件** `/adb_keys`（原来是 symlink 到
   `/product/etc/security/adb_keys`，recovery 里那个路径不可用），并把 `prop.default` 的
   `ro.adb.secure=1` 改成 `0`；
2. **重打包必须 `cpio --owner 0:0 --reproducible`**。不指定属主时文件变成 `1000:1000`，
   Android init 起不来，表现是 recovery 无限重启（踩过一次）；
3. 重写 vendor_boot v3 头（`vendor_ramdisk_size`），page 对齐后接上原 dtb；无需 AVB（设备已解锁）；
4. 刷 `boot_b` = PixelOS `boot.img`、`vendor_boot_b` = 上面的镜像，`fastboot reboot recovery`；
5. `adb shell 'dd of=/dev/block/by-name/userdata bs=1M' < build/userdata-root-data.img`，
   主机只做流转发；写完 `sync`，再 `adb exec-out 'dd if=… bs=1M count=9076' | sha256sum`
   与主机侧 `dd iflag=direct | sha256sum` 比对（本次 `a4adad1a…` 一致）。

注意：`fastboot reboot fastboot` 在本机第一次经常回落到 bootloader（`is-userspace: no`），
再执行一次即可进入 fastbootd。
