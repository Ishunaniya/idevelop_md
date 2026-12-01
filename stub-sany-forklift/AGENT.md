# stub-sany-forklift 仓库工作指南

## 工作区与核验基线

- 源码仓库为 `/home/tronlong/lyp/code/stub-sany-forklift`。本指南和现有分析文档位于 `/home/tronlong/lyp/perCode/idevelop_md/stub-sany-forklift`。查询源码版本、状态和差异时使用 `git -C /home/tronlong/lyp/code/stub-sany-forklift`。
- 初始化时核对的是源码分支 `tpad-lock-cmd`、提交 `fec98f6a7a6a33496ef8ed573fde47b179913202`，工作树干净。程序自报版本为 `1.1.4.0`，来自 `stub_ro_version_*()`。切换分支或更新代码后，重新核对受影响的协议与行为。
- 当前分支上的关键变化可从 `c416f05`（锁机错误处理和本地注入）、`42ec8d7`（点表与 SCP 状态处理）、`fec98f6`（SKES 工时里程 IPC）开始追踪。本地 `master` 当时在 `d46ef28`。跨分支查阅旧资料时先确认版本。
- 以当前 checkout 的 C 文件、`CMakeLists.txt` 和 `Pointsheet_info1.json` 为准。引用静态行为时给出文件和函数。涉及设备启动、对端行为或平台落库时，补充相应环境的证据。

## 仓库入口

这是 Linux 上的 RTMS 叉车 Stub。它通过本地 nanomsg 端点接收 CAN、GPS、MCU 数据以及 SKES 工时和里程，通过 stub-linker 向本地适配器发送工况和设备信息，并处理来自适配器的设备参数及锁机状态交互。CMake 工程名、可执行文件名和 `stub.ini` 中的模块名均为 `stub-forklift`。

| 文件 | 从哪里入手 |
| --- | --- |
| `stub-sany-forklift.c` | `main()`、`stub_ro_new()`、`connect_nn_sock()`、`stub_ro_release()` 管理进程和连接。`stub_ro_handle_t` 持有 socket、队列、点表、GPS、MCU、锁机及 IPC 状态。具体链路见下文。 |
| `data_process.c` / `data_process.h` | `load_pointsheet_json()` 加载规则，`parse_common_msg()` 查找规则，`set_common_data_item()` 解码并更新点位。`data_process_mng_t`、`data_rule_t` 和 `data_item_t` 描述状态。 |
| `nn_sock.c` / `nn_sock.h` | TCP PUB、SUB、REQ 连接和 IPC PULL 绑定。端口、CAN 封装结构、CMD 标签与结构定义。 |
| `Pointsheet_info1.json` | 当前部署点表。修改点位时按 `dev[].slot`、规则 `val` 和具体 `pts[]` 检查所有受影响的项。 |
| `CMakeLists.txt` | 依赖、目标、`STUB_TEST_INJECT` 开关、安装和 RPATH。 |
| `stub.ini` / `material_code.ini` | 前者登记模块，后者以 `[code] material_code` 提供 TBox 物料编码。二者与点表一同安装。 |
| `README.md` / `.gitignore` | 项目简述和 Git 忽略规则。源码目录的 `md/` 被忽略，以其中文档辅助理解历史背景。 |

## 构建与安装

- `CMakeLists.txt` 声明最低 CMake 版本 `2.8`，将构建类型设为 `Release`，追加 `-std=c99`，并把根目录的 `.c` 编入单个可执行目标。`STUB_TEST_INJECT` 默认 `OFF`，`TEST_GPS` 是源码条件宏。非 `x86_64` 的配置会额外添加 `lib/sany_forklift/armv7-a` 搜索路径。
- `find_package(... REQUIRED)` 使用 SDK 提供的包配置。依赖为 `e2fsprogs-git 1.44.4`、`cjson-git 1.7.15`、`nanomsg-git 1.1.5`、`libcbor-git 0.10.2`、`collections-c-git 0.0.1`、`zlib-git 1.3.1`、`libev-git 4.33`。目标还链接 `rcpv4-utils_static`、`erk-log`、`erk-utils`、`stub-linker_static`、`uuid`、`pthread`、`rt` 和 `dl`。ERK、RCPv4 和 stub-linker 的头文件及库来自外部 SDK，链接输入须匹配目标架构。
- 默认主机探测中，CMake 配置成功，编译在 `rcpv4-utils/uthash.h` 和 `erk/erk-log.h` 处停止。补齐 SDK 后，独立 C99 编译还需要为 `data_process.c` 和 `nn_sock.c` 提供 GNU/POSIX 声明。下列本机命令使用 `-D_GNU_SOURCE`。
- SCP Adapter 使用此依赖时，将仓库复制到 `/home/tronlong/lyp/code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/tools/stub-sany-forklift`，并以该副本作为 CMake 源目录配置和编译。开始前核对副本的提交与工作树状态；上一级 `CMakeLists.txt` 当前未登记该子目录。

