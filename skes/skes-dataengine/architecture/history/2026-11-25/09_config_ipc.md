# 09 — 配置、Modbus 和通用 IPC

基线为生产 `skes-dataengine` 的 `73661c3`。本篇跟踪 profile 的首次装配、CAN 和 Modbus 映射配置、Modbus 二进制帧、普通消息和告警订阅，以及已编译的状态 REP 查询实现。跨进程端口总览见 [01 主程序](01_main.md)，CAN 通用解码见 [02 CAN](02_can.md)，Qt 命令与属性发布见 [04 Qt 桥接](04_skes_qt_bridge.md)。

## 一、发布配置与装配

### （A）启动入口及 profile 键

`sep.ini` 启用 `vehicleDataEngine` 并以 `run.sh` 为 `cmd`，`run.sh` 先进入其所在目录，再将参数传给程序。叉车编译默认使用 `profiles/forklift/vehicle_profile.json`，无叉车宏时默认 `vehicle_profile.json`，`argv[1]` 可指定其他文件。各相对配置路径直接按进程当前目录解析，传入另一目录里的 profile 不会重定位其内的相对路径。`LoadProfile` 打不开或解析失败返回空 JSON，`main` 遇到 `.empty()` 直接 `-1`。它不检查非空根节点是否为对象，后续 `.value()` 仍可能因根类型或字段类型错误抛异常。见 `sep.ini:1`、`run.sh:56`、`main.cc:54`、`main.cc:68`、`main.cc:228`。

| 配置键 | 叉车仓库值和使用位置 |
| --- | --- |
| `_comment`、`vehicle_type`、`vehicle_name` | 前两项为说明和车型元数据，`vehicle_name=叉车` 用于启动日志。运行时处理器由下面的两个工厂键选择。`profiles/forklift/vehicle_profile.json:2`、`main.cc:232`。 |
| `can_protocol`、`display_bridge` | `forklift_vcu_v1`、`skes_v1`。由 `CanHandlerFactory::Create`、`DisplayBridgeFactory::Create` 读取，未知键返回空指针，主程序报错回收。`can/can_handler_factory.cc:42`、`can/display_bridge_factory.cc:38`、`main.cc:332`、`main.cc:359`。 |
| `realtime_schema` | `profiles/forklift/realtime_status.json`。`EnsureVehicleDataFileExists` 打开模板后截断重写 `/tmp/realtime_status.json`，再构造状态管理器。复制函数遇到源缺失或目标打不开仅打印并返回，最终是否启动取决于现存目标及管理器初始化。`main.cc:166`、`main.cc:266`、`core/subscriber.h:23`。 |
| `can_config`、`can_urls` | `profiles/forklift/can_config.json`，当前 profile 省略 `can_urls`，故默认两路 `tcp://127.0.0.1:16002/16003`。显式列表要求 1–8 个非空字符串，通道按数组下标编号。`main.cc:235`、`main.cc:257`、`can/can_receiver.cc:39`、`can/can_receiver.h:15`。 |
| `can_same_frame_dedup_interval_ms` | 叉车为 `100`，缺失默认 `0`，只接受 `0–1000` 范围的整数。限频在 CAN 接收路径。`profiles/forklift/vehicle_profile.json:36`、`main.cc:238`。 |
| `modbus_enabled`、`modbus_config`、`sensor_db` | 当前为 `false`、`profiles/forklift/modbus_config.json`、`profiles/forklift/sensor_config.db`。仅启用时加载两种映射来源。启用时若省略路径，分别回到工作目录的 `modbus_config.json`、`sensor_config.db`。`main.cc:279`。 |
| `modbus_urls` | 叉车列四个 `tcp://0.0.0.0:<port>`，端口按 `16006/16007/16030/16031` 排列。启用后要求 1–4 个 URL 并逐项 connect，按下标分配逻辑端口 `0–3`。默认关闭时整个列表均未使用。`profiles/forklift/vehicle_profile.json:17`、`main.cc:296`、`core/subscriber.cc:107`。 |
| `persistent_file` | 保留 `/data/forklift_persistent.json` 字段。此基线的持久化模块使用编译期路径打开 SQLite，并读取旧 JSON 进行迁移，流程见 [07 掉电状态](07_persistent_state.md)。`profiles/forklift/vehicle_profile.json:15`、`core/persistent_state_store.cc:17`。 |
| `skes_pub_url`、`skes_sub_url` | Qt 桥的 `tcp://127.0.0.1:19225/19226`。`can/display_bridge_factory.cc:21`。 |
| `skes_publish_interval_sec`、`skes_full_sync_interval_sec` | Qt 状态发布 `0.5 s`、全量同步 `5.0 s`。`can/display_bridge_factory.cc:24`。 |
| `skes_nano_sub`、`alarm_sub_url` | 普通 `NanoSubscriber` 的 `tcp://127.0.0.1:19226` 和 `tcp://127.0.0.1:5555`。普通订阅与 Qt 命令可连接同一发布端，但分别装配和解析。`main.cc:395`、`main.cc:412`。 |
| `can_cmd_url`、`can0_pub_url`、`can1_pub_url` | 叉车 CAN relay 的 `tcp://127.0.0.1:27000/26002/26003`，生命周期见 [05 CAN 下发](05_can_tx.md)。`main.cc:313`。 |
| `stub_network_request_url`、`stub_network_status_url` | SDK 请求及状态 `tcp://127.0.0.1:11215/11216`。`main.cc:426`。 |
| `gps_sub_url`、`network_query_port`、`network_query_interval` | GPS `tcp://127.0.0.1:16005`，modem 本机 `38001`、常规 `5.0 s`。TCP 固定探测和 MCU 查询地址写在代码里，见 [08 网络和 MCU](08_network_mcu.md)。`main.cc:484`。 |

