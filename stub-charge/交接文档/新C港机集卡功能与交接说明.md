# stub-charge 功能与交接说明

源码目录名是 `stub-charge-2`，进程名是 `stub-charge`。版本以 `app/version/version.c` 为准，当前 **1.0.2.0**（仓库根目录 `README.md` 仍写 `v1.0.0.0`，以源码为准）。

它是电动工程机械 T-Box 上的充电业务进程，源码位于 `rootcloud-stp-sdk` 的 `erk-plugins/plugins/scp-adapter/tools/stub-charge-2`，与搅拌车、冷藏车等 stub 并列，由 scp-adapter 拉起。

它做两件事：

- 把车上的 CAN 工况、定位、VIN、蜂窝信号强度交给云端 SCP
- 把云端的预约充电、充电结果、充电桩状态转成 CAN / J1939 报文发给整车

SDK 同目录还有三份点表压缩包：电动堆高机、电动重叉、电动正面吊。运行时生效的是工作目录下的 `Pointsheet_info1.json`（机型 `EV`，schema `1`，点表版本 `6`）。

## 在系统里的位置

```mermaid
flowchart LR
  Cloud["云端 SCP"] <-->|"stub-linker<br/>11216 收令 / 11215 回令 / 11225 工况"| Stub["stub-charge"]
  Stub <-->|"nanomsg 本机"| MCU["T-Box MCU"]
  MCU <-->|"CAN0"| Vehicle["整车 VCU / BMS"]
```

`stub.ini`：

```ini
[stub]
enabled=true
name=stub-charge
param=
```

CMake 工程名 `stub-charge`，安装到 `tools/stub-charge/`，同目录带上 `stub.ini`、`app_info.ini`、`Pointsheet_info1.json`。

依赖：`e2fsprogs`、`cjson`、`nanomsg`、`libcbor`、`collections-c`、`stub-linker`、`libev`，以及 `rcpv4-utils`、`erk-log`、`erk-utils`、`uuid`。

## 进程模型

| 线程 | 作用 |
|---|---|
| 主线程 | `stub_run` 收 SCP 订阅消息；`run_pub_tasks` 跑周期任务 |
| 消息线程 `stub_sub_msg_thread` | 消化 SCP 消息队列，并把待发消息回给 SCP |
| nanomsg 线程 `nn_sock_recv_thread` | `nn_poll` 收 CAN / GPS / MCU / 网络 / 命令应答 |

`SIGUSR1` 轮换日志级别，并写入 `/tmp/stub-charge.ini` 的 `[log] level`。`SIGUSR2` 置 `running=false` 后退出。

日志：`/tmp/stub-charge.log`，单文件上限 2 MB。默认级别 `ERK_LEVEL_ERROR`，启动时从 `/tmp/stub-charge.ini` 读上次级别。

## 通信地址

与 SCP（stub-linker，定义在 `stub-charge.h`）：

| 方向 | 地址 | 句柄 | 用途 |
|---|---|---|---|
| 订阅命令 | `tcp://127.0.0.1:11216` | `handle_sub_cmd` | 心跳、联网状态、版本、云端指令 |
| 发布命令 | `tcp://127.0.0.1:11215` | `handle_pub_cmd` | 心跳、定位、事件、指令应答、版本广播、设备参数请求 |
| 发布数据 | `tcp://127.0.0.1:11225` | `handle_pub_data` | 点表工况 `data_table`、过滤属性 `filter_table` |

SCP 入站只处理四个 topic：`heartbeat`、`network_metric`、`version`、`cmd_dev`。其余记错误后丢弃。

与 MCU（nanomsg，全部 `tcp://127.0.0.1`，定义在 `src/nn-sock/nn-sock.h`）：