刷新 SDK 副本时，普通 `cp` 会留下目标目录里源仓库没有的旧文件。先删除目标 `stub-sany-forklift` 目录，再复制新副本；这会丢弃目标目录原有内容和本地修改。只删除这个子目录，不要删除整个 `tools`。

```bash
set -eu
src=/home/tronlong/lyp/code/stub-sany-forklift
dst=/home/tronlong/lyp/code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/tools/stub-sany-forklift
test -d "$src"
rm -rf -- "$dst"
cp -a -- "$src" "$dst"
test -f "$dst/CMakeLists.txt"
git -C "$dst" rev-parse --short HEAD
```

在本机使用已编译的 AArch64 SDK 库和 RK3576 Buildroot 工具链复现，可在 Bash 执行以下命令。设备构建应采用对应固件的工具链及同架构依赖。需要验证本地注入编译时，为另一个构建目录启用 `-DSTUB_TEST_INJECT=ON`。

```bash
src=/home/tronlong/lyp/code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/tools/stub-sany-forklift
sdk=/home/tronlong/lyp/code/rootcloud-stp-sdk
cross_bin=/home/tronlong/RK3576/rk3576_linux6.1_release/buildroot/output/rockchip_rk3576/host/bin/aarch64-buildroot-linux-gnu
build_dir=$(mktemp -d /tmp/stub-forklift-build.XXXXXX)
packages=()
for name in e2fsprogs cjson nanomsg libcbor collections-c zlib libev; do
  packages+=("-D${name}-git_DIR=$sdk/build/erk-3rd-party/${name}-git")
done
cmake -S "$src" -B "$build_dir" \
  -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 \
  -DCMAKE_C_COMPILER="$cross_bin-gcc" -DCMAKE_CXX_COMPILER="$cross_bin-g++" \
  "${packages[@]}" \
  "-DCMAKE_C_FLAGS=-D_GNU_SOURCE -I$sdk/erk-core/include -I$sdk/build/install/stub-linker-0.0.1/include" \
  "-DCMAKE_EXE_LINKER_FLAGS=-L$sdk/build/erk-core/rcpv4-utils -L$sdk/build/erk-core/erk-log -L$sdk/build/erk-core/erk-utils -L$sdk/build/install/stub-linker-0.0.1/lib" &&
  cmake --build "$build_dir" --target stub-forklift -j 2
```

`cmake --install "$build_dir" --prefix <暂存目录>` 会将二进制、两个 INI 和点表安装到该前缀下的 `tools/stub-forklift/`。CMake 使用 `$ORIGIN` 相对路径寻找运行库。部署或复现启动时保留目录布局，确认外部库及服务已就绪，并使进程工作目录可以读取相对路径 `Pointsheet_info1.json` 和 `material_code.ini`。TBox ID 来自 `/opt/conf.ini` 的 `[dev] id`。点表读取失败只记日志，连接初始化失败会使 `stub_ro_new()` 失败。以 `main()` 和 `stub_ro_new()` 为准。

## 本地连接

以下方向均从 Stub 观察。TCP 地址均为 `127.0.0.1`，Stub 发起连接。工作线程在七个输入 socket 上 `nn_poll()`，包含三路 CAN、GPS、MCU REQ 响应、CMD SUB 和 SKES PULL。

