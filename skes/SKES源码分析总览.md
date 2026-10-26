# SKES 七个应用源码分析总览

> 更新日期：2026-10-26。范围：本目录中除 `skes-dataengine/` 之外的七篇源码分析，新增 `sep-aeb`。对应源码位于 `/home/tronlong/lyp/code/skes/skes-apps/`，各模块分析基线以对应报告记录为准。本文件整理应用关系与阅读入口；设备是否同时部署、启用和连通，应以现场配置及证据确认。

## 文档目录

1. [一、范围与阅读顺序](#overview)
2. [二、文档与源码目录总览](#source-tree)
3. [三、核心架构设计](#architecture)
4. [四、核心模块深度分析](#modules)
5. [五、构建和部署边界](#build)
6. [六、核验方法与限制](#verification)

<a id="overview"></a>
## 一、范围与阅读顺序

这七篇文档分析的是七个独立可执行应用，不是 SKES 仓库全部模块。建议先看本总览确定程序和接口边界，再进入对应报告的“源码目录总览→核心架构设计→核心模块深度分析”，最后按具体问题阅读专题与设备排障章节。`skes-dataengine/` 不在本文件的比较或汇总范围。

| 要了解的问题 | 对应报告 |
| --- | --- |
| 平台 808 接入、注册、心跳、录像查询与告警附件 | [jtt_808_1078 源码分析](jtt_808_1078/jtt_808_1078_源码分析.md) |
| H.264 取流、1078 预览/回放、SD 卡录像与存储告警 | [aibox_stream 源码分析](aibox_stream/aibox_stream_源码分析.md) |
| 共享内存图像、人脸识别、投票及安全带状态 | [sep-faces 源码分析](sep-faces/sep-faces_源码分析.md) |
| 四个 CAN ID 到五个 SKES 属性、属性查询应答 | [filter_sep 源码分析](filter-sep/filter_sep_源码分析.md) |
| 后方感知事件与车辆工况如何形成 AEB 制动决策 | [sep-aeb 源码分析](sep-aeb/sep-aeb_源码分析.md) |
| AEB/故障/配重到车辆 CAN 输出 | [skes-aeb2vcu 源码分析](skes-aeb2vcu/skes-aeb2vcu_源码分析.md) |
| 人脸授权、BSD/DMS 到声光与 DO 输出 | [sound_light_alarm_sep 源码分析](sound_light_alarm/sound_light_alarm_sep_源码分析.md) |

<a id="source-tree"></a>
## 二、文档与源码目录总览

总览文件为当前目录的 `SKES源码分析总览.md`。下表将文档子目录与源码目录逐项对应；各文档子目录均有源码分析报告及 `AGENTS.md` 维护指引。

| 本目录下的文档子目录 | 源码目录，相对于 `skes/skes-apps/` | 职责 |
| --- | --- | --- |
| `jtt_808_1078/` | `jtt_808_1078/` | 平台通信与业务协调 |
| `aibox_stream/` | `aibox_stream/` | 视频流与录像 |
| `sep-faces/` | `sep-faces/` | 人脸识别 |
| `filter-sep/` | `filter_sep/` | CAN 属性转换及查询 |
| `sep-aeb/` | `sep-aeb/` | AEB 决策及策略插件 |
| `skes-aeb2vcu/` | `skes-aeb2vcu/` | 车辆控制消息桥接 |
| `sound_light_alarm/` | `sound_light_alarm_sep/` | 声光报警 |

文档目录名 `filter-sep`、`sound_light_alarm` 与源码目录/可执行文件名不完全相同，定位源码时使用对应源码名称。七篇报告各自列出更细的源码树、入口文件及未启用路径；本表仅作导航。各应用还依赖 `skes-core/`、`skes-3rd-party/`、`skes-ui/` 或外部服务的部分接口；例如 `sep-aeb` 的实际策略算法位于 `skes-3rd-party/aeb-strategy/`，不应只在应用目录内查找算法。

<a id="architecture"></a>
## 三、核心架构设计

下图按接口展示平台视频、识别报警及 AEB 车辆控制的关系。图中的箭头是源码中的输入输出或兼容接口，不表示这些应用在同一设备上必定同时启动。

```mermaid
flowchart LR
    h264["上游 H.264 生产者"] --> stream["aibox_stream"]
    stream <-->|"本机 UDP"| jtt["jtt_808_1078"]
    jtt <-->|"TCP"| platform["808 平台"]
    stream --> mp4["SD 卡 MP4"]
    stream --> video["1078/TCP 视频"]
    jtt --> search["录像检索/FTP"]
    jtt --> attach["告警抓图/附件"]
    bgr["上游 BGR 共享内存"] --> faces["sep-faces"]
    faces -->|"/skes/filter FaceRecognition"| relay["SKES relay"]
    events["BSD/DMS 上游事件"] -->|"/skes/event"| relay
    relay --> alarm["sound_light_alarm_sep"]
    alarm --> gpio["本地 RS485/GPIO"]
    alarm --> serialdo["串口/DO 服务"]
    can["CAN 发布端"] --> filter["filter_sep"]
    filter -->|"/skes/filter：filter_table / 查询响应"| relay
    relay -->|"工况查询请求"| filter
    perception["上游后方 AEB 感知事件"] -->|"/skes/event：source=aeb"| relay
    relay -->|"AEB 事件 / 工况响应或上报"| decision["sep-aeb"]
    decision -->|"/skes/filter：工况查询请求"| relay
    decision -->|"/skes/filter：properties / AEB 决策"| relay
    relay -->|"AEB 决策属性"| bridge["skes-aeb2vcu"]
    other["故障/BSD/配重事件"] --> bridge
    bridge -->|"can_frame_t"| cantx["CAN0 TX 服务"]
    cantx --> vcu["VCU"]
```

`filter_sep` 发布车辆工况 `filter_table` 或回复查询；`sep-aeb` 将这些工况与后方感知事件关联，调用策略插件，再发布 `AEB` 决策属性；`skes-aeb2vcu` 的 AEB 属性路径消费相应命令并生成车辆控制数据。三者共用 `/skes/filter`，但 `filter_table`、`query`、`AEB` 的业务含义不同。`sep-aeb` 是其中的决策环节，不能把工况上报直接等同为制动命令。

`sep-faces` 的 `FaceRecognition` 属性符合 `sound_light_alarm_sep` 的输入解析条件；实际到达仍取决于 relay、部署和运行状态。`jtt_808_1078` 与 `aibox_stream` 的 UDP 控制、回复端口分别由两篇报告核对；平台应答与画面送达也是不同层次的结果。

上述跨应用连线的直接源码依据如下。路径均相对于源码仓库根目录；表中只确认生产端与消费端的接口条件，不能据此认定现场已经连通。

| 连线 | 生产端证据 | 消费端证据 |
| --- | --- | --- |
| `jtt_808_1078` ↔ `aibox_stream` | `skes-apps/jtt_808_1078/src/udp/udp_server_stream.cpp:24-25,166-197`：向本机 1210～1219 发送控制，接收端口为 1236。 | `skes-apps/aibox_stream/src/udp/udp_server.cpp:21-22,41-74,109-128`：接收本机控制并把回复发往 1236。 |
| `sep-faces` → `sound_light_alarm_sep` | `skes-apps/sep-faces/src/sep-face.cc:143-180,1247-1266`：周期发布 `FaceRecognitionResult` 和 `seatbelt_fasten`，符合条件时附 `face_id`。 | `skes-apps/sound_light_alarm_sep/src/sound_light_alarm_sep.c:420-464`：消费 `FaceRecognition` 中的识别结果与安全带布尔值；当前解析函数不读取 `face_id`。 |
| `filter_sep` → `sep-aeb`，工况上报/响应 | `skes-apps/filter_sep/src/filter_pub/filter_pubsub.cpp:119-165,194-205,312-329,390-399`：处理五项属性查询，发布响应或 `filter_table`。 | `skes-apps/sep-aeb/sep-aeb.c:508-605,617-622`：接受 `filter_table` 上报或当前 `msg_id` 的查询响应，按插件清单取属性并计算。 |
| `sep-aeb` → `filter_sep`，工况查询 | `skes-apps/sep-aeb/sep-aeb.c:791-848`：按插件查询清单生成 `request/properties/query` 并发布。 | `skes-apps/filter_sep/src/filter_pub/filter_pubsub.cpp:104-165,194-205`：识别查询，回填属性值和结果码并保留请求 ID。 |
| 上游感知事件 → `sep-aeb` | 事件发送方未在本次总览中确认；按接收契约要求 `source=aeb` 且内部有后方相机条目。 | `skes-apps/sep-aeb/sep-aeb.c:234-450,675-721`：筛选事件、保存状态并发起工况查询。实际提取距离角度时需小写 `rear`。 |
| `sep-aeb` → `skes-aeb2vcu` 的 AEB 属性路径 | `skes-apps/sep-aeb/sep-aeb.c:453-481,621-640`：将策略输出发布为 `post/properties`、`data.type=AEB`。 | `skes-apps/skes-aeb2vcu/skes-aeb2vcu.c:468-545`：读取激活、声光和前后桥电流五项命令；受 `aeb_enabled` 控制，该路径未读取 `Rear_warning`。 |
| `skes-aeb2vcu` → CAN0 TX 服务 | `skes-apps/skes-aeb2vcu/skes-aeb2vcu.c:1360-1395,1484-1489`：连接并发送整个 `can_frame_t`。 | 本次只核对发送端和 `skes-apps/skes-aeb2vcu/skes-aeb2vcu.h:26,36-43` 中的 26002 端口/结构定义；CAN 服务和物理 VCU 的实际接收须现场验证。 |

<a id="modules"></a>
## 四、核心模块深度分析

### 4.1 平台通信与视频链

[jtt_808_1078](jtt_808_1078/jtt_808_1078_源码分析.md) 以 `808_config.json` 建平台槽和 TCP 会话，处理 2013/2019 报文、周期上报与下行命令。视频命令交由 [aibox_stream](aibox_stream/aibox_stream_源码分析.md) 的通道 UDP 入口；后者从共享内存取已编码 H.264，发预览或写 MP4，回放再从已录 MP4 取包。双方文档都区分本机控制确认、平台 TCP 数据和真实画面效果；录像目录、通道索引与异常时间目录须按各自实现核对。

### 4.2 图像识别与声光链

[sep-faces](sep-faces/sep-faces_源码分析.md) 从 `/picshare<channel>` 获取 BGR 帧，用照片内存图库与多帧投票形成 `FaceRecognitionResult`、按条件附带的 `face_id` 和安全带属性。[sound_light_alarm_sep](sound_light_alarm/sound_light_alarm_sep_源码分析.md) 解析其中的识别结果、安全带属性以及 BSD/DMS 事件；装载机还检查 UI 配置并直接写串口，叉车根据人脸与安全带状态发送初始化/失败提示或完成授权，授权后才按 BSD/DMS 状态选告警语音。两端分别有模型、DI、消息、外部硬件等边界，单条发布或发送日志不能证明声光设备已动作。

### 4.3 CAN 属性、AEB 决策与车辆控制链

[filter_sep](filter-sep/filter_sep_源码分析.md) 将四个目标 CAN ID 的字段转为五个 `filter_table` 属性，同时处理查询与应答；有效数据门槛、位提取和 JSON 契约都在其报告中。

[sep-aeb](sep-aeb/sep-aeb_源码分析.md) 接收后方 AEB 感知事件，查询或接收车辆工况，默认调用 `aeb-strategy-rtw` 插件，输出激活、声光、前后桥电流及后方提示六项属性。其报告分别说明消息关联、司机接管、距离阈值、制动状态和异常输入；其中原算法数值及局部边界已有主机运行记录，真实消息闭环未验证。

[skes-aeb2vcu](skes-aeb2vcu/skes-aeb2vcu_源码分析.md) 根据 AEB 属性、故障/BSD/配重事件及 DI 方向，生成设备类型对应的 `can_frame_t`，发给 CAN0 TX 服务。它的 AEB 属性消费路径可接收默认决策输出中的五项命令，但受使能及设备分支影响，不代表所有设备都使用这一条控制路径。

阅读这条链路时，可按 `filter_sep`（工况从哪里来）→ `sep-aeb`（如何作决策）→ `skes-aeb2vcu`（如何输出到车辆）的顺序。现场定位则应保存同一轮感知事件、查询 ID、工况响应、决策结果和下游接收证据，确认消息在哪一步停止。

<a id="build"></a>
## 五、构建和部署边界

2026-10-26 核对源码工作树的 `skes-apps/CMakeLists.txt`，本总览七个应用中，`jtt_808_1078`、`aibox_stream`、`sep-aeb`、`skes-aeb2vcu`、`filter_sep` 和 `sound_light_alarm_sep` 均被纳入；`sep-faces` 只在目标处理器不是 x86/x86_64 时纳入。七个仓库 `sep.ini` 模板中，除 `sep-faces` 的 `enabled=false` 外，其余六个应用均为 `enabled=true`；**构建纳入、模板启用和设备实际运行是三件事**。`aibox_stream` 模板参数为 `f 8`，其余六个模板 `param` 为空。部署绝对路径、外部服务是否存在和设备二进制版本均须在目标环境核对。

`sep-aeb` 还需要主配置 `sep-aeb.json`、启用插件的 `.so` 与 `plugin.json`，以及对应算法库；仅有可执行文件或 `sep.ini` 启用项不足以证明策略可用。其主配置在切换到程序目录之前读取，手动启动时还需核对工作目录。`sep-aeb-sla` 是另一独立应用，不属于这里的策略插件；上级 CMake 注释提示它不能与 `sound_light_alarm_sep`、`skes-aeb2vcu` 同时使用，设备部署时应核对实际选择。

<a id="verification"></a>
## 六、核验方法与限制

各篇报告依据核验时的源码、配置、构建清单及可达入口整理，并保留文件行号、未启用代码和需要目标板验证的限制。不同报告对应不同日期的基线；新增一篇报告不代表其余六篇已按同一 HEAD 重新审查。

### 6.1 2026-10-26：新增 sep-aeb 并补全总览链路

本次新增报告的源码基线为 `main_ui` / `cbfd7af67414e38daf795cafad8b35a151e25a16`，程序版本 `0.1.0.16`；`skes-apps/sep-aeb/` 和 `skes-3rd-party/aeb-strategy/` 相对 HEAD 没有本地差异。总览同步纳入第七个应用，补充导航、目录映射、AEB 输入输出关系、构建与启用条件。

| 模块 | 本次覆盖 | 验证边界 |
| --- | --- | --- |
| `sep-aeb`，`0.1.0.16` | 主入口、消息关联、两个策略插件、算法主路径、配置安装、近期提交及排障；补充异常属性和日志格式问题。 | 使用原算法、原日志库及原 cJSON，读取 RTW 模板参数，核验首次/再次调用、踏板 0/正门槛/等于门槛、退出保持、液压距离和日志等级，断言通过。未运行完整应用、插件动态加载或真实消息闭环，详见报告 §8.3～§8.4。 |

本次总览另外核对了七个应用的 `sep.ini`、上级 CMake 和新增 AEB 连线的相关源码接口；其他六篇报告保留各自核验范围。源码仓库当前仍有 curl 构建脚本、上级 `skes-apps/CMakeLists.txt` 和叉车 Qt 桥接文件的未提交修改；这里的文档核验不能作为整个工作树可完整构建的证明。

### 6.2 历史核验记录

2026-09-29 的检查基线为 `main_ui` / `d79a399`，当时所核对的原六个应用等路径相对 `b28d0b8` 没有已提交差异；该历史结论不代表之后源码未变化。

2026-10-18 的更新基线为 `main_ui` / `3278128`，重点复核了 `aibox_stream` 与 `skes-aeb2vcu` 两篇报告、两个目录的 `AGENTS.md` 和总览相关引用。当时两个模块相对 HEAD 无本地差异；相对旧基线 `b28d0b8` 共八个文件变化。该次更新记录如下，其他报告的具体分析基线仍以各自正文为准。

| 模块 | 2026-10-18 补充与修正 | 当次验证边界 |
| --- | --- | --- |
| `aibox_stream`，`V1.1.6` | 补充约 60 秒打印的每通道进程累计计数，明确参数类型与 IDR 都可能被计数；补充既有三字节起始码偏移问题及排障方法。 | 提取原 NAL 分类函数运行主机样例；未运行完整取流循环，不能证明设备日志周期、平台画面或录像成功。详见其 §6、§18。 |
| `skes-aeb2vcu`，`1.1.3.1` | 修正后桥先转 8 位的旧问题描述，说明仍为 12 位且缺范围校验；分别说明 `filter` 返回值修复、`event` 仍返回失败和配重分发仍缺返回。 | 提取原属性解析函数，使用原头文件和仓库 cJSON 验证 `0/255/256/800/4095/4096` 及禁用样例；未验证目标 ABI、真实消息链路或车辆输出。详见其 §3、§7。 |

旧总览还记录过 `skes-ui/CMakeLists.txt` 合并冲突等工作树状态；这些属于历史记录。2026-10-26 的 `git status` 未列出未合并项，当前状态按 §6.1 记录，不沿用旧冲突描述。`skes-dataengine/` 的业务分析仍不在本总览范围。

本总览归纳各次静态核验及报告中明确记录的局部主机验证；本次没有执行完整项目构建、运行七个完整应用、注入车辆控制指令、验证真实平台协议或观察物理报警器。跨进程问题应保存同一时间段的上游输入、本进程处理证据和下游接收证据，再按各篇“设备排障”章节定位首个失败节点。
