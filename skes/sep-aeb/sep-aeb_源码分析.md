# sep-aeb 源码分析

> 核验日期：2026-10-26；源码分支：`main_ui`；程序版本：`0.1.0.16`。
>
> 本报告说明当前源码的实际处理逻辑；运行验证范围见 §8.3，详细版本基线见 §1.4。

第一次阅读可按“程序做什么 → 输入从哪里来 → 如何计算 → 结果交给谁”的顺序，先读 §1、§3，再读 §4。具体阅读入口如下。

| 想解决的问题 | 阅读位置 |
| --- | --- |
| 先弄清 `sep-aeb` 和其他 AEB 程序的区别 | §1.1～§1.3 |
| 跟着一轮消息理解主流程 | §3.3、§4.1～§4.2、§4.5.5 |
| 理解司机接管、触发距离和退出保持 | §4.4～§4.5 |
| 找配置文件、默认值、日志和安装产物 | §5 |
| 看最近改了什么 | §6 |
| 排查没有输出、输出异常或车辆不动作 | §7～§8 |

## 文档目录

1. [一、项目概述](#overview)
2. [二、源码目录总览](#source-tree)
3. [三、核心架构设计](#architecture)
4. [四、核心模块深度分析](#modules)
   - [事件输入](#event-input)、[车辆工况](#vehicle-input)、[插件加载](#plugins)
   - [调用算法的条件](#evaluation-gate)、[算法与数值推演](#algorithm)、[输出含义](#decision-output)
5. [五、构建、配置与部署](#build)
6. [六、近期提交变化](#changes)
7. [七、失败路径与实现边界](#boundaries)
8. [八、核验与设备排障](#verification)

两份文档的用途不同：本文供理解源码和排查问题；同目录 [AGENTS.md](AGENTS.md) 供后续维护文档时确定核验步骤与边界。

<a id="overview"></a>
## 一、项目概述

### 1.1 sep-aeb 是什么

`sep-aeb` 是 SKES 中独立运行的 **AEB 决策应用**。AEB 指自动紧急制动。它接收上游感知服务提供的后方目标距离、角度和事件状态，再结合车速、档位、踏板等车辆工况，调用策略插件，生成制动、声光提示等决策属性。它不在本进程中识别图像，也不直接打开 CAN 设备发送车辆控制帧。

可以把它理解为制动链路中“判断当前是否需要制动、输出什么控制值”的一环。默认插件为 `aeb-strategy-rtw`，默认查询五个车辆属性，输出六个决策属性；程序内版本为 `0.1.0.16`。这里的 `sep-aeb` 是源码目录和可执行文件名称，`main_ui` 才是此次核验的 Git 分支。

直接依据：`sep-aeb.c:234-450,453-647,656-754`、`sep-aeb.h:17-20`、`sep-aeb.json`、`plugins/aeb-strategy-rtw/plugin.json`。本报告未加仓库前缀的路径均相对于 `skes-apps/sep-aeb/`；`aeb_strategy.c` 指 `skes-3rd-party/aeb-strategy/aeb_strategy.c`。

### 1.2 与相邻模块的分工

| 程序 / 库 | 主要职责 | 与本模块的关系 |
| --- | --- | --- |
| 上游 AEB 感知服务 | 生成目标检测事件、距离、角度和事件状态。 | `sep-aeb` 消费其消息；本文不推断具体由哪个设备进程产生。 |
| `filter_sep` | 将 CAN 数据转为档位、车速、踏板等属性，处理属性查询。 | `sep-aeb` 的工况来源之一，双方的五个查询属性名称相符。 |
| `sep-aeb` | 关联感知事件与车辆工况，执行策略并发布决策。 | 本报告的主分析对象。 |
| `aeb-strategy` | 保存算法状态，计算距离阈值、司机接管、制动状态和电流输出。 | 被策略插件调用的共享库。 |
| `skes-aeb2vcu` | 消费 AEB 属性等消息，按设备类型编码车辆 CAN 数据。 | 其 AEB 属性处理路径可接收本模块默认插件的主要控制字段；是否实际使用受设备类型和使能状态影响。 |
| `sep-aeb-sla` | 声光报警与电子油门控制的另一应用。 | 独立目录、独立程序，不属于本报告中的策略插件。 |

关联阅读：[filter_sep 源码分析](../filter-sep/filter_sep_源码分析.md)、[skes-aeb2vcu 源码分析](../skes-aeb2vcu/skes-aeb2vcu_源码分析.md)。接口证据为源码仓库中的 `skes-apps/filter_sep/src/filter_pub/filter_pubsub.cpp:119-165,194-205`、`skes-apps/skes-aeb2vcu/skes-aeb2vcu.c:468-545`。这些证据确认接口兼容条件，不代表目标设备已经连通或执行制动。

### 1.3 阅读前需要了解的名词

| 名词 | 在这条链路中的含义 |
| --- | --- |
| 感知事件 | 上游告诉决策程序“后方发现了什么”，包含目标距离、角度和 `status`。 |
| 车辆工况 | 车速、档位、踏板等当前车辆状态；程序通过属性查询或上报消息取得。 |
| 属性 | 由名称和值构成的业务数据，例如 `VehSpeed=7.2`；主题内的消息还需用 `data.type` 区分用途。 |
| 主题 / 消息总线 | 进程间传递消息的通道；本模块主要使用 `/skes/event` 和 `/skes/filter`。底层为 nanomsg，JSON 外还有 SKES 封装。 |
| 插件 / `.so` | 主程序运行时加载的策略适配库，负责把 JSON 转成算法输入，再将算法结果转回 JSON。 |
| RTW / `ExtU` / `ExtY` | 当前默认插件的名称，以及算法库的输入、输出结构体；此处只用这些名称定位实现。 |
| VCU / CAN | VCU 为车辆控制单元，CAN 为车辆总线；本模块输出由后续程序和车辆链路消费。 |
| `step()` / 状态机 | 算法每被调用一次，就根据当前输入和上一次保留的状态推进一次；连续几次调用的结果可能不同。 |

### 1.4 分析基线与范围

| 项目 | 本次核验记录 |
| --- | --- |
| 源码仓库 | `/home/tronlong/lyp/code/skes` |
| 分支 / HEAD | `main_ui` / `cbfd7af67414e38daf795cafad8b35a151e25a16` |
| 主分析范围 | `skes-apps/sep-aeb/`，包括入口、消息处理、加载器、两个插件、配置、构建及脚本。 |
| 追踪的算法实现 | `skes-3rd-party/aeb-strategy/` 的输入输出、状态、参数、距离计算及司机接管路径。 |
| 关联核对范围 | `filter_sep` 属性生产/查询、`skes-aeb2vcu` 属性消费、SKES 消息解析/转发和 SEP 启动方式。 |
| 工作树状态 | 主模块与算法目录相对 HEAD 无本地差异；仓库其他位置有未提交修改，包括上级 `skes-apps/CMakeLists.txt`。 |
| 历史与运行边界 | 使用本地已有提交，未拉取远端；主机上编译并运行了原算法库的局部核验，见 §8.4；未构建/运行完整应用或向车辆注入消息。 |

关联模块只核对与本程序交互的接口，完整业务见各模块报告。文件行号对应本次工作树，后续更新需随源码重新定位。

<a id="source-tree"></a>
## 二、源码目录总览

```text
skes-apps/sep-aeb/
├── main.c                             日志、入口、运行轮询
├── sep-aeb.c / sep-aeb.h               消息处理、事件/工况关联、生命周期与版本
├── aeb-plugin.c                       插件目录扫描、配置读取、dlopen/dlsym
├── include/aeb-strategy-adapter.h      策略插件 ABI 与事件状态枚举
├── sep-aeb.json                        日志和插件启用配置
├── sep.ini                            SEP 启动配置
├── CMakeLists.txt                      可执行文件构建、符号导出、安装
├── sep-aeb-test.py                     手工消息发送样例
├── README.md                          仅有“AEB决策”标题
└── plugins/
    ├── CMakeLists.txt                  纳入以下两个插件
    ├── aeb-strategy-rtw/
    │   ├── aeb-strategy-rtw.c          制动决策适配
    │   ├── plugin.json                查询清单和策略参数
    │   └── CMakeLists.txt
    └── aeb-strategy-collision-avoidance/
        ├── aeb-strategy-collision-avoidance.c  距离输出适配
        ├── plugin.json
        └── CMakeLists.txt

skes-3rd-party/aeb-strategy/
├── aeb_strategy.c                      实际算法、状态机和参数设置
├── AEB_strategy.h                      ExtU / ExtY 和算法接口
├── rtwtypes.h / rtw_solver.h / rtw_continuous.h
└── CMakeLists.txt
```

实际算法文件名是小写 `aeb_strategy.c`，头文件为 `AEB_strategy.h`，在区分大小写的文件系统上需使用准确名称。文件头注明算法起源为 Simulink 生成代码；当前文件还包含手工扩展的踏板门槛、液压延迟及日志逻辑，应以当前实现为准。

<a id="architecture"></a>
## 三、核心架构设计

### 3.1 跨进程数据流

```mermaid
flowchart LR
    perception["上游感知服务"] -->|"/skes/event：source=aeb"| relay["SKES 消息中转"]
    can["车辆 CAN 数据"] --> filter["filter_sep"]
    filter -->|"filter_table / query response"| relay
    relay --> aeb["sep-aeb"]
    aeb -->|"properties / query request"| relay
    relay --> filter
    aeb --> plugin["aeb-strategy-rtw"]
    plugin --> strategy["aeb-strategy 算法库"]
    strategy --> plugin
    plugin --> aeb
    aeb -->|"/skes/filter：properties / AEB"| relay
    relay --> bridge["skes-aeb2vcu 的 AEB 属性路径"]
    bridge --> tx["本机 CAN 发送服务 / 车辆"]
```

`sep-aeb` 的发布句柄连接 `tcp://127.0.0.1:19225`，订阅句柄连接 `tcp://127.0.0.1:19226`，使用 `skes_linker_init(..., false, ...)`。这些是本机 SKES 消息接口，不是车辆 CAN 端口。源码中的 relay 对 `filter`、`event` 消息有转发路径。依据：`sep-aeb.c:879-893`，仓库 `skes-core/skes-relay/skes-relay.c:241-267,296-323`。

### 3.2 线程与启动顺序

```mermaid
flowchart TD
    start["main"] --> config["按启动工作目录读取 sep-aeb.json"]
    config --> cd["切换到可执行文件所在目录；初始化日志"]
    cd --> new["sep_aeb_new：复制配置、创建 SUB/PUB"]
    new --> run["sep_aeb_run：扫描并初始化策略插件"]
    run --> worker["消息线程：skes_run → 回调 → 查询/计算/发布"]
    run --> mainloop["主线程每 200 ms 检查 running"]
    stop["sep_aeb_stop 接口"] --> wake["running=false；skes_break；pthread_join"]
    mainloop -->|"running=false"| release["sep_aeb_release：释放句柄、JSON、插件和实例"]
```

主应用只有一个消息工作线程，插件的 `start/stop` 当前是空实现，没有独立的周期计算线程。主线程的 200 ms 休眠用于检查运行标志，**不是算法运行周期**。算法在事件/属性消息触发的路径上执行。

`sep_aeb_stop()` 已包含唤醒阻塞接收的 `skes_break()`，但 `main()` 没有主动调用它，也没有安装 `SIGTERM/SIGINT` 的收尾处理。图中的 stop 是已有 API，不表示已由入口接入。`SIGUSR1` 只循环切换日志等级。依据：`main.c:99-108,119-168`、`sep-aeb.c:896-969`。

按代码定位生命周期时，可以沿下面这组接口阅读。

| 函数 | 主要动作 | 与下一步的关系 |
| --- | --- | --- |
| `get_config()`、`init_log()` | 读主 JSON，设置日志。 | 配置随后传给 `sep_aeb_new()`。 |
| `sep_aeb_new()` | 分配状态，复制配置，创建消息句柄。 | 成功后进入 run。 |
| `sep_aeb_run()` | 置运行标志，加载插件，创建消息线程。 | 插件加载结果未作为线程启动前的成功门槛。 |
| `do_sre_msg_poller()` | 阻塞等待消息并调用分发回调。 | 事件与工况在此线程中关联并计算。 |
| `sep_aeb_stop()` | 清运行标志，唤醒并等待消息线程结束。 | API 已提供，入口尚未接入。 |
| `sep_aeb_release()` | 释放消息句柄、JSON、请求 ID、插件和实例。 | 当前自身不先执行 stop/join。 |

### 3.3 事件与工况的关联状态

实例保留一个 `json_aeb` 事件、一个 `json_input` 输入对象、一个 `aeb_query_msg_id`，以及 `status_type` 和等待标志 `is_query_aeb_properties`。这是一组单槽状态，没有按相机、目标或请求 ID 建立队列。

| 状态 | 保存什么 | 什么时候改变 |
| --- | --- | --- |
| `json_aeb`、`status_type` | 本轮选中的感知事件及其状态。 | 有效新事件覆盖旧事件；成功发布后清空/复位。 |
| `aeb_query_msg_id` | 当前工况查询的关联 ID。 | 新查询生成并替换；成功发布或释放实例时清理。 |
| `is_query_aeb_properties` | 是否允许工况回调触发本轮计算。 | 发起查询后置真；准备计算前置假。它不表示五项工况已齐全。 |
| `json_input` | 已接收工况及随后补入的目标距离角度。 | 工况回调创建/更新；计算成功后删除，失败时可能残留。 |
| `asa`、`json_config` | 当前插件实例和主配置副本。 | 启动初始化、退出释放；不随每轮消息重建。 |

这些状态属于主程序。算法库中的 `rtDW`、`rtY` 则保存跨轮次的制动状态和输出；主程序清理一轮 JSON，不等于把算法的制动状态也清零。依据：`sep-aeb.c:28-40,621-640`、`aeb_strategy.c:48-56`。

```mermaid
flowchart TD
    event["收到 source=aeb 且含 rear 相机的事件"] --> save["保存第一个符合条件的 AEB 事件及 status"]
    save --> cached{"json_input 已存在？"}
    cached -->|"否"| query["生成新 msg_id；按插件清单发布工况查询"]
    query --> wait["置等待标志；等待 query response 或 filter_table"]
    wait --> attrs["匹配属性名，构建 json_input"]
    attrs --> nonempty{"json_input 非空？"}
    nonempty -->|"是"| parse["加入后方目标距离、角度"]
    cached -->|"是"| parse
    parse --> eval["调用插件 evaluate"]
    eval -->|"成功"| post["发布 properties / AEB；清理本轮事件与输入"]
    eval -->|"失败"| retain["保留部分状态；当前路径不自动重试"]
```

工况消息先到而事件尚未保存时，`on_msg_filter()` 直接返回，不会预先缓存这些工况。事件后到时通常要重新查询。等待过程中，新事件可以覆盖旧事件，并在没有输入对象时替换查询 ID；只有当前 ID 的查询响应会被接受。没有定时查询超时处理、数据过期判断，也没有等齐五个属性再计算的完整性门槛。依据：`sep-aeb.c:28-40,484-489,522-640,675-749,791-848`。

<a id="modules"></a>
## 四、核心模块深度分析

<a id="event-input"></a>
### 4.1 事件输入：后方目标与状态

`on_msg_event()` 解析消息头，再遍历根对象的 `data`。它查找 `source=aeb`（忽略大小写），并要求该事件内部至少有一项 `camera.position=rear`（此处比较忽略大小写）。只保存第一个符合条件的 AEB 事件。

| 字段 | 当前作用 |
| --- | --- |
| 外层 `type`、`data` | 消息头解析器要求两者存在；本事件处理器没有额外强制 `type=alarm` 或 `action=post`。 |
| `source` | 筛选 AEB 事件。 |
| `status` | `triggered`、`normal`、`disabled` 映射为插件状态；缺失或其他字符串按 `disabled` 处理。 |
| `camera.position` | 当前有效入口只接受后方 `rear`。虽有左右目标赋值代码，但前面的后方筛选使左右分支不能通过正常路径。 |
| `alarm.trigger` | 仅打印日志，不用作决定是否触发算法的条件。 |
| `bounding_boxes[].detected_position.distance/angle` | 写入 `distance_rear`、`angle_rear`；左右字段置 null。多个目标依次覆盖，最终使用最后处理到的目标，不按最近距离或置信度选目标。 |
| 图像、坐标、相机 ID | 主要用于日志；不在此执行图像识别。 |

以下是便于阅读的结构样例，数值用于说明字段位置，不是已执行的制动测试。`rear` 使用小写，是因为后续实际赋值分支使用区分大小写的 `strcmp()`。

```json
{
  "action": "post",
  "type": "alarm",
  "data": [
    {
      "source": "aeb",
      "status": "triggered",
      "data": [
        {
          "camera": {"id": 1, "position": "rear"},
          "alarm": {"trigger": true},
          "bounding_boxes": [
            {"detected_position": {"distance": 4.0, "angle": 90.0}}
          ]
        }
      ]
    }
  ]
}
```

`parse_aeb()` 首次调用时不填输入，只判断是否存在后方相机；后续调用才提取目标。`distance/angle` 的日志分支做了数字检查，赋值分支却直接解引用指针。若存在 `detected_position` 而缺少这两个字段，可能崩溃；“日志里检查过类型”不代表后续已安全拒绝。依据：`sep-aeb.c:234-450,656-709`。

<a id="vehicle-input"></a>
### 4.2 工况输入：查询与变化上报

默认插件的 `configuration.properties.queries` 定义以下五个查询名，名称匹配使用区分大小写的 `strcmp()`。

| 查询属性名 | 插件输入 | 插件输入对象缺项/null 时的行为 |
| --- | --- | --- |
| `VehSpeed` | `ExtU.VehSpeed`，算法中除以 3.6 | 缺失/null 为 0，负数归 0；算法按 km/h 输入处理。 |
| `CurrentGear` | `ExtU.CurrentGear` | 缺失/null 或负数为 1；插件将 0 视为倒挡。 |
| `VCU_IP_HCT1_Drv_ACC_Ped` | `ExtU.Drv_ACC_Ped` | 缺失/null 为 0；适配器也认识短名 `Drv_ACC_Ped`，但主程序只收录查询清单中的属性。 |
| `VCU_IP_HCT1_Drv_BRK_Ped` | `ExtU.Drv_BRK_Ped` | 缺失/null 为 0；当前算法的司机接管判断没有使用这个成员。 |
| `HCT1_Drv_BRK_Ped` | 同名 `ExtU` 成员 | 缺失/null 为 0；这是当前司机制动接管门槛实际使用的字段。 |

距离默认 100、角度默认 90；距离负数归 0，角度限制在 0～180。状态为 `triggered` 时，后方距离或角度缺失/null 会让插件计算失败。适配器对存在且非 null 的节点直接取 `valuedouble`，不是完整的数字类型校验。踏板物理量的量纲、量程需按车辆协议和上游解码核对，不能仅由字段名解释为统一百分比。依据：RTW 插件 `aeb-strategy-rtw.c:45-121`、`aeb_strategy.c:425-451`。

所有工况消息要求外层 `type=properties`，同时满足以下二者之一：

| 路径 | 内层类型与附加条件 | 数值读取 |
| --- | --- | --- |
| 查询响应 | `action=response`、`data.type=query`，且 `msg_id` 与当前请求完全相同。 | 读取并转为整数后的 `result=0` 才取值；缺失/非零时往输入加入 null。优先 `value`，其次 `data`。 |
| 变化上报 | `action=post`、`data.type=filter_table`。 | 无需查询 ID 和 result；同样优先 `value`，其次 `data`。 |

默认请求的主体结构如下，实际 `msg_id` 由 UUID 生成器创建，条目还带时间戳；这里省略非关键字段。

```json
{
  "msg_id": "当前生成的UUID",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "query",
    "data": [
      {"index": -1, "property_name": "VehSpeed", "data_type": "double"},
      {"index": -1, "property_name": "CurrentGear", "data_type": "double"},
      {"index": -1, "property_name": "VCU_IP_HCT1_Drv_ACC_Ped", "data_type": "double"},
      {"index": -1, "property_name": "VCU_IP_HCT1_Drv_BRK_Ped", "data_type": "double"},
      {"index": -1, "property_name": "HCT1_Drv_BRK_Ped", "data_type": "double"}
    ]
  }
}
```

对应响应的完整五项属性样例如下。示例 ID 是占位说明，联调时必须替换为刚收到的真实请求 ID；外层 `version/id/ts` 等非关键字段仍省略。

```json
{
  "msg_id": "当前生成的UUID",
  "action": "response",
  "type": "properties",
  "data": {
    "type": "query",
    "data": [
      {"index": -1, "property_name": "VehSpeed", "data_type": "double", "value": 7.2, "result": 0},
      {"index": -1, "property_name": "CurrentGear", "data_type": "double", "value": 0, "result": 0},
      {"index": -1, "property_name": "VCU_IP_HCT1_Drv_ACC_Ped", "data_type": "double", "value": 0, "result": 0},
      {"index": -1, "property_name": "VCU_IP_HCT1_Drv_BRK_Ped", "data_type": "double", "value": 0, "result": 0},
      {"index": -1, "property_name": "HCT1_Drv_BRK_Ped", "data_type": "double", "value": 0, "result": 0}
    ]
  }
}
```

变化上报的形状可从上例对照理解：外层改为 `action=post`，内层改为 `type=filter_table`，属性值通常放在 `data`，无需当前查询 ID 或 `result`。这是另一种可接受输入，程序并不要求先收到查询响应才接受它。

`data_type` 缺失只记录警告，不阻止读取。数值获取函数的返回值未检查，缺失或类型不对时可能保留局部初值 0。

这里有两个不同层次的“缺失”，会产生不同结果。以前面表格的 `CurrentGear` 为例：

| 消息中的实际情况 | 消息处理层写入的 `json_input` | 插件最终如何解释 |
| --- | --- | --- |
| 没有该属性条目，且输入中也没有旧值 | 不添加 `CurrentGear`。 | 插件缺项回退为 1，即非倒挡。 |
| 查询条目的 `result` 缺失或转换后非零 | 添加 `CurrentGear:null`。 | 插件 null 回退为 1。 |
| 上报条目存在，或查询条目转换后 `result=0`，但 `value/data` 均缺失 | 添加 `CurrentGear:0`。 | 按倒挡处理。 |
| 上述允许取值的条目中，`value` 为 null/字符串等非数字，即使另有合法 `data` | 优先选择存在的 `value`，转换失败后仍写 0，不再回退读取 `data`。 | 按倒挡处理。 |

所以，“插件缺项时默认非倒挡”不能推广为“任意格式错误都会回退为非倒挡”。`cJSON_GetInt32Value()` 也没有检查整数性，`result=0.5` 会经整数转换变成 0；接口发送方仍应提供整数结果码。依据：`sep-aeb.c:586-602`，仓库 `skes-3rd-party/cjson-git/cJSON.c` 中的 `cJSON_GetDoubleValue()`、`cJSON_GetInt32Value()`。

处理器只检查输入对象非空，不检查五项齐全或新鲜度。收到一条匹配的 `filter_table` 属性也可能开始本轮计算，其余属性使用默认值。等待标志在调用算法前就清除，算法失败后保留的输入可能由后续事件再次使用。依据：`sep-aeb.c:484-647,791-848`。

<a id="plugins"></a>
### 4.3 插件加载与接口边界

`aeb_strategy_adapter_t` 定义 `init/start/stop/is_running/query/evaluate` 函数指针，导出工厂函数 `aeb_strategy_adapter_create()` 和释放函数 `aeb_strategy_adapter_release()`。主程序通过 `dlopen(..., RTLD_LAZY)` 加载插件 `.so`，通过 `dlsym()` 取得工厂和释放入口。

加载过程为：扫描当前目录下的 `plugins/` → 读取候选目录的 `plugin.json` → 取得 `plugin.name` → 在主配置 `plugins.aeb.<name>.enabled` 中确认启用 → 加载对应库 → 调用 `init` 和 `start` → 首个成功后停止扫描。

虽然实现读取了 `plugins.aeb.default.name`，但获得的 `default_name` 没有用于选择插件；若同时启用多个插件，不能把这个字段视为优先级规则。目录枚举没有排序，实际选择取决于首个成功的启用项。当前模板只启用 RTW 插件。

| 插件 | 默认启用 | 查询与输出 |
| --- | --- | --- |
| `aeb-strategy-rtw` | 是 | 查询五项工况；输出 `AEBActivateCmd`、`FlashCmd`、`AlarmCmd`、`BrkCurCmd_Front`、`BrkCurCmd_Rear`、`Rear_warning`。 |
| `aeb-strategy-collision-avoidance` | 否 | 只查询 `CurrentGear`；输出 `XDistance`、`YDistance`，非触发/非倒挡等路径以 100、100 输出；不是默认制动输出插件。 |

插件调用主程序提供的 `skes_plugin_load_config()` 等帮助函数；主目标 CMake 的 `ENABLE_EXPORTS ON` 用于导出这些符号。启用算法插件不仅需要 `.so`，还需要它的 `plugin.json` 和算法库。插件的 `dependencies` 字段未在此实现为依赖解析。

加载失败不一定使进程启动失败：`sep_aeb_run()` 不检查 `skes_load_plugins()` 的返回值，扫描函数也可能在未取得插件实例时返回 0。心跳正常或进程存在不足以证明策略可用。依据：`aeb-plugin.c:19-55,108-146,212-403`、`include/aeb-strategy-adapter.h:17-43`、`sep-aeb.c:921-936`、模块 CMake 第 62-65 行。

<a id="evaluation-gate"></a>
### 4.4 默认 RTW 插件如何决定是否调用算法

这里需区分**感知事件状态**和**算法内部制动状态**。前者是 `triggered/normal/disabled`，后者保存在算法库全局状态中。

| 感知事件状态 | 档位条件 | 算法调用前的内部状态 | 插件动作 |
| --- | --- | --- | --- |
| `triggered` | 倒挡 | 任意状态 | 调用 `AEB_strategy_step()`。 |
| `normal`、`disabled`、`none` 或其他 | 倒挡 | 已在 Activate / NormalExit | 调用 `AEB_strategy_step()`，继续推进已有状态。 |
| `normal`、`disabled`、`none` 或其他 | 倒挡 | 尚未制动或已经结束 | 重新初始化算法，本次输出全零。 |
| 任意状态 | 非倒挡 | 任意状态 | 重新初始化算法，本次输出全零。 |

因此，收到 `normal` 或 `disabled` 不等于立刻解除已有制动。是否继续及何时退出，还取决于倒挡、算法状态、目标距离、车速、踏板和后续消息是否继续到达。触发状态下缺目标距离或角度会先返回失败，不能把它解释为自动发布零输出。依据：RTW 插件 `aeb-strategy-rtw.c:47-62,127-193`，`aeb_strategy.c:983-985`。

<a id="algorithm"></a>
### 4.5 算法库：距离、司机接管和状态机

这一节按一次 `step()` 内的处理顺序展开：先检查司机是否接管，再算距离和制动请求，随后推进状态，最后计算电流输出。

#### 4.5.1 司机制动接管

**司机接管先于目标距离计算。** `AEB_strategy_step()` 使用 `HCT1_Drv_BRK_Ped` 和 `Brake_Pedal_Travel` 比较：

| 配置门槛 | 退出 AEB 的条件 | 条件未达到时 |
| --- | --- | --- |
| `Brake_Pedal_Travel=0` | 踏板值大于 0（按代码的浮点比较宏）。 | 踏板为 0 时仍可继续 AEB。 |
| `Brake_Pedal_Travel>0` | 踏板达到或超过门槛。 | 轻踩但低于门槛时仍可继续 AEB。 |

接管分支调用内部状态初始化函数并返回清零的输出；它没有调用参数初始化，因此已设置的策略参数保留。当前模板门槛为 5.0。`VCU_IP_HCT1_Drv_BRK_Ped` 与 `HCT1_Drv_BRK_Ped` 是不同输入，排障时需抓到后者。依据：`aeb_strategy.c:425-446,873-920,968-972`。

#### 4.5.2 目标距离与制动请求

对正常数字输入，可将计算理解为 `X=|distance×cos(angle)|`、`Y=|distance×sin(angle)|`，角度为度。默认适配器把角度限制在 0～180，在该范围有效距离非负，算法用于纵向判断的正弦分量与 Y 一致。车速换算为 `v=VehSpeed/3.6` 后：

```text
base_distance = max(Y_safe, v² / Y_safe + v × 0.75 + Y_buffer)
hydraulic_distance = v × Hydraulic_Delay_ms / 1000
trigger_distance = base_distance + hydraulic_distance

横向条件：X <= X_safe
后方提示：横向条件满足，且 Y < Y_warning
制动请求：横向条件满足，且 CurrentGear == 0，且 Y <= trigger_distance
```

这是当前代码中的判定式，不是车辆经过实测保证的停车距离。正值 `Y_safe` 是当前参数设置接口的正常有效范围；计算辅助函数另含非正值退化处理。`Max_Reverse_Speed_kmh` 在当前文件中用于液压延迟调试表及边界日志，没有作为实时车速限幅或禁止制动的开关。依据：`aeb_strategy.c:312-392,448-595,975-980`。

#### 4.5.3 制动状态与退出保持

首次调用进入 `IN_Start`，即使当前距离满足制动条件，也先输出未激活；后续调用才能进入 `IN_Activate`。

```mermaid
stateDiagram-v2
    [*] --> Start: 首次 step
    Start --> Activate: 后续 step 满足制动请求
    Activate --> NormalExit: 无制动请求且速度不高于3m/s且加速踏板小于0.375
    Activate --> Activate: 其他输入
    NormalExit --> None: 保持计数达到 BrkCurCmd_Count
    NormalExit --> Activate: 计数未到期且制动请求使计数回退至0
    None --> Start: 下一次 step
```

`IN_Activate` 输出 `AEBActivateCmd=1`，退出保持阶段为 2，未激活为 0。激活和退出保持期间声光命令为 1。司机接管分支可在上述正常状态转移前清零状态；非倒挡等插件重置路径也会重新初始化。

退出计数按 `step()` 调用推进。虽然模型中保存了 0.1 秒步长，主程序没有保证每 100 ms 调用一次；因此 `BrkCurCmd_Count=5` 不能直接认定为现场固定保持 500 ms。计数成员为 `int8_T`，参数设置没有相应上界限制，大计数配置需额外验证。依据：`aeb_strategy.c:598-774,850-899,922-944`、`AEB_strategy.h:52-59`。

更精确地说，进入 NormalExit 的那次调用先把计数清为 0；若之后持续没有新的制动请求，模板值 5 对应再调用五次后结束保持。在保持中重新出现请求时，仅在计数尚未到期的分支回退计数；到期分支先于重新触发分支判断。这些细节也不能只用“告警结束后延时一会儿”代替。

#### 4.5.4 前后桥电流

进入激活子系统时以前后桥 offset 初始化记忆值，再按 step 向目标值推进。当前插件模板将 offset、max 都设为 150，step 为 0，所以不能把“step=0”单独理解为关闭电流输出；整个组合需要一起看。实现也不是一般的任意方向限幅器：当差值超过 step 时使用的是“旧值 + step”，后桥目标还经过 `int32_T` 局部变量。异常或非整数参数不应按理想平滑曲线推断。依据：`aeb_strategy.c:635-636,653-654,780-823`。

#### 4.5.5 用一组数值串起整条链路

下面按源码串起前面的事件、查询及响应样例。消息交互顺序仍是静态推演；其中算法距离和输出已用原算法库在主机上单独核验，见 §8.4。假设程序已用仓库 RTW 模板初始化，感知状态一直为 `triggered`，后方目标距离 4 m、角度 90°，工况为 §4.2 响应样例中的倒挡、7.2 km/h、三个踏板均为 0。

先算判定条件：

```text
v = 7.2 / 3.6 = 2 m/s
X ≈ 0 m，Y = 4 m
base_distance = max(3, 2²/3 + 2×0.75 + 2) ≈ 4.833 m
hydraulic_distance = 0 m（模板 Hydraulic_Delay_ms=0）
trigger_distance ≈ 4.833 m
```

因此横向条件和纵向条件均满足，且倒挡成立，形成内部制动请求。但是否输出激活，还要看这已经是第几次算法调用。

| 步骤 | 消息与算法动作 | 可以从代码推导的结果 |
| --- | --- | --- |
| 1. 第一轮事件 | `on_msg_event()` 保存后方事件，发布查询 Q1。 | 仅查询阶段不计算，也没有本轮决策输出。 |
| 2. 回复 Q1 | 五项工况填入输入，加入目标距离角度，首次调用算法。 | 进入 Start：激活/声光/电流为 0，`Rear_warning=1`；封装并发布结果，清理本轮 JSON。 |
| 3. 第二轮同样事件与工况 | 重新查询 Q2，用 Q2 对应响应再次调用算法。 | 算法保留上轮 Start 状态，进入 Activate：激活=1、声光=1、前后桥电流各 150、`Rear_warning=1`。 |
| 4. 下一轮司机踩到 5.0 | 收到新的完整事件与匹配工况，`HCT1_Drv_BRK_Ped=5.0`。 | 达到模板接管门槛，算法清零状态和输出；六项输出均为 0。 |

这个过程说明了三个独立条件：要有关联正确的消息，才会调用算法；距离满足触发条件，还需推进内部状态；计算结果发布后，还需下游处理才能形成车辆动作。步骤 2、3 的间隔取决于消息实际到达时间，不能从模型步长推断为固定 100 ms。

<a id="decision-output"></a>
### 4.6 决策输出与下游

成功计算后，`post_filter_result()` 遍历插件输出对象，把每个成员封装成 `index=-1`、`property_name=<成员名>`、`data_type=double`、`data=<数值>`，在 `/skes/filter` 发布外层 `type=properties`、`action=post`、内层 `data.type=AEB` 的消息。

| 输出属性 | 当前代码中的含义 | 阅读边界 |
| --- | --- | --- |
| `AEBActivateCmd` | 0：未激活；1：激活；2：退出保持阶段。 | 是决策状态编码，不能只按布尔量解释。 |
| `FlashCmd` | 状态机激活/退出保持时为 1，否则相应路径为 0。 | 表示提示命令，不是灯具状态回读。 |
| `AlarmCmd` | 状态机激活/退出保持时为 1，否则相应路径为 0。 | 表示提示命令，不是报警器动作确认。 |
| `BrkCurCmd_Front` | 前桥制动电流命令数值。 | 与模板参数及状态相关，物理缩放需结合车辆协议。 |
| `BrkCurCmd_Rear` | 后桥制动电流命令数值。 | 与模板参数及状态相关，物理缩放需结合车辆协议。 |
| `Rear_warning` | 目标处于横向范围且纵向小于提示距离时为 1。 | 可以在尚未进入 Activate 时已经为 1；司机接管返回的全零结果除外。 |

算法 `ExtY` 还含 `XDistance/YDistance`、基础距离、液压提前距离、最终触发距离等中间量，默认 RTW 适配器只选择上述六项发布。查看普通决策输出时，不能假定所有算法中间量都在消息中。依据：`AEB_strategy.h:77-89`、RTW 插件 `aeb-strategy-rtw.c:185-191`。

以下仅展示默认插件六项输出的封装形状，数值为全零示例，不表示前面的事件样例一定产生此结果。

```json
{
  "action": "post",
  "type": "properties",
  "data": {
    "type": "AEB",
    "data": [
      {"index": -1, "property_name": "AEBActivateCmd", "data_type": "double", "data": 0},
      {"index": -1, "property_name": "FlashCmd", "data_type": "double", "data": 0},
      {"index": -1, "property_name": "AlarmCmd", "data_type": "double", "data": 0},
      {"index": -1, "property_name": "BrkCurCmd_Front", "data_type": "double", "data": 0},
      {"index": -1, "property_name": "BrkCurCmd_Rear", "data_type": "double", "data": 0},
      {"index": -1, "property_name": "Rear_warning", "data_type": "double", "data": 0}
    ]
  }
}
```

`post_filter_result()` 使用 `cJSON_GetArraySize/GetArrayItem` 遍历输出，但插件输出是对象；仓库 cJSON 的这些 API 按子节点遍历，此处利用成员的 `string` 取得属性名。阅读时应同时核对对象和成员名，不应因 API 名带 Array 就断言插件必须返回数组。

`skes-aeb2vcu` 的对应解析器消费前五个命令字段，且受其 `aeb_enabled` 开关控制；这一路没有读取 `Rear_warning`。两程序同用 `filter` 主题，但 `sep-aeb` 的输入 `filter_table/query` 与其输出 `AEB` 是不同的业务类型。

结果发布调用的返回值没有用于重试，调用后本轮输入、事件和请求 ID 即被清理。日志 `post evaluate result to skes relay` 说明走到发送路径，不能证明 VCU 已收到或车辆已执行。依据：`sep-aeb.c:453-481,621-641,727-747`，仓库 `skes-apps/skes-aeb2vcu/skes-aeb2vcu.c:468-521`。

### 4.7 心跳、版本与其他主题

心跳请求要求有 `msg_id` 且 `action=request`，响应将名称改为 `sep-aeb`、设置模块 UUID 并增加计数。版本主题处理协议版本和模块版本；模块版本请求回复 `0.1.0.16`，不应把协议库版本、插件 `0.0.1` 或安装包版本混为一谈。

设备数据、原始设备数据、定位回调当前只打印日志并返回失败，没有在这些路径上更新算法工况。外层消息回调也可能在“已发起异步查询、正在等待”时返回 `-1`；底层 `do_skes_recv_msg()` 没有使用该回调返回值实现自动重试。依据：`sep-aeb.c:66-211,222-231,650-653,756-788`，仓库 `skes-3rd-party/skes-linker-git/skes-linker.c:501-527`。

<a id="build"></a>
## 五、构建、配置与部署

### 5.1 配置分层

| 文件 | 当前内容 / 读取时机 |
| --- | --- |
| `sep.ini` | `enabled=true`、`name=sep-aeb`、`param=`；由 SEP 启动脚本读取。 |
| `sep-aeb.json` | 主配置；日志 level=4、count=5、size=`20M`、file=`../logs/sep-aeb.log`；启用 RTW、禁用 collision 插件。 |
| `plugins/aeb-strategy-rtw/plugin.json` | 插件元数据、五项查询清单和制动参数；RTW 初始化时加载并保存在插件实例中。 |
| `plugins/aeb-strategy-collision-avoidance/plugin.json` | 另一插件配置；只查询档位，strategy 为空对象。 |

`main()` 在 `skes_change_proc_dir()` **之前**读取 `sep-aeb.json`，因此主配置先相对于启动时的工作目录定位。随后才切换到可执行文件目录，扫描 `plugins/`、加载插件配置。仓库 `skes-sepd.sh` 会先进入应用目录再启动程序；手动从其他目录执行绝对路径时，两种定位基准可能不一致。依据：`main.c:111-125`，仓库 `skes-core/skes-utils/utils.c:1356-1369`、`skes-scripts/skes-sepd.sh:119-149`。

入口保留了读写 `sep-aeb.ini` 日志等级的静态函数，但当前主流程未调用，安装规则也未安装该 INI。`sep_aeb_run()` 读过 `config.json` 后立即释放字符串，没有用于配置解析。这两处不能替代当前的 `sep-aeb.json` 配置入口。

### 5.2 默认 RTW 策略参数

| 参数 | 插件模板值 | 作用 |
| --- | --- | --- |
| `BrkCmd_Rear_X_Safe_Distance` | 2.5 | 横向进入判断范围。 |
| `BrkCmd_Rear_Y_Safe_Distance` | 3.0 | 纵向制动阈值公式参数。 |
| `BrkCmd_Rear_Y_Safe_Buffer_Distance` | 2.0 | 纵向制动公式的缓冲项。 |
| `BrkCmd_Rear_Y_Warning_Distance` | 10.0 | 后方提示距离。 |
| `BrkCurCmd_Step` | 0 | 每次算法调用的电流推进参数。 |
| `BrkCurCmd_Count` | 5 | 退出保持的调用计数门槛。 |
| `BrkCurCmd_Rear_Offset`、`BrkCurCmd_Front_Offset` | 均为 150 | 进入电流子系统时的初始记忆值。 |
| `BrkCurCmd_Rear_Max`、`BrkCurCmd_Front_Max` | 均为 150 | 制动电流目标参数。 |
| `Brake_Pedal_Travel` | 5.0 | 司机制动接管门槛；0 的特殊含义见 §4.5。 |
| `Hydraulic_Delay_ms` | 0 | 液压延迟提前距离的时间参数。 |
| `Max_Reverse_Speed_kmh` | 15.0 | 当前用于边界调试输出。 |

这些是仓库模板值，不代表设备上正在使用的值。RTW 初始化先调用 `AEB_strategy_initialize()` 恢复库默认值，再用插件配置覆盖。例如，C 代码回退的 step/count 为 35/3、最大电流为 250，与插件 JSON 的 0/5/150 不同。配置缺失时仍可能回退运行，不能只根据进程能启动判断参数已正确生效。

插件初始化加载 `plugin.json` 一次；后续 `do_initiate()` 使用保存的配置对象重新设置算法，未重新从磁盘读取。修改磁盘配置不等于运行实例已热更新。10 月 23 日新增的配置日志打印的是策略 JSON 对象，参数设置接口还可能拒绝某些值，因此日志本身不能代替最终参数有效性核对。依据：RTW 插件 `aeb-strategy-rtw.c:196-267,306-313`，`aeb_strategy.c:901-980`。

### 5.3 构建与安装产物

上级工作树 `skes-apps/CMakeLists.txt:19` 纳入 `sep-aeb`。模块构建使用 C99、GNU 扩展和 `RelWithDebInfo`，主目标编译当前目录下的 C 文件，链接 `skes-linker`、`skes-utils`、`skes-log`、`nanomsg`、curl、SSL、crypto、z、pthread、rt。两个插件均作为共享库构建，并依赖 `aeb-strategy`。

```text
<安装位置>/
├── apps/sep-aeb/
│   ├── sep-aeb
│   ├── sep.ini
│   ├── sep-aeb.json
│   └── plugins/
│       ├── aeb-strategy-rtw/
│       │   ├── libaeb-strategy-rtw.so
│       │   ├── libaeb-strategy.so
│       │   └── plugin.json
│       └── aeb-strategy-collision-avoidance/
│           ├── libaeb-strategy-collision-avoidance.so
│           ├── libaeb-strategy.so
│           └── plugin.json
└── lib/                               模块安装规则复制的 cJSON 动态库
```

主程序符号导出和 `$ORIGIN` 相关 RPATH 都与插件加载有关；缺共享库时应核对安装产物和目标 ABI，而不只查看 `enabled`。完整构建依赖顶层工具链和第三方包配置，本报告不把此子目录视为可脱离仓库直接编译的工程。依据：模块及两个插件的 `CMakeLists.txt`。

### 5.4 日志等级与定位顺序

本仓库 `skes-log` 用“当前等级小于等于消息等级”控制是否打印，数值越小，保留的信息越多。

| 配置等级 | 会保留的常规日志 | 对本程序排障的意义 |
| --- | --- | --- |
| 0：DEBUG | DEBUG 及以上，含 FATAL、ALL | 包含查询内容及更完整的匹配诊断。 |
| 1：INFO | INFO 及以上 | 包含 event/filter 收包原文和结果发布日志。 |
| 2：NOTICE | NOTICE 及以上 | 包含策略配置、算法输入输出、状态转移、司机接管日志。 |
| 3：WARNING | WARNING、ERROR、FATAL、ALL | 常规配置及计算过程日志会被过滤。 |
| 4：ERROR | ERROR、FATAL、ALL | 当前主 JSON 的默认值；配置和正常计算日志被过滤，`SKES_LOG_ALL` 启动信息仍可见。 |
| 5：FATAL | FATAL、ALL | 保留致命错误和显式 ALL 信息。 |
| 6：ALL | 仅 `SKES_LOG_ALL` 信息 | 这里 ALL 是一种日志消息等级，设为 6 不表示打开所有 DEBUG 日志。 |
| 7：SILENT | 上述宏均不输出 | 以当前宏中的等级判断为准。 |

所以，在默认等级 4 下，“没有 `strategy config` 或 `begin to evaluate AEB` 日志”不能证明初始化或计算未执行。按链路定位时，依次关注 `received skes event` → `query properties` → `received SCP filter data` → `begin/ended to evaluate AEB` → `post evaluate result`；结合本轮请求 ID 判断属于哪次输入。

`SIGUSR1` 会把当前等级递增，到最大值后循环到最小值；当前信号处理器未调用保存 INI 的函数，不能据此认为日志等级会持久化。依据：`main.c:73-108`，仓库 `skes-3rd-party/skes-log/skes-log.h:223-230,250-286`。

<a id="changes"></a>
## 六、近期提交变化

以下为当前 `main_ui` 历史中与主模块及算法库有关的近期提交，结论同时核对最终工作树，不能只看提交说明。

| 日期 | 提交 | 当前代码体现 |
| --- | --- | --- |
| 2026-10-23 | `ba64e69` | 将误用为函数调用的 `SKES_LEVEL_INFO/DEBUG` 改回 `SKES_LOG_INFO/DEBUG`，修正前一笔日志修改带来的编译问题。 |
| 2026-10-23 | `c956718` | 程序版本从 `0.1.0.15` 改为 `0.1.0.16`。 |
| 2026-10-23 | `1111acc` | RTW 初始化输出策略配置；event/filter 原始消息降到 INFO，查询等日志调整为 DEBUG；算法增加司机接管时的踏板值和门槛日志。 |
| 2026-10-22 | `ca68ae5` | 参数设置允许 `Brake_Pedal_Travel=0`；0 时仅正踏板值触发司机接管，正门槛时达到门槛才接管。 |
| 2026-10-19 | `444382a` | 适配器头文件补 `stdbool.h`。 |
| 2026-10-19 | `622dbfe` | 模块版本查询实际调用取版本函数；stop 在 join 前调用 `skes_break()`。入口未调用 stop 的边界仍存在。 |
| 2026-10-19 | `9726d6b` | 插件初始化失败并释放后把适配器指针置空。 |
| 2026-10-19 | `e9b6444` | 将插件工厂/释放函数名中的 `adpater` 拼写改为 `adapter`；部署时需保持主程序与插件导出符号一致。 |

复核提交可使用只读命令：

```bash
git -C /home/tronlong/lyp/code/skes log -12 --oneline -- skes-apps/sep-aeb skes-3rd-party/aeb-strategy
git -C /home/tronlong/lyp/code/skes show ca68ae5 -- skes-apps/sep-aeb skes-3rd-party/aeb-strategy
git -C /home/tronlong/lyp/code/skes diff HEAD -- skes-apps/sep-aeb skes-3rd-party/aeb-strategy
```

<a id="boundaries"></a>
## 七、失败路径与实现边界

下表为静态源码可见行为及由此推导的风险，未声称已经在目标板复现。

| 场景 | 代码行为与影响 | 依据 |
| --- | --- | --- |
| 插件缺失或初始化失败 | 消息线程仍可能启动；无有效 `asa->evaluate` 时不能产出结果。 | `sep-aeb.c:851-876,921-936` |
| 缺后方目标字段 | 后方相机存在不保证距离角度存在；赋值分支直接访问字段指针，可能崩溃。 | `sep-aeb.c:290-295,385-392` |
| 多个目标 | 后写覆盖前写，没有最近目标选择；结果依赖数组顺序。 | `sep-aeb.c:302-424` |
| 工况缺失/过期 | 只要输入对象非空就可能计算；插件缺项/null 使用默认值，消息条目缺数值却可能先被写为 0，详见 §4.2；没有输入时间戳有效期检查。 | `sep-aeb.c:543-622` |
| 查询一直无响应 | 未实现定时超时、重试或周期补零输出；保持等待，后续事件还可能替换请求 ID。 | `sep-aeb.c:707-721,791-848` |
| 收到不相关事件 | 处理入口没有先清空旧事件状态；未选中新 AEB 事件时，仍可能利用残留状态进入后续路径。 | `sep-aeb.c:675-727` |
| 查询失败属性重复到达 | 失败路径用 AddNull，成功路径用替换；未统一去重，残留输入中可能出现同名键。 | `sep-aeb.c:586-602` |
| 本轮算法失败 | 等待标志已清除，但输入与事件保留；之后属性更新不一定直接重算，后续事件可能复用旧输入。 | `sep-aeb.c:617-647,716-749` |
| 查询/结果发送失败 | 发布返回值未用于错误传播或重试；成功计算后仍清理本轮状态。 | `sep-aeb.c:627-641,733-747,835-848` |
| 进程停止 | stop API 可唤醒接收，但入口没有接入 stop；release 本身也不先 join。生命周期调用顺序仍需核对。 | `main.c:145-165`、`sep-aeb.c:947-968` |
| 插件卸载 | 两个插件的 release 当前只 free 实例，没有释放保存的配置 JSON；主卸载路径也不主动调用 stop。 | 两插件文件末尾、`aeb-plugin.c:277-319` |
| 启用 collision 插件 | 局部 `ExtU input` 没有清零，也未赋值新增的 `HCT1_Drv_BRK_Ped`，但调用的算法会读取它；该替代路径需补充验证。 | collision 插件 `aeb-strategy-collision-avoidance.c:45-146`、`aeb_strategy.c:430-440` |
| 打印事件时间戳 | `ts->valuedouble` 为 double，却使用 `%ld` 打印；参数与格式不匹配，属于未定义行为，不能把对应日志值当作可靠时间戳。 | `sep-aeb.c:252-253` |

算法使用全局状态，当前主流程在单个消息线程中调用；把插件改成多线程计算或支持多车辆实例时，应重新处理状态隔离。表中实现边界不构成对目标车辆制动效果的验证结论。

<a id="verification"></a>
## 八、核验与设备排障

### 8.1 现有 Python 脚本能验证什么

`sep-aeb-test.py` 依赖 `nnpy`，使用本机 19225/19226，发送时带 SKES 二进制主题封装：1 字节主题长度、主题字符串、4 字节负载长度、JSON 负载。单独往 nanomsg 发送裸 JSON 不等于形成相同消息。底层封装依据为仓库 `skes-3rd-party/skes-linker-git/skes-linker.c:440-488`；脚本实现见第 278-296 行。

当前脚本实际只发一次固定 `msg_id` 的查询响应，然后 `break`；事件发送段被三引号注释，订阅接收段也被注释。事件模板的相机位置为 `left_side`，状态是 `normal,triggered,disabled` 的枚举说明字符串，不是当前主流程的有效后方触发样例；工况模板还缺 `HCT1_Drv_BRK_Ped`。因此原样运行不能证明完成“事件→动态查询→匹配响应→决策输出”的闭环，也没有自动断言、超时或结果判定。

若后续制作隔离环境联调，应按真实顺序：发送有效后方事件 → 收到实际查询并保留本次 `msg_id` → 回复五项有效工况 → 观察 `properties/AEB` 输出；针对状态机要提供连续输入，而不是只发一帧后假定已进入激活。此处为后续验证步骤，本次未执行该脚本。

### 8.2 排障入口

| 现象 | 优先核对的证据 |
| --- | --- |
| 有进程、无决策 | 当前目录是否读到正确 `sep-aeb.json`；RTW 是否启用；插件 `.so`、算法库及 `plugin.json` 是否完整；是否出现配置初始化日志。 |
| 感知上报了 AEB 但没有查询 | 是否为 `/skes/event`；事件 `source` 是否为 `aeb`；内部是否含小写 `rear` 相机；是否沿用了失败后残留的输入。 |
| 有查询、响应后无结果 | 响应是否保留当前请求 ID；外层是否为 `response/properties`、内层为 `query`；属性名大小写与 `result` 是否正确。 |
| 有变化上报仍无结果 | 本轮是否已有待处理事件；内层是否为 `filter_table`；等待标志是否已因上次失败清除。 |
| triggered 但输出未激活 | 后方距离角度是否存在；档位是否为 0；横向/纵向条件是否满足；司机踏板是否接管；是否仅完成首次 `Start` 调用。 |
| normal/disabled 后仍有制动 | 看内部是否已处于 Activate/NormalExit、档位是否仍倒挡；核对连续输入和退出计数，而不只看事件状态文字。 |
| 司机轻踩后 AEB 退出 | 重点核对 `HCT1_Drv_BRK_Ped`、实际门槛、0 门槛语义，以及 `AEB yield to driver` 日志。 |
| 有决策日志、车辆不动作 | 抓取下游实际收到的 `properties/AEB`；核对 `skes-aeb2vcu` 的设备类型、使能开关、CAN 发送及车辆侧接收证据。 |
| 日志比旧版少 | event/filter 原始消息已改为 INFO，查询等为 DEBUG；核对当前等级，避免把日志过滤判断成消息未到。 |

### 8.3 本次核验范围

| 核验项 | 本次覆盖内容 | 证据方式 |
| --- | --- | --- |
| 主入口及生命周期 | 配置加载、日志、线程、停止和释放。 | 对照 `main.c`、`sep-aeb.c` 调用顺序。 |
| 两类输入及输出 | 事件筛选、查询 ID、属性匹配、结果封装。 | 对照回调、查询构造器和消息库；检查 JSON 样例。 |
| 两个插件 | 动态加载、启用条件、查询清单、计算与释放。 | 对照适配器 ABI、加载器、两个插件源码和 JSON。 |
| 算法主路径 | 司机接管、几何关系、距离阈值、状态转移、电流。 | 静态逐分支追踪，并用原算法库运行 §8.4 的主机断言；消息时序仍为静态分析。 |
| 配置和构建 | 模板/回退值、路径、符号导出、安装布局。 | 对照配置、CMake 和 SEP 启动脚本。 |
| 相邻模块 | 工况查询生产端和 AEB 属性消费端。 | 仅核对相关消息契约，完整行为见相邻报告。 |
| 近期变化 | 10 月 19～23 日相关提交。 | 对照当前分支历史与最终源码。 |
| 文档结构 | 目录链接、章节锚点、代码块和 JSON。 | 本地静态内容检查。 |

本次未进行完整应用构建、目标 ABI 验证或设备联调。文中的 JSON 为结构示例，流程图为代码路径说明；真实消息时序、输入物理量、动态库加载结果及车辆执行效果仍需对应运行证据。

### 8.4 再次复核的主机运行记录

2026-10-26 再次逐行对照后，使用 GCC 将仓库原始 `aeb_strategy.c`、`skes-log.c`、`cJSON.c` 与临时核验入口一起编译。入口读取当前 RTW `plugin.json`，按其中有效模板参数调用算法设置接口；日志设为 SILENT。算法与依赖源码未修改，也没有用重写的算法代替原实现。

| 核验场景 | 实际结果 |
| --- | --- |
| §4.5.5 的距离条件 | 2 m/s 时触发距离为 `4.833333` m，与推演一致。 |
| 第一次 / 第二次调用 | 第一次激活及电流为 0、后方提示为 1；第二次激活为 1、前后桥电流各 150、后方提示为 1。 |
| 司机踏板达到模板门槛 5 | 六项发布字段所对应的算法输出全部清零，内部不再处于制动状态。 |
| 门槛为 0 | 踏板 0 在第二次调用可激活；踏板 0.1 触发接管并保持零激活。 |
| 门槛为 5 | 踏板 4.999 可激活；踏板 5 和 6 均触发接管。 |
| 退出保持 | 已激活后将目标移至 100 m，进入退出保持；再持续调用五次且没有请求，激活值从 2 变为 0。 |
| 液压延迟与车速参数 | 2 m/s、300 ms 对应增加 0.6 m；将最大倒车速度参数设为 1 km/h，不会使该公式结果被限幅。 |
| 日志等级 | 实际库接受 0～7；DEBUG、INFO、ALL 宏条件与 §5.4 的映射一致。 |

编译成功，全部断言通过。临时入口、编译参数和输出保存在 `/tmp/sep_aeb_doc_verify_knpu_af4/`，文件分别为 `verify.c`、`build-command.json`、`result.txt`；这些是临时复核材料，可能随 `/tmp` 清理而消失。

上述运行直接调用算法 API，并读取真实模板参数；没有运行 RTW 插件初始化函数、动态加载器、主应用回调或真实消息交互。因此它验证的是算法数值、调用次序和局部边界，不能作为消息闭环或车辆动作的运行证明。