| 端口或路径 | Stub 侧角色与数据 |
| --- | --- |
| TCP `16002`、`16003`、`16004` | `NN_SUB` 接收 CAN0、CAN1、CAN2 的 `can_frame_t` 批数据。 |
| TCP `26002`、`26003`、`26004` | 建立 CAN0、CAN1、CAN2 对应的 `NN_PUB`。当前 Stub 代码没有用这三个 socket 发送数据。 |
| TCP `16005` | `NN_SUB` 接收 GPS JSON，读取 `location_info`。`gps_frame_t` 用于保存解析后的状态。 |
| TCP `16008` / `26008` | `NN_SUB` 接收 CMD 回包，`NN_PUB` 发送 MCU CMD 请求。 |
| TCP `38000` | `NN_REQ` 查询外设状态，读取 `status.io` 中 `dev == "mcu"` 的 ACC、供电电压和版本。 |
| `ipc:///tmp/skes-workmeter.ipc` | Stub 以 `NN_PULL` 绑定。对端以 `NN_PUSH` 连接，传输累计工时及里程 JSON。 |
| TCP `11216` / `11215` / `11225` | stub-linker RAW SUB 接收适配器消息，两个 RAW PUB 分别发布控制侧消息和设备数据。 |

`PERIPHERAL_SUB_PORT`（`16012`）只在 `nn_sock.h` 中定义，当前不参与连接。TCP 端口、消息格式和对端转发规则改动时同步查阅实际固件所用 io_mng、SCP/DTP 适配器版本。本机参考路径见末节。

## 进程、定时任务与消息路由

- `main()` 初始化日志、信号、`stub_ro_new()`，启动 libev 定时线程，约两秒后启动 nanomsg 接收线程。主循环调用 `stub_run()`、`run_pub_tasks()`、`handle_stub_msgs()` 和 `handle_msg_caches()`，每轮休眠约 10 ms。
- 主循环每 10 秒调度 GPS 两类上报、DTP 点表上报、计数日志、网络状态查询、协议版本查询和锁机密码查询。有效密码或协议版本响应会停止对应查询。每 180 秒调度模块版本广播、心跳、整车信息查询和部件信息上报。具体任务还会检查各自的前置条件。
- `timer_task_thread()` 每秒调用 `timer_task()` 推进锁机状态机，每六次回调查询锁机状态和 MCU 信息。同步 MCU 时间的定时器在 60 秒后首次触发，随后每 600 秒触发。在默认网络端点显示 `connected` 或 `/tmp/ql_time_set_flag` 存在时发送系统时间，载荷单位为秒。
- `on_stub_msg_received()` 复制数据进 `list_stub_msgs`，`do_handle_stub_msg()` 按心跳、版本、网络指标、锁机、设备命令、设备信息、设备通知分发。收到消息会将 `soi.is_online` 置真，匹配的心跳响应更新单调时间 `soi.ts`，心跳任务在距该时间达到 300 秒时标记离线。`on_stub_msg_version()` 解析到协议版本响应后会设置 `protocol_version_responsed`，版本不匹配时同时记错误。`handle_msg_caches()` 当前会继续尝试发送队列中的回复，每条尝试一次后释放。
- `push_msg()` 的发送缓存上限阈值为 1024，满时先移除队首。锁机、通用命令及 OTA 主题优先插入队首。当前分发器没有 OTA 处理分支，`do_config_action_request()` 也没有调用点。CAN 原始数据、DTP、GPS 等上报有直接调用 `stub_msg_reply()` 的路径。
- `get_tick_count()` 使用 `CLOCK_MONOTONIC` 毫秒，供定时和超时判断。报文时间戳使用实时时钟。改变时钟处理时，应分别核对时钟校准、超时与报文时间。

## CAN、点表与设备上报

