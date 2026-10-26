# final_config 项目说明（绝缘陡臂车）

## 版本与范围

- 源码仓库：`/home/tronlong/lyp/code/final_config/`；本文档位于 `/home/tronlong/lyp/perCode/idevelop_md/final_config/jueyuan-doubi-che-final-config/`。
- 固定主引用 `origin/jueyuan-doubi-che-final-config`，完整提交 `f8c9106ef83ac8a11728ed1f68a549032cff039b`；更新2026-10-26。
- `rawframe_process` 是gitlink，指向 `1f3b5e3ae5bc15d19a98e348106df11481e4500e`；本地主仓库无此对象，主提交无.gitmodules。引擎源码与运行行为尚未核验。
- 了解当前可见流程、完整点位表或排查路径时读[详细报告](源码逻辑与流程分析.md)；比较三个版本时读[总览](../源码分析总览.md)。

首次接手时先读[白话导读与术语](../源码分析总览.md#quick-read)，再按详细报告开头的阅读路径进入对应模块。

## 项目用途

主仓库包含臂车工况映射、TCP配置服务和CAN/Modbus模拟器。新增点位涉及风速、水平度、工作斗载荷、报警与臂架/支腿到位；这些配置名称本身不能证明具备机械控制功能。

## 关键文件与运行约定

| 文件或模块 | 作用与约束 |
| --- | --- |
| tcpserver/main.cpp | TCP9000，固定读写 `/root/final_config/rawframe_process/modbus_config.json` 与同目录can_config.json |
| tcpserver/tcp_server.cpp | 每客户端分离线程；请求action+bus_type；单次recv当完整JSON |
| config_tool.cpp、sensor_mapping.h/.cpp | 整套配置读改写；Modbus结构没有port，保存会丢此字段 |
| 根目录modbus_config.json | 59项、57不同名，前51项与main一致；是否供引擎使用待核验 |
| 根目录can_config.json | 文本有18个拟对象；裸0x和/256导致标准JSON解析失败 |
| org_*.json及tcpserver/*.json | 备用样例，活动服务入口未选择这些路径 |
| modbus_data_generator/data_generator.cpp | 通道0每秒发500/503/504/505/509，只将值写入data[0] |
| can_data_generator.cpp | 向16002/16003/16004发同一转速模拟帧，不覆盖臂车到位ID |
| rawframe_process | 取得精确目标子提交后才能分析内部接收、位域、缓存与查询 |

服务路径、顶层配置和子目录样例应分别确认。模拟器五个地址均不在顶层Modbus集合中，其注释声称的子目录配置尚不可见。

## 修改与复核入口

修改配置管理时联查main目标路径、TCP分帧、ConfigTool与JSON转换，核对扩展字段完整保留及持久化结果。修改点位时先取得目标子提交和实际加载配置，再核对位单位、类型、工况模板与UI绑定。对照main报告只能帮助找到核验问题，不能替代本分支实现证据。

## 构建与验证

根目录make构建CAN模拟器；tcpserver与modbus_data_generator各有Makefile，默认g++，声明依赖C++17、nanomsg、SQLite、pthread及nlohmann JSON。引擎依赖和构建规则等待子提交。

初轮按原Makefile强制编译服务/Modbus模拟器因JSON/nanomsg头文件缺失失败；6个JSON中顶层CAN失败、其余5个有效。本轮补借用JSON 3.11.3头文件后配置服务源码主机编译链接成功，核心服务代码5组隔离检查通过，见[复核记录](源码逻辑与流程分析.md#sub-11-4)。没有运行引擎数值探针、目标设备、UI或并发验证。后续先补子仓库来源、目标提交和实际两套配置，再扩展报告中的待核验部分。
