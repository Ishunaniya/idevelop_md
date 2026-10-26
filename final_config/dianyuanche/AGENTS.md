# final_config 项目说明（dianyuanche）

## 版本与文档位置

- 源码仓库：`/home/tronlong/lyp/code/final_config/`。
- 文档目录：`/home/tronlong/lyp/perCode/idevelop_md/final_config/dianyuanche/`；本目录是分析资料，源码在上面的仓库。
- 固定引用 `origin/dianyuanche`，完整提交 `d1e5cf48165c2e3428793d778c09afaec982d472`；核验日期 2026-10-26。
- 本提交是 `main` 的后继提交。与 `349da7b` 比较，新增 `car_fei_3d.code-workspace`，并把 `rawframe_process` 的部分文件从 100644 改为 100755；源码、配置和已有二进制的内容未变。分支名所表达的车型用途需要结合部署配置确认。
- 首次阅读、查线程/协议/配置完整表时，阅读[源码逻辑与流程分析](源码逻辑与流程分析.md)；比较分支时，阅读[源码分析总览](../源码分析总览.md)。

首次接手时先读[白话导读与术语](../源码分析总览.md#quick-read)，再按详细报告开头的阅读路径进入对应模块。

## 项目用途与名词

`vehicleDataEngine` 把外部服务发布的 CAN、Modbus 和定位消息转换成内存工况，经 UDP 9001 回答查询。独立 `config_server` 经 TCP 9000 管理配置；模拟器仅用于输入验证。根目录 readme 只把引擎及顶层两个映射文件记为当时在用的部分，现场运行范围待核实。

| 名称 | 项目中的含义 |
| --- | --- |
| nanomsg PUB/SUB | 本机消息传输；接收端调用 nn_connect，不是普通裸 TCP 客户端协议 |
| ModbusFrame / can_frame_t | 生产者组装的本机结构体，非直接线上的原始 RTU/SocketCAN 帧 |
| libev | 主线程监视四路 Modbus 和5秒健康定时器 |
| name | 映射与工况模板之间的字段契约，大小写敏感 |
| offset / length | 活动解析按 bit 使用；offset_value 是数值加值 |
| port | Modbus通道索引0–3，分别对应16006/16007/16030/16031 |
| 工况模板 | `/root/car_fei_3d/data/realtime_status.json`，当前仓库未提供 |
| SensorStatus | 近期是否匹配到该名称的报文，不直接表示数值正确 |

## 源码阅读与修改入口

| 修改范围 | 联查文件及原因 |
| --- | --- |
| 点位、位域、数值 | 顶层两套配置、data_parser.cpp、RealtimeStatusManager.cpp，核对bit位宽/符号/大小端 |
| 接收路由 | subscriber.cpp、can_receiver.cpp及帧头文件，核对通道、ABI与匹配条件 |
| 展示字段 | RealtimeStatusManager.cpp、main.cpp与外部模板，普通字段只更新支持分组中的已有键 |
| 配置服务 | tcp_server.cpp、config_tool.cpp、sensor_mapping.h/.cpp，核对请求分帧与字段保留 |
| 状态与超时 | RealtimeStatusManager.h/.cpp、subscriber.h；当前检查受同名宏影响取30秒 |
| 构建 | 各子目录Makefile；根目录make只编CAN模拟器，已有.o和二进制可能掩盖源码问题 |

## 运行契约

- 引擎固定读取 `/root/final_config/can_config.json` 和 `/root/final_config/modbus_config.json`；子目录同名配置是其他样例。
- CAN只订阅16002/16003；Modbus四路订阅；GPS订阅16005。UDP9001接受纯键或分组名，回复JSON；TCP9000使用action与bus_type。
- 启动时目标临时工况文件不存在才从备份复制，映射同样在启动阶段读取；配置变更需要安排引擎重启及模板结构同步。
- 普通工况值保存在内存；`/tmp/SensorStatus` 每5秒更新。超过30秒的已匹配名称置0，缓存数值仍保留。

## 修改前需关注的已知约束

配置服务的Modbus结构缺port，整文件保存会丢路由字段；解析不按data_type处理有符号/浮点，也未最终裁位宽；共享JSON与时间戳缺锁。修改相关路径时，先读详细报告第11节中的触发条件与验证范围。

## 构建与验证边界

分别在 `rawframe_process`、`tcpserver`、`modbus_data_generator` 及根目录执行 `make -B`。声明依赖含C++17、nanomsg、libev、SQLite、pthread与nlohmann JSON；目标平台需使用匹配工具链和库。

初轮在main临时快照按原Makefile强制编译因开发头文件缺失失败；真实数值函数/片段共6例主机断言通过，适用于两分支相同blob。本轮补借用JSON 3.11.3头文件后配置服务源码主机编译链接成功；新增14组加载/存储/JSON与定位检查通过，见[复核记录](源码逻辑与流程分析.md#sub-11-5)。没有目标设备、UI或并发联调。修改后按影响验证原始输入、路由、换算、UDP结果与界面，整体构建/运行结果需单独记录。