- `handle_can_msg()` 按 `sizeof(can_frame_t)` 切分批数据。AArch64 编译探针核对了结构共 20 字节、`data` 从第 8 字节开始、`timestamp` 在第 16 字节。点表按原始 `frame.can_id` 查找，输入是整个 `&frame`，`ofs` 从结构起点计位。点表和 `0x31B` 专项解析先执行，随后构造 `stub_topic_type_data_dev_raw_data`。原始转发会筛掉高四位大于 `0x9` 的帧，对扩展帧掩掉标志位，并使用 Stub 的实时时钟填充 `ts`。验证线格式时一并核对对端布局、DLC、CAN 标志位和点表偏移。
- 当前点表为 `mver=SRF`、`sver=4`、`pver=8`、`mtyp=1`。递归统计得到 `slot=0` 和 `slot=1` 各有 65 条顶层报文规则、317 个点位。运行时有三路 CAN，当前点表未配置 `slot=2`，该路仍可走原始 CAN 转发。
- 加载器使用 `dev[].slot`、`msg[]`、`val`、`rls[]` 和 `pts[]` 构建按 CAN 通道分开的哈希规则。子规则用 `ofs / 8` 和 `len / 8` 取字节区间后比较 `val`。点位根据 `ofs`、`len` 和 `bo` 取值，数值用 `原始值 × sc + pofs`，有符号值先按补码处理。`ptyp` 决定 DTP 的 `int32`、`boolean`、`double` 或 `string`。`udif` 会读入结构，当前上报判断使用 `time_rcv != 0`。点表的 `sce`、`scems` 未被本加载器消费。
- `report_dtp_msg()` 经 `iterate_data_rule()`、`check_data_item_value_json()` 构造 `properties` / `data_table`，发布到 `stub_topic_type_data_dev_data`。非空表的 `index` 和 `channel_id` 取 `slot + 1`。点位包括 `ts`、`index`、`name`、`data_type`、`value`，`ts` 使用组包时间，普通 CAN 点位保留已收过的值。
- `parse_0x31B_msg()` 组装软件版本和 VIN，`add_extra_info_to_dtp()` 在 CAN0 对应表追加 `St0001`（106）、`St0002`（107）及 `Nu0013`（61，正的 `pwr_volt × 0.001`）。点表在 CAN0、CAN1 各有一路 `0x318` → `Nu0013`，与追加的 MCU 供电电压来源一并核对。当前追加电压的路径没有去重。
- `parse_gps_info()` 从 `location_info` 取 `lat`、`lon`、`used_nsat`、`velocity`、`altitude`。`report_location()` 向控制侧 `stub_topic_type_data_location` 发送 `tbox` / `GPS`，`report_condition_info()` 向数据侧 `stub_topic_type_data_filter_data` 发送经纬度 `filter_table`。这两个路径各自缓存最后一组非全零坐标。
- `request_dev_info()` 发出 `req_dev_param_info`。`on_stub_msg_cmd_dev()` 接受 `custom` / `reset` 型命令头，`do_pdk_run_vehicle_param_command()` 在 `vehicleParam` 的 `set` 路径接收 `vehicleCode` 与 `VIN`。`engineModelCode` 和 `t4Hj` 当前回复成功，设置逻辑为占位。`report_dev_info()` 检查整车编号及 TBox ID 后，向 `stub_topic_type_info_dev` 发送 `parts_info`，程序条目包含 TBox、Stub，以及满足版本条件时的 MCU 和点表。`vehicle code is empty` 出自该路径。`on_stub_msg_info_dev()`、`on_stub_msg_notify_dev()` 当前只记录消息。部件上报有周期判断，但当前源码没有更新 `ecu_info_report_ts`。

## SKES 累计工时与里程

- 入口为 `connect_nn_sock()` → `pull_server_new()` → `nn_recv_thread()` → `handle_workmeter_msg()`，输出为 `iterate_data_rule()` → `add_workmeter_to_dtp()`。Stub 在绑定前清理 IPC 文件，`stub_ro_release()` 中关闭 PULL socket 并删除路径。与设备联调时校对端点归属、运行实例数量和启动方式。源码中的 `stub_ro_release()` 有初始化失败调用点，`main()` 正常运行是无限循环，当前没有注册退出信号清理路径。
- 输入字段为 `version`、`session`、`seq`、`work_hours`、`mileage`。协议约定 `version=1`、36 字符会话标识及递增序号，工时和里程为 `0..0xFFFFFF` 的原始累计值。接收实现检查 `version->valueint`、会话字符串长度、序号非负以及两项数值范围，再将数值转成无符号整数。若改校验，注意当前仅对会话字符串检查长度，序号来自 cJSON 的 `double`，转换前未检查整数性和上界。它只保留当前会话的序号，收到不同会话时接受其起始序号。
- 接收值和组包快照均由 `workmeter_mutex` 保护。最近一次接受后的单调时间差 `<= 30000` ms 时，从 CAN0 对应的表中移除 59/60 并插入 `Nu0011`（59，工时）与 `Nu0012`（60，里程），均以 `double` 类型上报。专用样本缺失或超过阈值时，沿用该表中已有的 CAN 点位，或者在从未采集到 CAN 值时省略。CAN1 的 59/60 由其自身点表规则和已收样本决定。
- 本机 SKES 在 `73661c3` 的 `SkesQtBridge::Init()` 建立 `NN_PUSH`，`Refresh0x31cFrame()` 同时准备 CAN `0x31C` 的累计值并调用 `PublishWorkmeter()`。首个样本和变化样本在刷新时触发，值不变时按约 10 秒保活。`work_hours` 对应 `0x31C` 的 Byte0–2 累计总工时，`mileage` 对应 Byte3–5，Byte6–7 是单独的显示工时。实际设备使用的 SKES 实现需按固件版本确认。 [SKES 发送端](/home/tronlong/lyp/code/skes/skes-apps/skes-dataengine/vehicles/forklift/skes_qt_bridge.cc:2750)
- `received SKES workmeter` 表示 Stub 接受了样本，`DTP includes SKES workmeter` 表示样本已进入 DTP 组包流程。确认发出与平台落库还需对应的适配器和平台证据。