`LoadStringArray` 要求键存在且是数组，检查数量上限、是否允许空数组，再逐项检查非空字符串。CAN 和 Modbus 调用都使用默认 `allow_empty=false`。字符串协议和连通性由下游决定，部分数组内容已经填入时返回失败，主程序随即退出。见 `main.cc:84`、`main.cc:258`、`main.cc:296`。

### （B）仓库文件和实际内容

| 文件 | 内容和用途 |
| --- | --- |
| `profiles/forklift/vehicle_profile.json` | 叉车启动装配与上述值，CMake 叉车安装项。 |
| `profiles/forklift/realtime_status.json` | 包含 `statusIcons`、`settings`、`chache`，包括系统、主屏、I/O、故障、BMS、RFID、保险丝盒等模板区。用于内存状态初始化，不属于 `/data` 掉电状态。`profiles/forklift/realtime_status.json:2`、`profiles/forklift/realtime_status.json:21`。 |
| `profiles/forklift/can_config.json` | 唯一 `can_rpm`，CAN ID `0x0CF00400`，位偏移 `24`、位宽 `16`，`byte_order=0`、`data_type=0`、比例 `0.125`、物理偏移 `0.0`。`profiles/forklift/can_config.json:3`。 |
| `profiles/forklift/modbus_config.json` | 空 JSON 数组。`profiles/forklift/modbus_config.json:1`。 |
| `profiles/forklift/sensor_config.db` | `git ls-tree -lr 73661c3 profiles` 显示为 0 字节 blob。以 SQLite URI `mode=ro&immutable=1` 查询 `sqlite_master`，结果无表，未写入仓库文件。 |
| `profiles/forklift/config.json` | 示例四项 `temperature`、`humidity`、`noise`、`temperature_channel_4`，功能码 `3`，地址 `100/101/200/300`，位宽都为 `1`。未列入默认生产装配和安装。`profiles/forklift/config.json:3`、`profiles/forklift/config.json:30`、`CMakeLists.txt:209`。 |

CMake 安装前五项到 `apps/vehicleDataEngine/profiles/forklift`。启用当前 profile 的唯一改动若只是把 `modbus_enabled` 改成 `true`，两份映射仍为空，程序在初始化通道前以 `-1` 退出。空 DB 经生产 `sqlite3_open` 打开后，`SELECT ... FROM sensor_config` 仍因无表而在 prepare 阶段失败。见 `CMakeLists.txt:209`、`main.cc:285`、`core/config_loader.cc:134`。

## 二、`config_loader` 配置契约及逐函数

### （A）类型和校验

| 类型或函数 | 实现 |
| --- | --- |
| `SensorMapping` `core/config_loader.h:16` | 保存从站 `uint8_t`、名称、功能码 `uint8_t`、地址和位宽 `uint16_t`、`float` 缩放、`int` 位偏移、`float` 物理偏移、`uint8_t` 数据类型和 `uint16_t` 逻辑端口。缺省缩放为 `1`，数值字段其余默认为 `0`。 |
| `CanDataMapping` `core/config_loader.h:43` | 名称、32 位 CAN ID、两个 16 位位段字段、缩放和物理偏移、`byte_order` 和 `data_type`。`byte_order=0/1` 表示小端/大端。 |
| 两个 `Print()` `core/config_loader.h:29`、`core/config_loader.h:54` | 输出各自的诊断字段，未在生产装配中调用。Modbus 的 `Print()` 省略 `port`，CAN 的省略 `byte_order`。 |
| `ValidBitRange` `core/config_loader.cc:14` | 两类 loader 共用，`length` 必须为 `1–64`、`offset < 64` 且 `offset+length <= 64`。Modbus 的有符号偏移转成 `uint32_t` 后，负值因超范围被拒绝。校验的是已转换的字段。 |
| `ModbusConfigLoader` `core/config_loader.h:65` | `~ModbusConfigLoader` 为默认虚析构，`LoadConfigs() const` 为纯虚接口，工厂可通过基类指针取有效映射及释放派生对象。`core/config_loader.h:69`、`core/config_loader.h:74`。 |

