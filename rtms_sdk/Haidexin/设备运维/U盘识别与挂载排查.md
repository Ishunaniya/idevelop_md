# RK3568 U 盘识别与挂载排查

## 先看系统有没有识别

登录设备后运行一条命令，同时看磁盘类型和挂载点。

```sh
lsblk -o NAME,TRAN,SIZE,MOUNTPOINTS
```

- 出现 `TRAN=usb` 的磁盘，例如 `sda`，说明系统已经识别出 USB 块设备。
- `MOUNTPOINTS` 有路径，说明对应设备或分区已经挂载。已出现磁盘但挂载点为空，继续看[文件系统和挂载](#已识别磁盘但未挂载)。
- 只有 `mmcblk0` 等本机存储时，当前没有识别到 U 盘块设备。

## 插入后仍看不到磁盘

先运行 `dmesg -w`，再插入 U 盘，只看插入后新出现的日志。看完按 `Ctrl+C` 退出，然后再次运行 `lsblk`。`lsusb -t` 可核对 USB 树里有没有 `Mass Storage`。

| 新出现的现象 | 查到哪一层 |
| --- | --- |
| 没有新的 USB 日志 | 这次未看到 USB 插入或枚举事件，可换接口或用已知可用的 U 盘复测。 |
| 出现 USB 插入日志，但 `lsblk` 仍没有多出磁盘 | 内核已收到 USB 事件，继续查是否枚举成 `Mass Storage`，以及后续有没有错误。 |
| 出现 `USB Mass Storage` 或 `Attached SCSI removable disk`，且 `lsblk` 出现磁盘 | 已识别存储设备，接着看文件系统和挂载点。 |

## 已识别磁盘但未挂载

用下列命令核对文件系统类型和实际挂载点。把 `/dev/sda1` 换成 `lsblk` 显示有文件系统的盘或分区，例如文件系统直接建在磁盘上时用 `/dev/sda`。

```sh
lsblk -o NAME,TRAN,SIZE,FSTYPE,MOUNTPOINTS
findmnt -n -S /dev/sda1 -o SOURCE,TARGET,FSTYPE
```

- `FSTYPE` 为空时，本次未探测到文件系统类型，先核对盘和分区。
- `FSTYPE` 有值但 `findmnt` 无输出，说明当前没有该分区的挂载记录。此时查自动挂载服务的状态和日志。
- `findmnt` 有输出时，`TARGET` 就是实际访问路径。

```sh
systemctl status mount_usb.service --no-pager
journalctl -b -u mount_usb.service -n 30 --no-pager
```

服务处于 `active` 只表示服务正在运行。U 盘是否已挂载以 `lsblk` 或 `findmnt` 的结果为准。

## 查看分区、挂载类型和剩余空间

| 命令 | 看什么 |
| --- | --- |
| `fdisk -l` | 查看磁盘容量、分区表和分区名。看到 `/dev/sda` 和 `/dev/sda1`，说明系统能读到磁盘和分区表。 |
| `df -T` | 查看已挂载文件系统的类型和挂载点。找 U 盘对应的 `/mnt/udisk` 这一行。 |
| `df -h` | 查看已挂载文件系统的总容量、已用和可用空间。现场的 `/dev/sda1` 显示总容量约 118G、可用约 36G，挂载点为 `/mnt/udisk`。 |

`fdisk -l` 显示的 `7 HPFS/NTFS/exFAT` 是分区类型。要确认盘上实际是 NTFS 还是 exFAT，用 `lsblk -f` 看该分区的 `FSTYPE`。

## exFAT 挂载现场记录

`topeet` 运行 Ubuntu 24.04 ARM64，内核缺少原生 exFAT 支持。现场安装了 `exfat-fuse`，并将 `/sbin/mount.exfat` 链接到 `/sbin/mount.exfat-fuse`。原有的 `mount_usb.service` 随后将 Lenovo SX1 128G 的 `/dev/sda1` 挂载到 `/mnt/udisk`，可以列出 `App` 和 `Work` 目录。

用下面的命令核对挂载点并查看目录。

~~~sh
findmnt /mnt/udisk
ls -lah /mnt/udisk
~~~

USB 日志若出现反复断开或 `error -71`，先按[插入后仍看不到磁盘](#插入后仍看不到磁盘)排查连接。

## Windows 交接共享中的 exFAT 离线包

共享目录 `海德馨交接-20261013/软件版本/2026-12-23/` 收录 `haidexin-exfat-support_1.0.0_arm64.deb` 和安装说明。包为 Ubuntu 24.04 ARM64 准备，依赖 `libc6 (>= 2.38)`，自带 exFAT FUSE 辅助程序和私有 `libfuse3`。安装脚本在设备已有 `mount.exfat` 或检测到原生 exFAT 支持时跳过创建挂载辅助链接。

2026 年 12 月 24 日完成了该 DEB 的只读解包核对。上面的现场记录来自此前直接安装 `exfat-fuse` 的设备。这份离线包仍需在目标镜像上验证安装、自动挂载和卸载。U 盘实际挂载后，以 `findmnt` 和目录可读结果为准。若用于整包升级，另需确认匹配车型、升级日志和重启后的应用版本。[交接报告的运维资料](../交接/海德馨项目交接核验报告.md#other-files) · [OTA 脚本核验](../交接/海德馨项目交接核验报告.md#ota)

## 本机未插盘时的基准

2026 年 12 月 23 日在 `topeet`（`192.168.2.51`）确认当时没有插 U 盘。`lsblk` 只显示内置 eMMC `mmcblk0` 及其分区、`mmcblk0boot0`、`mmcblk0boot1` 和 `zram0`，根文件系统挂载在 `mmcblk0p6`。`lsusb -t` 没有存储设备，`mount_usb.service` 处于运行状态。此记录用于和实际插入后的输出对照。