## 锁机与解锁状态流

- SCP 锁机入口位于 `on_stub_msg_lock_dev()`。`lock` / `unlock` 从正文读取 `lock` 和 `level`，`set` 由 `parse_lock_cmd_to_pdk_lock_cmd()` 读取 `TboxParameterSet` 的 `lockEnable.remote`，当前只接受 1（绑定）和 2（解绑）。当前执行分支支持绑定、解绑、一级锁、二级锁和解锁。三级锁会在 `do_run_lock_cmd_internal()` 报 `unsupported lock level` 并回复参数错误，源码内测试用例注释中的“预期超时”已过时。
- `do_save_lock_cmd_info()` 将指令放入最多 1000 项的待执行列表，入队期限约 30 秒。`handle_cmd_timeout()` 每秒推进单条 `current_lci`，执行时设 60 秒期限，实际超时判定再加 10 秒。`send_lock_msg()` 依赖 `request_lock_passwd()` 已通过 CMD 通道取得有效密码。
- `handle_cmd_msg()` 处理 `CMD_TAG_PASS_RD`（200）、`CMD_TAG_LOCK`（202）和 `CMD_TAG_LOCK_STATUS_REPLY`（204）。状态包更新 `current_binded`、`current_locked`、`current_level`，由定时器比较目标状态，再经 `do_reply_lock_cmd_response_from_cache()` 回复 `stub_topic_type_lock_dev`。明确拒绝时，接收线程可直接清除当前指令并构造失败回复。状态包里的 `lock_result` 当前只用于日志。
- `cmd_request_t` 和 `cmd_reply_t` 均在 `nn_sock.h`。AArch64 上两个结构的正文偏移均为 12 字节。当前 `handle_cmd_msg()` 按 `cmd_request_t` 读取回包，分支判断使用 `cmd_tag` 和 `cmd_len`。修改时检查实际包长、`pid` 和 `cmd_idx` 关联、密码回包判定以及代理与 Stub 的协议版本。`on_stub_msg_lock_dev()` 在待执行队列达上限时当前回复 `lock_error_success` 和队列上限描述，排查时同时读取状态码及描述。

## 并发、失败和资源边界

| 路径 | 当前源码可核对的行为 |
| --- | --- |
| 跨线程队列与状态 | 通用互斥锁覆盖 `list_stub_msgs` 的入队和取出。锁机队列、`current_lci` 和发送缓存分别跨主循环、定时线程或接收线程访问，相关操作未统一使用该锁。普通 CAN 点位与 GPS 状态也跨接收和上报线程使用。工时快照使用独立的 `workmeter_mutex`。 |
| 接收和发送错误 | `nn_recv_thread()` 遇到 `nn_poll()` 返回 `-1` 直接结束，主循环没有重启该线程的路径。`report_dtp_msg()` 在 `stub_msg_reply()` 后写 `post dtp msg` 日志，未检查其返回值。该日志用于定位已尝试发送的报文。 |
| 清理范围 | `stub_ro_release()` 销毁收发消息队列并释放 `current_lci`。它没有遍历锁机待执行队列和点表规则，也没有等待工作线程退出。现有 TCP nanomsg 句柄在该函数使用 `close()`，工时 PULL 使用 `nn_close()`。调整退出和失败回滚时，沿初始化顺序核对资源归属。 |