### （B）Modbus 文件、数据库和默认值

| JSON 键 | `ModbusFileConfigLoader::LoadConfigs` 的读取规则 |
| --- | --- |
| `slave_id`、`name` | `slave_id` 缺省 `0`，读取为 `int` 后限制 `0–255`。`name` 缺省空串。`core/config_loader.cc:51`。 |
| `function_code`、`address`、`data_length` | 要求 JSON 数值，分别转 `uint8_t`、`uint16_t`、`uint16_t`。`data_length` 是载荷字段位数。`core/config_loader.cc:62`、`core/config_loader.cc:70`、`core/config_loader.cc:78`。 |
| `scale_factor`、`offset`、`offset_value` | 缺省为 `1.0`、`0`、`0.0`。`offset` 是载荷位偏移，`offset_value` 是换算后叠加的物理偏移。`core/config_loader.cc:86`。 |
| `data_type`、`port` | `data_type` 要求 JSON 数值并转 `uint8_t`。`port` 缺失或非数值时用 `0`，显式值转 `uint16_t`。`core/config_loader.cc:95`、`core/config_loader.cc:103`。 |

- `ModbusFileConfigLoader` 构造仅保存路径。`LoadConfigs` 打不开、JSON 语法有误、根节点非数组时返回空向量。非对象、非法必填数值字段、超范围从站和非法位段逐项跳过。字段 `.value()` 类型转换的异常发生在文件解析 catch 外，若抛出则终止这个来源，前面已收的映射也不会返回。对多数数值字段先窄化再验位段，函数码、端口、类型枚举等没有完整的领域范围校验。见 `core/config_loader.cc:20`、`core/config_loader.cc:23`、`core/config_loader.cc:116`。
- `ModbusDbConfigLoader` 构造仅保存路径。`LoadConfigs` 用 `sqlite3_open` 打开指定路径，以 `SELECT name, function_code, address, data_length, scale_factor, offset, data_type FROM sensor_config` 读取固定列。名称 SQL `NULL` 或位段非法时跳过，`slave_id`、`port`、`offset_value` 保持 `0`，所以当前 DB 映射会走地址加逻辑端口 `0` 的匹配条件。正常路径 finalize statement 后关库。prepare 失败关库并返回空，`sqlite3_step` 遇到非 `SQLITE_ROW` 即结束，已读有效行仍可返回。`sqlite3_open` 失败分支没有关闭 SQLite 可能返回的错误句柄。见 `core/config_loader.cc:131`、`core/config_loader.cc:134`、`core/config_loader.cc:153`。
- `DefaultConfigLoader::LoadConfigs` 用聚合初始化返回单条测试映射。当前 `SensorMapping` 的字段顺序下，`{1, "temperature", 3, 100, 1, 0.1f, 0, 1}` 对应从站 `1`、地址 `100`、1 位、比例 `0.1`、位偏移 `0`、物理偏移 `1.0`，`data_type` 和 `port` 保持 `0`。末尾的 `1` 实际初始化 `offset_value`。见 `core/config_loader.cc:174`、`core/config_loader.h:16`。
- `ModbusConfigLoaderFactory::CreateLoader` 识别 `file/database/default`，按类型创建相应加载器，未知类型抛 `invalid_argument`。`LoadWithPriority` 按调用方给的顺序加载，返回第一份非空结果，空结果或标准异常继续尝试；来源之间没有合并。主程序只传 `{"file", "database"}`。见 `core/config_loader.cc:181`、`core/config_loader.cc:193`、`main.cc:285`。

### （C）CAN 配置的三个加载器

