# 13 — Roamlink 260605 历史部署包

本机证据来自 `/home/tronlong/lyp/code/tools/a_roamlink_package/nortms` 的四个 260605 归档及其同名展开目录。该目录没有独立 Git 基线，使用归档 SHA-256 固定内容。每包内 `dial_1.29.10`、`roamlink/RBMaster`、`network.ini`、`install_update.sh`、`start_check_network`、`check_network.sh` 的哈希均与同名展开文件一致。

| 归档基名，扩展名 .tar.gz | SHA-256 |
| --- | --- |
| `roamlink_deploy_by_license_state_OTA_260605` | `714dbf4595714b3c66612ef03d9d843c8178ed75fb6a1746a28f17c53d167c75` |
| `roamlink_deploy_by_license_state_U_260605` | `ae7dbd96aaea750bbb37435765da132dad54fa979e062c081c0303f8c0f46504` |
| `roamlink_deploy_factory_guard_OTA_260605` | `4102b528ad66b836b1295d88d5f768cb5ae221ce89851be0f3dcacf4793b4b08` |
| `roamlink_deploy_factory_guard_U_260605` | `29d908252ed320892548ea290b7ce9eaee9c8002b59e03d10010963047c24ea6` |

四个包的 `dial_1.29.10` SHA-256 均为 `4a0d74e2c9e9d5c0d60b7b0264310ef6103b7e23330af46be46720bac620d2d3`，与固件提交 `1c71a4614ce6664bddc261f1dc0f821b5e315d02:dial` 一致。该提交的版本宏为 1.29.10。四个包的 RBMaster 均为 ARM EABI5 动态 ELF，SHA-256 为 `d7f76be0d22a8700da0233df565c67fafada08e9fa437252f1e27fb2de714649`。本地证据可核对这两个可执行文件，RBMaster 实现源码尚缺。

## 两类监督路径

| 包系列 | 脚本源码证据 |
| --- | --- |
| by_license_state | `check_network.sh:18–23` 设置 `/usr/dial/dial`、30 秒间隔和 PID 文件。 `:33–62` 首次未发现进程则启动，后续按完整程序路径执行 `pgrep -f` 并在缺失时重启。所谓 crash 日志由 PID 文件存在与否决定，未读取进程退出码。 |
| by_license_state | 取 OTA 的 `install_update.sh:56–72`，已有部署的普通升级替换 dial、看门狗脚本和策略配置并重启。 `:127–151` 的完整安装涉及 rc5 启动链，安装 `start_check_network`，并尝试屏蔽原厂 `check_dial` 调用。 `start_check_network:6–25` 调用 start-stop-daemon 管理 `/usrdata/check_network.sh`。 |
| factory_guard | OTA 的 `install_update.sh:65–71` 普通升级替换 dial 和策略文件。 `:112–140` 完整安装保留原厂拨号启动机制的路径，由原厂组件承担保活，安装分支不部署此包内的 `check_network.sh`。原厂 `check_dial` 的设备脚本尚缺。 |
| factory_guard | 归档中确有旧版 `check_network.sh`。 `:27–76` 会碰 AT、切换标志和 RBMaster 控制端口，`:91–171` 含 license 与通道监控代码。仅从归档存在该成员无法断定安装后会执行。 |

各系列的 OTA 版在脚本中设置 `FORCE_INSTALL=0`，U 版为 1。由分支可见重装会清理旧组件与证书备份。仅对历史归档成员和展开脚本做了只读核对，运行 `sh -n` 检查四包中的三种脚本共 12 项，均退出 0。未执行安装、重启、AT 操作及进程控制。

## 和 e4930fd 的关系

当前固件的 `dail_start_data_call()` 会在 Init 失败后主动退出 0，以外部保活重新拉起为预期。旧包的 by_license_state 脚本按进程存在性判断，与退出状态的取值无关。factory_guard 脚本则依赖原厂的启动和监督行为，当前设备情况要以对应原厂脚本和实际启动记录为准。

历史包的二进制和版本与本组 1.29.18 核验基线不同。它提供具体的旧监督机制及交付文件证据。要确定 1.29.18 的部署实况，需要同版整包清单和哈希，以及设备上的活跃 init 脚本、看门狗进程及实际 dial 的哈希。