| 端口 | 模式 | 内容 |
|---|---|---|
| 16002 / 16003 | SUB | CAN0 / CAN1 收 |
| 26002 / 26003 | PUB | CAN0 / CAN1 发。充电、授时、桩状态实际只用 CAN0 |
| 16005 | SUB | GPS JSON |
| 38000 | REQ | MCU 信息（读 `mcu` 的 `main_ver` / `sub_ver`） |
| 38001 | REQ | 蜂窝 `csq` |
| 16008 | SUB | MCU 命令应答。回调是空的，不处理 |
| 26008 | PUB | 给 MCU 授时，命令字 `CMD_TIME_SET = 100` |

## 周期任务

主循环里的任务表（`stub-charge.c`）：

| 周期 | 任务 | 行为 |
|---|---|---|
| 500 ms | `send_charge_station_status` | `chg_sta_stat_send_cnt > 0` 时在 CAN `0x98EEFF01` 发一帧并减计数 |
| 1 s | `report_condition_info` | 过滤属性：经纬度、`EV_VIN`、`GPRS_SigStrength` |
| 1 s | `report_scp_msg` | 按点表组 `data_table` 上报 |
| 2 s | `req_tbox_info` | 向 38000 要 MCU 版本，向 38001 要 CSQ |
| 5 s | `stub_cmd_charge_req_task` | 有待发充电请求时，用 J1939 BAM 从 CAN0 重发，直到整车应答 |
| 10 s | `send_time` | CAN `0x98EFFF00` 广播本地时间 |
| 30 s | `set_tbox_info` | `network_connected` 为真时，用 `CMD_TIME_SET` 给 MCU 授时 |
| 180 s | `broadcast_stub_version` | 向 SCP 广播模块名、版本、UUID |
| 180 s | `request_dev_info` | 请求平台下发设备参数（整车编码）。已请求且未超时，或已应答，则跳过 |
| 180 s | `request_stub_heartbeat` | 发 keep-alive。距上次对应应答超过 180 s 记 SCP 离线 |
| 180 s | `request_stub_network_status` | 请求默认出口联网状态 |

待发队列 `list_msg_caches` 上限 1024，超出丢掉最旧一条。

## 云端指令到整车

入口是 `on_stub_msg_cmd_dev`（`app/stub-core/stub-cmd/stub-cmd.c`）。报文头 `type` 必须是 `custom` 或 `reset`，否则直接丢弃。业务只实现了 `custom`。

充电类指令先组一帧二进制，挂到唯一的 `j1939_req` 上。5 秒任务调用 `j1939_req_bam`：

1. 先发 TP.CM `0x98ECFF00`，控制字节 `0x20`（BAM），带总长度、包数、PGN
2. 再发 TP.DT `0x98EBFF00`，每包 7 字节，不足补 `0xFF`

请求不主动清除，每 5 秒重发，直到整车用 `0x98EDFF00`、DLC 8、前 3 字节 PGN 与请求相同的帧应答。`data[3]` 非 0 回云端 code `0`，为 0 回 code `1`。应答后清掉待发请求。同一时刻只保留一条请求，新指令覆盖旧的，被覆盖的那条不会回云端。

载荷都是 1 字节对齐的结构体（`stub-cmd-internal.c`）。字符串按字段宽度截断，不足部分为 0。

| 云端 `data.type` | PGN | 载荷 |
|---|---|---|
| `charge_notice` | `0x1FF01` | VIN 14 + 别名 7 + 桩号 21 + `deadline` u32 + 电量百分比×10（u16） |
| `charge_complete` | `0x1FF02` | VIN 14 + 别名 7 + 桩号 21 |
| `charge_warning` | `0x1FF03` | VIN 14 + 别名 7 + 桩号 21 + `deadline` u32 |
| `equipment_auth_failed` | `0x1FF04` | VIN 14 + 别名 7 + 桩号 21 |
| `start_charge_failed` | `0x1FF05` | VIN 14 + 别名 7 + 桩号 21 |
| `cancel_reservation` | `0x1FF06` | 42 字节保留，内容为空 |
| `charge_station_status` | 不走 J1939 | 见下 |
| `vehicleParam` | 不走 CAN | 见下 |