| 函数 | 实际行为和运行位置 |
| --- | --- |
| `CanConfigLoader` 构造及 `LoadConfigs` `core/config_loader.cc:216`、`core/config_loader.cc:219` | 旧文件入口。只在打不开文件时正常返回空，直接读取数组项并打印 JSON 的 `canid`，实际固定 `config.canid=0x123`，未做位段和字节序校验。语法或字段错误可向调用方抛异常。生产无此类调用点。 |
| `CanConfigFileLoader` 构造及 `LoadConfigs` `core/config_loader.cc:258`、`core/config_loader.cc:261` | 当前入口，构造保存文件路径，根节点必须为数组。记录并跳过非对象、非法 ID、越界位段、非法字节序或字段转换异常。保留其他有效映射。整份文件无可用映射时返回空向量。 |
| `CanConfigFileLoader::GetDefaultConfigs` `core/config_loader.cc:352` | 私有示例两条 `vehicle_speed` 和 `engine_temperature`，当前 `LoadConfigs` 未调用。 |
| `CanConfigDbLoader` 构造及 `LoadConfigs` `core/config_loader.cc:358`、`core/config_loader.cc:361` | 查询 `can_data_config(canid,name,offset,length,scale_factor,byte_order,data_type)`，经过 SQLite 数值转换并检查名称非 NULL、位段及字节序，`offset_value` 固定 `0.0`。打开/prepare 失败或无有效行时使用 `GetDefaultConfigs`，逐行读取结束后回收 statement 和数据库。同 Modbus DB loader，打开失败分支未关可能分配的错误句柄。 |
| `CanConfigDbLoader::GetDefaultConfigs` `core/config_loader.cc:402` | 两条示例分别为 `vehicle_speed/0x123/offset 0/length 2/scale 0.1` 与 `engine_temperature/0x124/offset 2/length 2/scale 1.0`，其他数值字段为 `0`。 |
| `CanConfigLoaderFactory::CreateFileLoader`、`CreateDbLoader` `core/config_loader.cc:408`、`core/config_loader.cc:413` | 返回各自路径绑定的 `unique_ptr`，工厂本身不读文件或打开数据库。生产 `ProcessCanMessage` 只调用 `CreateFileLoader`。 |

`CanConfigFileLoader` 的字段分三组。`canid` 接受十六进制字符串（`stoul(..., 16)` 要完整消费且不超过 `UINT32_MAX`）或在 uint32 范围内的 JSON 有符号/无符号整数。`name`、`offset`、`length`、`scale_factor`、`byte_order`、`data_type` 直接转换为目标类型，`offset_value` 可省略为 `0.0`。随后只校验位段和 `byte_order <= 1`，未限制 CAN 标识符一定是标准帧或扩展帧的位宽，也未检查缩放语义和 `data_type` 枚举。见 `core/config_loader.cc:291`、`core/config_loader.cc:295`、`core/config_loader.cc:325`。

CAN 接收线程声明了 `can_data_config.db` 局部路径，后续没有创建 DB loader。空文件结果走 `ReportCanStartup(false)` 并退出，日志虽写 `both file and database`，此路径只尝试文件。`data_parser.h` 中的 `ParseCanData` 仅有声明，当前没有定义或调用点，生产通用解析在 `RealtimeStatusManager::UpdateRealtimeStatusByCan`。见 `can/can_receiver.cc:97`、`can/can_receiver.cc:105`、`core/data_parser.h:36`、`core/realtime_status_manager.cc:753`。

## 三、Modbus 成帧与更新

### （A）消息数据布局和管理对象

`core/modbus_frame.h:11` 定义应用间传送的 `ModbusFrame`。当前成员排列在生产 ABI 对应 16 字节，收端以 `sizeof(ModbusFrame)` 拆包和 `memcpy`，没有独立 packing 声明或静态布局断言。前部两个 16 位字段随编译目标的结构体表示，`data[8]` 的业务位段另按解析器的字节拼接规则解释。

| 当前 ABI 字节偏移 | 字段 |
| --- | --- |
| `0`、`1` | `slave_id`、`function_code`，各 1 字节。 |
| `2–3`、`4–5` | `read_address`、`read_quantity`，各为本机 `uint16_t`。 |
| `6–7` | `reserve[2]`，当前没有解释。 |
| `8–15` | `data[8]`，映射的 64 位载荷。 |

`ChannelState` 包含 `ev_io`、`nn_sub_sock`、`com_rx` 和遗留 `com_lost`。`ClientManager` 保存有效 loop、长度最多 4 的通道数组和配置向量，`debug` 当前未控制接收日志。`subscriber.cc` 导出的 `sensor_last_update`、`status_cache` 是遗留全局，实际新鲜度由 `RealtimeStatusManager::sensor_last_update_` 在状态锁内维护。`BACKUP_VEHICLE_REALTIME_STATUS_PATH` 保留旧路径名，启动模板来源由 profile 决定。见 `core/subscriber.h:20`、`core/subscriber.h:31`、`core/subscriber.h:43`、`core/subscriber.cc:15`、`core/realtime_status_manager.cc:1909`。

### （B）`subscriber` 生命周期与数据入口