## 验证与排查入口

| 改动范围 | 对应核验 |
| --- | --- |
| 基础构建与安装 | 保存实际 CMake 配置和编译结果，检查产物架构与安装文件。当前仓库未注册 CTest 用例，`ctest --test-dir <构建目录> -N` 得到 `Total Tests: 0`。 |
| 点表和 CAN | 同时检查 JSON 规则、真实帧结构、通道与扩展帧标志、符号与缩放，分别观察原始 CAN 主题和点表 DTP。对新增点位检查同一 `channel_id` 内的索引。 |
| GPS、部件、SCP 与 MCU | 按主题和端口查看输入及输出。设备信息核对 `vehicleCode`、TBox ID 和各版本来源。时间同步同时核对网络指标、标志文件以及秒和毫秒的边界。 |
| SKES 工时里程 | 在具备对端的环境检查正确样本、重复或倒序序号、新会话、超时、CAN0 点位去重和 CAN1 独立行为。依次记录 IPC 接收、DTP 组包和适配器接收。 |
| 锁机、解锁及退出 | 用测试台架或模拟对端核对正常、拒绝、无密码、排队、超时和状态变化。`-DSTUB_TEST_INJECT=ON` 编译后才注册 `SIGUSR2`，用待处理标记在下次 libev 回调送入同一锁机处理入口。测试数组有八条，单个回调只消费一次标记。 |

`/tmp/stub-forklift.log` 是源码配置的日志路径，`init_log()` 设置文件大小阈值为 2 MiB。`/tmp/stub-forklift.ini` 的 `[log] level` 可设日志级别，`SIGUSR1` 循环切换并尝试持久化级别。源码注释提到 `/tmp/stub-forklift.pid`，实际 PID 文件由部署启动方式决定，查目标设备的脚本或服务定义。

- **构建**已在独立临时目录复跑本指南命令，默认与 `STUB_TEST_INJECT=ON` 均成功构建 AArch64 产物，并核对了默认构建的四个安装文件。
- **点表解码**已用 QEMU 在 AArch64 上调用当前 `load_pointsheet_json()` 和 `parse_common_msg()`。`0x31C` 样本在 CAN0、CAN1 都得到 59=1193046、60=11259375，在 CAN2 无匹配规则。
- **工时里程**已用 QEMU 和进程内 nanomsg PUSH/PULL 调用实际接收与组包函数。无样本及超时均回退 CAN 值，递增序号和新会话被接受，重复或倒序序号、无效 JSON、越界值保持上次有效结果。CAN0 每个点位只出现一次，CAN1 保持自己的 CAN 值。该验证使用临时探针，超时通过设置接收时间触发。
- **联调范围**仍需验证设备启动、CAN 硬件、实车锁机、跨进程 SKES IPC，以及适配器和云端的收报与落库。

## 按任务打开的参考资料

- **IPC 联调**时打开工作区 [工时里程 IPC 说明](docs/WORKMETER_IPC.md)，结合 `handle_workmeter_msg()` 和 `add_workmeter_to_dtp()` 复核当前实现。
- **历史分析**时打开工作区 [源码分析报告](docs/stub-sany-forklift分析报告.md)。其中有旧版函数和流程分析，遇到周期、点表、锁机或构建细节以当前源码为依据。
- **SKES 的 CAN 范围**相关任务打开工作区 [SKES CAN 报文分析](docs/skes_dataengine_can_analysis.md)。其中表格使用另一个点表文件，核对本仓库规则时使用当前的 `Pointsheet_info1.json`。
- **TCP 对端或固件构建**相关任务可从本机 SDK 的 [io_mng.h](/home/tronlong/lyp/code/rtms_sdk/apps/io_mng/src/io_mng/io_mng.h)、[SCP 适配器配置](/home/tronlong/lyp/code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/plugin.json)、[DTP 适配器配置](/home/tronlong/lyp/code/rootcloud-stp-sdk/erk-plugins/plugins/dtp-adapter/plugin.json) 及 [SDK 构建说明](/home/tronlong/lyp/code/rootcloud-stp-sdk/README.md) 追踪，再确认目标固件使用的版本。