`charge_notice`、`charge_warning` 缺 `vin` / `vin_alias` / `station` / `deadline`（notice 还缺 `percentage`）时只打错误日志，不回云端。`charge_complete`、`equipment_auth_failed`、`start_charge_failed` 同样缺字段时不回云端。

### 充电桩状态

`charge_station_status` 的 `data.status` 必须是数组。每一项是数字且 `<= 3` 时写入 `chg_sta_stat[i]`（取值 0、1、2、3）；不是数字或大于 3 记 `0xFF`。写完把 `chg_sta_stat_send_cnt` 置 10，并立刻以 code `0` 应答。

随后 500 ms 任务连发 10 帧，CAN ID `0x98EEFF01`，DLC 8。16 个桩状态按半字节打包：`data[i] = stat[2*i] | (stat[2*i+1] << 4)`。

### 整车编码

`type=vehicleParam`，且 `data.action=set`、`data.type=vehicleCode` 时，把字符串写到 `/opt/vehicle_code`（x86_64 构建写 `/tmp/vehicle_code`），成功回 code `0`。`action` 不是 `set`，或值为空，回 code `3`。其它 `vehicleParam` 子类型打警告后仍回 code `0`。

启动时读该文件到 `vehicle_code`。之后只保存，不参与充电组包，也不上报。

### 整车主动取消预约

CAN ID `0x98EEFF00`、DLC 8、前 3 字节 PGN 为 `0x1FF07` 时，`data[3]` 作为 `cmd_req`。首次收到、命令值变化、或距上次上报超过 5 秒，才向 SCP 发事件（topic `event_dev`）：

- `type = custom`
- `event_type = charge_cancel`
- `events[0].param.cmd_req` 为该字节

### 时间广播

`send_time` 每 10 秒发 CAN `0x98EFFF00`，DLC 8：

| 字节 | 内容 |
|---|---|
| 0–1 | 年，相对 1990 的小端偏移。本地年 `<= 90` 时发 0 |
| 2 | 月（`tm_mon + 1`） |
| 3 | 日 |
| 4 | 时 |
| 5 | 分 |
| 6 | 秒 |
| 7 | `0xFF` |

## 车上数据到云端

### 点表工况

`app/scp/scp.c` 启动时读工作目录 `Pointsheet_info1.json`。当前文件头：

```json
{ "mver": "EV", "sver": 1, "pver": 6, "mtyp": 1 }
```

场景名：`work`、`power_on`、`drive`、`idle`。点名以 `VCU_BMS_*`、`VCU_YB_*` 为主。规则按 CAN ID 做哈希，总线号（CAN0 = 0，CAN1 = 1）选规则表。每个点用偏移、长度、字节序、有符号、比例 `sc`、偏移量 `pofs` 算出工程值。

1 秒任务组 `properties` / `type=data_table`，发到 11225。上报判定：

- 该点还没收到过 CAN，不上
- `udif != 0`：相对上次上报值的变化小于 `udif` 则不上（字符串类型不算阈值）
- `udif == 0`：距上次上报未到 `period`（来自点表 `scems`）则不上

原始 CAN 透传函数 `report_raw_can_msg` 还在，`nn-recv.c` 里的调用已注释，当前不上原始报文。

### 过滤属性

`report_condition_info` 每秒发 `properties` / `type=filter_table`（topic `data_filter_data`，走 11215 的发布队列）：

| 属性 | 条件 |
|---|---|
| `latitude` / `longitude` | 值不为 0 |
| `EV_VIN` | VIN 三帧收齐（`vin_map == 0x07`） |
| `GPRS_SigStrength` | 始终带，值为最近一次 CSQ |

### VIN

CAN ID `0x98E1F3EF`。`data[0]` 是帧序号：

| 序号 | 拷贝 |
|---|---|
| 0 | `data[1..7]` → `vin[0..6]`，置 bit0 |
| 1 | `data[1..7]` → `vin[7..13]`，置 bit1 |
| 2 | `data[1..3]` → `vin[14..16]`，置 bit2 |