| 函数 | 调用链和错误处理 |
| --- | --- |
| `PrintFrame` `core/subscriber.cc:21` | 输出从站、功能码、读地址、寄存器数量以及 `data[8]` 的完整十六进制内容。可选 Modbus 开启后，每个收到的完整帧都会调用。 |
| `InitializeChannel` `core/subscriber.cc:34` | 打开 `AF_SP/NN_SUB`，订阅空前缀、connect URL、取 `NN_RCVFD`，成功返回 fd。中途失败关已创建 socket 后返回 `-1`，失败项的成员句柄没有显式重置。 |
| `InitializeChannels` `core/subscriber.cc:71` | URL 数量 `1–4`，逐项成功后将 fd 注册到 `EV_READ` 并递增 `channel_count`。任一项失败停止先前已注册的 watcher 并关闭对应 socket。调用前要求没有活动通道，loop 在初始化和关闭期间有效。 |
| `CloseChannels` `core/subscriber.cc:91` | 按 `channel_count` 逐项停止 watcher、关闭并置 `-1`，最后将数量归零。它处理已计入的几个通道，当前失败项的 socket 已由单通道初始化分支关闭。 |
| `ComCallback` `core/subscriber.cc:110` | 从 `ev_userdata(loop)` 取 `ClientManager`，按 watcher fd 找通道。未知 fd 打印错误返回。用 `NN_DONTWAIT/NN_MSG` 取一条消息，零长度或负返回丢弃，按 `floor(received / sizeof(ModbusFrame))` 拆完整帧，记录并忽略余尾字节。每帧复制到本地结构，打印后调用状态管理器，按物理连接的数组下标给逻辑端口 `0–3`。`com_rx` 计完整输入帧，未要求匹配业务映射，`com_lost` 未更新。末尾释放 nanomsg buffer。 |

主程序 `InitializeChannels` 成功才调用 `InitSensorStatusToFile`，以每个映射名为键填入 `0`、写 `/tmp/SensorStatus`，打开失败时没有重试或改变启动状态。进入 `ev_run` 前安装 `ClientManager` 为 loop userdata。见 `main.cc:157`、`main.cc:300`、`main.cc:549`。

### （C）`ParseModbusData` 和状态落点

`ParseModbusData` 先检查指针、非负位偏移、位宽 `1–64`、末位在 `data_size * 8` 内，失败返回 false 且不改 `result`。成功路径按 `offset / 8` 与 `(offset + length - 1) / 8` 确定字节区间，将覆盖字节大端拼成 `uint64_t`，右移 `offset % 8` 后取 `length` 位，64 位用整值避免移位 64。比如 `data=[0x12,0x34,...]`、`offset=4`、`length=8`，先拼 `0x1234`，右移 4 后取低 8 位得到 `0x23`。最后用 `raw * scale_factor + offset_value` 换算到 `float`，`round(value * 100) / 100` 后输出。没有按 `data_type` 做符号扩展或浮点位表示解码。生产调用只给 `data[8]`，配置也限制在 64 位范围内。见 `core/data_parser.cc:12`、`core/data_parser.cc:24`、`core/data_parser.cc:43`、`core/data_parser.cc:47`。

`RealtimeStatusManager::UpdateRealtimeStatus` 在 `mutex_` 内遍历映射。`read_address == address` 后根据 `mapping.slave_id` 分组，配置从站为 `0` 时匹配逻辑 `port`，从站非零时匹配 `frame.slave_id`。`function_code` 和 `read_quantity` 未参与筛选。解码成功后在 `sensorStatus → sensorValues → vehicleStatus` 中更新第一个已有同名字段，再单独检查 `chassisInfo` 的同名字段。若这几处都缺键，业务字段仍可能无更新，但该映射会被记为本轮已收到新数据。当前叉车模板未定义这四个通用区的字段，启用 Modbus 的额外模板还须有对应名称。见 `core/realtime_status_manager.cc:1808`、`core/realtime_status_manager.cc:1823`、`core/realtime_status_manager.cc:1836`、`core/realtime_status_manager.cc:1909`。

`fuelEmptyDay/Hour/Minute` 另维护值和最近值变化时间，分钟值变化后才尝试合成。三项时间均须距当前小于 60 s，合成前限制上界 `99/23/59`，按 `day * 10000 + hour * 100 + minute` 写 `vehicleStatus.remainingFuelGenerationTime`。重复报相同值会更新通常的传感器新鲜度，但不会刷新这三项的专用时间。`GetSensorLastUpdateCopy` 返回加锁副本，外部 `/tmp/SensorStatus` 的超时刷新另见 [07 掉电状态](07_persistent_state.md)。见 `core/realtime_status_manager.cc:1858`、`core/realtime_status_manager.cc:1883`、`core/realtime_status_manager.cc:1916`。

## 四、`nano_subscriber` 和通用告警消费

### （A）两组订阅和各函数

主程序先建立 `NanoSubscriber sub(skes_nano_sub)`，默认空前缀订阅全部字节帧，再建立 `NanoSubscriber alarm_sub(alarm_sub_url, "alarm")`。第二组按 nanomsg 字节前缀匹配，前 5 字节必须为 `alarm`，后续内容由状态消费函数截取得到 JSON。两组都以原始 payload 调用相同入口；`topic_` 只用于 socket 订阅，未随 payload 传给状态管理器。Qt 命令用桥自己的严格长度帧解析，GPS 用 `main.cc` 的独立订阅。第一组启动失败则回收已装配的桥、CAN 模块和 Modbus 通道；第二组失败先停第一组，再做同类回收。两个失败分支均返回 `1`。见 `main.cc:395`、`main.cc:400`、`main.cc:412`、`core/nano_subscriber.cc:83`、[04 Qt 桥接](04_skes_qt_bridge.md)。

| 函数 | 说明 |
| --- | --- |
| `NanoSubscriber`、`~NanoSubscriber` `core/nano_subscriber.cc:15`、`core/nano_subscriber.cc:18` | 构造保存 URL、前缀，初始 `running_=false`、`sock_=-1`。析构调用 `Stop`。 |
| `Start` `core/nano_subscriber.cc:20` | 已运行则返回 true；否则先 `Stop` 回收可能因接收错误退出的旧线程。创建 `AF_SP/NN_SUB`，配置前缀、250 ms `NN_RCVTIMEO`、connect 并启动线程，配置或建线程失败关闭 socket。`nn_connect` 成功代表端点登记，不能据此判断已收到发布数据。 |
| `Loop` `core/nano_subscriber.cc:76` | `nn_recv(NN_MSG)`，成功按实际长度复制 payload，在 `real_manager` 存在时提交通用更新。捕获当前消息的标准和未知异常，最后 `nn_freemsg`。`ETIMEDOUT/EAGAIN/EINTR` 继续；其余错误记日志退出并清运行标志。生产没有在此退出后自动重建的调用点，下一次显式 `Start` 可回收重启。 |
| `Stop` `core/nano_subscriber.cc:66` | 清运行标志、join 后关闭 socket，避免收包线程期间并发关句柄。退出会等当前接收、解析和状态写入，250 ms 是通常的单次接收配置。重复调用可用。 |

### （B）状态解析的实际规则

`UpdateRealtimeStatusFromNanomsg(payload)` 委托给带 topic 的重载，传空 topic。`TrimToJsonBody` 从可能带前缀的原始字节截出正文，随后在锁外 `json::parse(..., allow_exceptions=false)`。进入 `mutex_` 后，无效 JSON、非对象或 `data` 非数组时只尝试更新 `statusIcons.networkSignal`。`#if 0` 下的通用 GPS 分支和快照输出不参加编译，BSD 的 JSON 分支也在块注释里，BSD 的当前状态来自 CAN。见 `core/realtime_status_manager.cc:2207`、`core/realtime_status_manager.cc:2215`、`core/realtime_status_manager.cc:2243`、`core/realtime_status_manager.cc:2347`、`core/realtime_status_manager.cc:2390`。

`FindNodeIfExists` 沿对象路径找已有节点，`UpdateIntIfExists` 写命中，`UpdateWithCandidates` 依序尝试候选直到第一次写入。`NormalizeText` 去首尾空白并转小写，`MapCommonStatus` 的执行值是 `disabled=1`、`normal=2`、`triggered=3`、未知 `-1`，相邻旧注释写的是另一套编号。处理按外层 `data[]` 中的 `source` 路由，未要求根的 `type/action` 值。见 `core/realtime_status_manager.cc:2148`、`core/realtime_status_manager.cc:2161`、`core/realtime_status_manager.cc:2171`、`core/realtime_status_manager.cc:2181`、`core/realtime_status_manager.cc:2199`、`core/realtime_status_manager.cc:2360`。

| `data[]` 的 `source` | 业务字段和值 |
| --- | --- |
| `aeb` | `statusIcons.aeb`，先用 `MapCommonStatus`。未知时尝试 `data[0].alarm.trigger`，true 写 `2`、false 写 `1`。`core/realtime_status_manager.cc:2364`。 |
| `dms` | 读 `status`，用 `MapCommonStatus` 后尝试 `statusIcons.dms`、`statusIcons.dmsStatus`，未知状态警告后跳过。`core/realtime_status_manager.cc:2407`。 |
| `radar` | 从第一个 `data[]` 条目的 `x/y` 算距离，缺值用 `0`。写 `statusIcons.radarStatus`，距离恰为 0 时是 `255`，其余 `<1` 为 `3`，`<6.6` 为 `2`，其余为 `1`。速度与超时清理目前无实现。`core/realtime_status_manager.cc:2421`、`core/realtime_status_manager.cc:2501`。 |
| `usb` | 从 `data.action` 读取 `inserted/removed` 得 `1/2`，空或未知得 `0`，依序尝试 `statusIcons.usb`、`statusIcons.usbStatus`。叉车模板缺两键，默认模板下只输出缺键日志。`core/realtime_status_manager.cc:2452`、`core/realtime_status_manager.cc:2507`、`profiles/forklift/realtime_status.json:2`。 |
| `sound_light_alarm` | 读 `status`，用 `MapCommonStatus` 后尝试 `statusIcons.sound_light_alarm`、`statusIcons.sound_light_alarmStatus`，未知状态警告后跳过。`core/realtime_status_manager.cc:2463`。 |