三帧收齐（`vin_map == 0x07`）后不再更新。`vin[32]` 未写结尾 0 的处理依赖 calloc 清零，17 字节正好落在缓冲内。

### GPS

订阅 16005，JSON 路径 `location_info`：`lat`、`lon`、`used_nsat`、`velocity`、`accuracy`、`altitude`、`direction`、`view_nsat`、`mode`、`snr`、`antenna_valid`。解析成功后立刻发一条 `type=tbox`、内层 `type=GPS` 的定位报文（topic `data_location`，直接走 11215）。经纬度为 0 时仍发，数值保持 0。方位角、磁偏角固定填 0，磁偏方向固定 `E`，指示模式固定 `A`。

### MCU 与信号

- MCU：请求体 `{"ts":...,"status":{"io":["mcu"]}}`。应答里 `status.io[]` 中 `dev=mcu` 的 `main_ver<<8 | sub_ver` 存入 `mcu_ver`。只保存，不上报，也不参与其它逻辑。
- 网络：请求体 `{"ts":...,"status":{"network":["cellular"]}}`。读 `status.network.cellular.csq`。
- SCP 联网：180 秒请求 `network_metric`。默认出口 `status` 为 `connected` 时 `network_connected=true`，30 秒任务才给 MCU 授时。

## 版本与身份

`app/version/version.c`：

| 项 | 值 |
|---|---|
| 进程名 | `stub-charge` |
| 版本 | `1.0.2.0` |
| 程序 ID | `886a93de-d894-11ef-826d-0f2a6b2ed454` |
| 程序编码 | 工作目录 `app_info.ini` 的 `[program] program_code`；缺失或为空时用 `RC2016DEFF01LXXYAA55C27AAF1016D6` |

启动写两个文件，供同插件的 `stub-version` 收台账：

- `/tmp/stub-charge.ver`：`program_name`、`program_id`、`program_code`、`version`
- `/tmp/pointsheet.ver`：程序名固定写 `pointsheet`，版本串为 `mver.sver.pver`，当前点表是 `EV.1.6`。`mver` 为空则不写

每 180 秒再向 SCP 广播一次模块版本（topic `version`）。

## 源码地图

| 路径 | 职责 |
|---|---|
| `stub-charge.c` | 进程入口、周期任务、三路 stub 连接 |
| `app/stub-core/stub-handler` | SCP 消息入队、分发、出队发送 |
| `app/stub-core/stub-cmd` | 云端指令解析、充电载荷、指令应答 |
| `app/j1939-app` | BAM 组包与待发请求槽 |
| `app/output` | 时间广播、充电桩状态外发 |
| `app/nn-recv` / `app/nn-send` | CAN / GPS / MCU / CSQ 收发与业务解析 |
| `src/nn-sock` | nanomsg 端口与收线程 |
| `app/scp` | 点表加载、CAN 解码、`data_table` 组包 |
| `app/report` | 过滤属性、定位、取消预约事件；原始 CAN 透传未启用 |
| `app/config` | 日志级别、整车编码文件 |
| `app/version` | 版本号、`.ver` 文件、版本广播 |
| `app/stub-core/stub-heartbeat` | SCP 心跳 |
| `app/stub-core/stub-network-metric` | SCP 联网状态 |

## 交接时要注意

- 目录叫 `stub-charge-2`，进程、`stub.ini` 的 `name`、日志、版本文件都叫 `stub-charge`。
- `vehicle_code`、`mcu_ver` 只存不用。
- `stub_cmd_charge_rep` 是空函数。充电结果只在收到 `0x98EDFF00` 时回云端。缺字段的充电指令不回云端。
- 充电指令是单槽。上一条还没收到整车应答时，新指令覆盖旧请求，旧请求不会回失败。
- 桩状态、时间广播、J1939 BAM 都只发 CAN0。
- 原始 CAN 不上云。点表换型时替换工作目录的 `Pointsheet_info1.json`，启动时重新加载；`/tmp/pointsheet.ver` 会跟着 `mver.sver.pver` 变。