AEB、DMS 和声光报警会在条目处理时先写一次，并在整包处理末尾按最后识别值再写一次。雷达和 USB 只走末尾写入。某项 `.value()` 类型异常会被订阅线程捕获并丢弃余下处理，已经在同包前半段写入的字段仍保留。锁保护并发读写，消息整体没有事务回滚。网络探测的投影位置及格数差异见 [08 网络和 MCU](08_network_mcu.md)。见 `core/realtime_status_manager.cc:2360`、`core/realtime_status_manager.cc:2483`、`core/nano_subscriber.cc:80`。

### （C）辅助头文件

`core/alarm_models.h` 定义 `BSD.status`，`DMS.status/states`，`Radar.status/x/y/velocity_x/velocity_y`，`SoundLightAlarm.status/sound_pressure_level/flashing_frequency/duration`，以及 `USB.status/actions/action`。当前通用消费直接读 JSON，未构造这几类数据。见 `core/alarm_models.h:18`、`core/alarm_models.h:23`、`core/alarm_models.h:29`、`core/alarm_models.h:38`、`core/alarm_models.h:46`。

| Helper | 实现和使用 |
| --- | --- |
| `FlattenJson` `core/alarm_models.h:59` | 递归展开对象和数组，点连接子键和十进制数组索引，根标量使用 `$`，根数组的第一层从 `0` 起。叶子追加至输出，空对象和数组无条目。当前生产无引用，REP 另有本地同名实现。 |
| `TrimToJsonBody` `core/alarm_models.h:87` | 找第一个 `{` 或 `[` 及最后一个 `}` 或 `]` 取片段，找不到起始字符时返回原串，找不到有效结束位置时返回从起点起的剩余部分。只决定截取范围，语法由 JSON parser 处理。用于上述状态输入。 |
| `MapBsdStatus` `core/alarm_models.h:109` | 精确 `normal` 为 `0`，其他为 `1`。无生产调用点。 |
| `MapDmsStates` `core/alarm_models.h:118` | `states` 包含 `eye_closure` 返回 `1`，其次 `no_detected` 返回 `0`，未识别为 `-1`。无生产调用点。 |
| `MapRadarDistance` `core/alarm_models.h:137` | 欧氏距离 `<5` 为 `2`、`<8` 为 `1`，否则 `0`，与当前 JSON 消费所取阈值不同。无生产调用点。 |
| `MapUsbAction` `core/alarm_models.h:149` | `inserted/removed` 返回 `1/2`，其他返回 `0`。通用消费实现同一规则但未调用此 helper。 |

`tools::PayloadPrinter` 在 `core/payload_printer.h` 提供纯日志路径。`Print` 调 `TrimToJson` 和 JSON parser，成功由 `PrintImpl` 从 `$` 递归输出对象点路径、数组 `[i]` 和标量；异常则输出错误及原始消息头 200 个字符。`TrimToJson` 找不到起止位置会抛异常，与普通消费的 `TrimToJsonBody` 的容错不同。`PrintImpl` 处理 string、bool、整数、浮点、null 和其他类型；空容器无叶子。`nano_subscriber.cc` 包含此 header，但未调用 `PayloadPrinter::Print`。见 `core/payload_printer.h:26`、`core/payload_printer.h:42`、`core/payload_printer.h:66`、`core/nano_subscriber.cc:12`。

`core/log_utils.h:12` 的 `LOG_OK` 和 `LOG_WARN` 向 stdout 打绿色 `[ OK ]`、黄色 `[WARN]`，`LOG_ERR` 向 stderr 打红色 `[ERR!]`。宏由调用方提供换行，没有日志级别过滤。当前 CAN relay、帧管理、PDO 和通用告警消费均有引用；日志输出目标由 `run.sh` 控制。见 `core/log_utils.h:12`、`vehicles/forklift/can_command_server.cc:40`、`vehicles/forklift/vcu_pdo_manager.cc:292`、`core/realtime_status_manager.cc:2419`、`run.sh:56`。

## 五、`status_request_server` 实时查询入口

`core/status_request_server.cc` 进入 CMake 和 Makefile 主目标，`main.cc` 只包含头文件，没有 `status_request_server::Start/Stop` 调用。`core/status_request_server.h:18` 的 `tcp://0.0.0.0:16011` 是示例 URL，生产 profile 未提供该监听端点。见 `CMakeLists.txt:62`、`Makefile:16`、`main.cc:43`。

### （A）从启动到响应

| 函数 | 逐项行为 |
| --- | --- |
| `InitRepSocket` `core/status_request_server.cc:98` | 建 `AF_SP/NN_REP`、bind 调用方 URL、取 `NN_RCVFD` 且要求 fd 非负。后两步失败关闭 socket，成功设置 `g_rep_sock` 和输出 fd。 |
| `Start` `core/status_request_server.cc:237` | 已启动则沿用当前监听端点。初始化 socket 后，在传入的 `loop` 上按接收 fd 注册 `EV_READ`，设置 `g_started`。有效的 loop 由调用方保证，停止时须再次传入同一个 loop。 |
| `Stop` `core/status_request_server.cc:250` | 未启动直接返回，否则用传回的同一个 loop 停 watcher，关 socket、设 `-1` 并清启动标志。 |
| `BuildMergedStatus` `core/status_request_server.cc:77` | 先从 `real_manager` 获取锁保护的状态副本，缺管理器时从空对象起。单独锁 `g_mutex` 复制 GPS，写顶层 `latitude`、`longitude`、`locationStatus`，`antenna_valid > 0` 为 `normal`、否则 `abnormal`。两份快照各自同步，采样时间可不同。`core/realtime_status_manager.cc:1978`。 |
| `FlattenJson` `core/status_request_server.cc:34` | 对象键用点号连接，数组用 `.<index>`，递归输出叶子。根正常为对象，空容器不产生路径。它与 `alarm_models.h` 的同名 helper 是不同实现。 |
| `GetValueByPath` `core/status_request_server.cc:54` | 逐个拆点号分段，禁止空段，只下钻对象并要求成员存在。匹配整个对象或数组字段时可以直接返回该值，不能通过此 helper 下钻数组元素。 |
| `OnReadable` `core/status_request_server.cc:129` | 启动后循环非阻塞收 `NN_MSG` 至 `EAGAIN` 或其他接收错误。复制请求、释放缓冲，以 `ltrim`/`rtrim` 去首尾空格、CR、LF、TAB，再据下表处理。生成响应时捕获标准异常并以 JSON 报告；`dump()` 和以 flag `0` 发送位于 catch 外。当前没有配置发送超时或 `NN_DONTWAIT`，接收侧的非阻塞不能约束发送等待。 |

### （B）文本请求和 JSON 响应

| 请求（去首尾空白后） | 响应 |
| --- | --- |
| 空文本、`__ALL__` | 完整的合并对象。 |
| `keys` | `{"keys":["a.b", ...]}`，列所有叶子路径。 |
| 非空前缀加 `:*` | 从扁平叶子里做字符串前缀匹配，响应 `{"items":[{"key":"...","value":...}]}`，无命中为 `{"error":"no match for prefix","prefix":"..."}`。前缀未检查点分段边界。 |
| 其余文本 | 先按对象路径查值，再在扁平结果里做精确字符串比较。此回退允许数组叶子路径；无命中为 `{"error":"key not found","key":"..."}`。命中写 `{"key":"...","value":...}`。 |
| 响应构造抛 `std::exception` | `{"error":"exception","what":"..."}`。 |

路径语法不支持点号转义。读取对象键时优先用分段路径，回退再尝试原始文本匹配扁平叶子；如果各层键组合得到相同的扁平路径，单键回退取第一个匹配项。查询回批量响应的源码入口为 `core/status_request_server.cc:169`、`core/status_request_server.cc:180`、`core/status_request_server.cc:197`。

## 六、历史资料核对与验证边界

- [旧源码分析](../../vehicleDataEngine_源码分析.md) 的模块清单和端口表可用于理解 IPC 历史。当前 Modbus 按 profile 显式启用并走非默认业务配置，普通和告警订阅均有失败回收，TCP 探测线程也由 `stop_all` join。`main.cc:279`、`main.cc:400`、`main.cc:444`。
- [aeb2vcu 对比分析](../../skes-aeb2vcu_vs_vehicleDataEngine_对比分析.md) 中 `5555` 告警前缀仍能与当前入口对应。各报警值以本基线 `MapCommonStatus`、各 `source` 分支和状态模板的已有键为准。`main.cc:412`、`core/realtime_status_manager.cc:2199`、`core/realtime_status_manager.cc:2360`。
- Modbus 启用后的发布端 ABI、真实寄存器含义、逻辑通道映射和设备数据更新属于现场核验项。此处结论来自生产源码、安装清单和对样例数据库的只读查询。`core/modbus_frame.h:11`、`core/subscriber.cc:110`、`core/realtime_status_manager.cc:1823`。现有构建和测试证据见 [10 构建和验证](10_build_validation.md)。
