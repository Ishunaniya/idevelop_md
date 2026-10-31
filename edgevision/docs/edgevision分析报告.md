# EdgeVision 仓库深度分析报告

> **固定源码基线**：`807fd77b53bfacfa814beb24969ffda67b48dda8`，核验日期：2026-10-31。
> 源码仓库：`/home/tronlong/lyp/code/edgevision`；核验分支：`refactor`，开始检查时 HEAD 等于目标提交，源码工作区干净。
> 核验方式：`e60d3be` 全文复核＋到 `807fd77` 的全部增量核对；本轮检查README与CI，原实现和主机测试记录保留原提交。

**项目定位**：EdgeVision接收图像和起重机工况，返回人员、限位开关或卷扬冰雪的检测结果。相机采集、界面显示和实际执行报警由主控程序负责。

**当前三个业务功能的状态：**

| 功能 | 代码现在做了什么 | 还缺什么／有什么限制 |
| --- | --- | --- |
| 人员检测 | 有人员框识别和区域规则代码 | 没有把图像位置换成地面距离，因此当前无法触发区域告警 |
| 高度限位 | 有重锤检测、穿孔判断和检测窗口 | 窗口最后一帧决定结论，之前各帧没有参与投票；基本臂条件也未落实 |
| 卷扬冰雪 | 先找卷扬框，再按颜色粗估框内冰雪面积 | 启用所需的OpenCV后，当前源码编译失败；现场计量效果未验证 |

**覆盖范围**：公共接口、预处理、RKNN推理与解码、三组业务、日志、构建、测试和示例。本轮新增3个提交、只改README和CI；核心源码、接口、模型、构建入口及测试均未变。算法分析沿用 `e60d3be` 全文核验，CI变化见8.6。验证结果见[第八章](#八编译构建体系)，更新内容见[12.8](#128-本轮增量核验)；真实NPU、模型推理和相机未验证。

| 你想了解什么 | 建议阅读顺序 |
| --- | --- |
| 先把项目看懂 | [第一章：项目与术语](#一仓库概述) → [4.1：库之间的分工](#41-整体分层) → [7.2：一帧处理过程](#72-cpu-单帧检测主链) |
| 看三个功能的实现与缺口 | [5.5：人员](#55-人员检测库)、[5.6：限位](#56-高度限位库)、[5.7：冰雪](#57-卷扬冰雪库) |
| 编写主控接入代码 | [11.7：业务库链接与部署](#117-业务共享库的链接与部署) → [11.1：最小调用](#111-场景一主机stub最小人员调用) → [第九章：输入输出约定](#九接口设计与数据契约) |
| 自己重跑验证 | [8.3：C++构建与测试](#83-固定提交的本次构建验证)、[8.4：Python工具测试](#84-python工具测试与可复现环境) |
| 判断目前能否交付、优先修哪里 | [12.1：问题及影响](#121-已确认问题与影响)、[12.3：建议顺序](#123-建议实施顺序) |
| 查代码证据、旧版变化 | 对应段落的源码链接；[12.6：核查覆盖](#126-源码规模与核查覆盖)、[12.7：架构迁移](#127-相对旧基线的变化)、[12.8：本轮更新](#128-本轮增量核验) |

阅读时区分五种结论：**本次实测**是实际执行所得；**源码确认**是读到实现；**推导风险**是从调用条件推出的影响；**历史记录**属于其它提交；**未验证**表示本次没有执行对应链路。源码相对路径均以仓库根为准，链接行号对应本报告固定提交，后续可用 `git show 807fd77:<路径>` 复核。

## 一、仓库概述

### 1.1 产品定位与现行交付

EdgeVision 是面向起重机安全检测的 C++17 同步算法库。宿主负责采集图像、装配工况、读取 YAML、调度实例和执行报警联锁；业务库把输入图像变成客户结构中的检测结果。当前正式推理实现只有 RKNN，主机调试用同一后端链接桩运行时。[构建入口](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:23)

| 交付库／目标 | 功能号 | 公共入口 | 当前能力 |
| --- | --- | --- | --- |
| `person_detection` / `libperson_detection.so.1` | `0x0004/0x0005/0x0006` | `evs::person::{NearLoadDetector,UnderLoadDetector,UnderBoomDetector}` | 多路人员框、展示／影子列表；地面定位未接入，区域告警无法触发 |
| `height_limit` / `libheight_limit.so.1` | `0x0007` | `evs::height_limit::Detector` | 单类 YOLOX、窗口状态机、可选 OpenCV 穿孔判定 |
| `winch_snow` / `libwinch_snow.so.1` | `0x0008` | `evs::winch_snow::Detector` | 单类卷扬定位＋HSV 面积粗估；当前 OpenCV 编译阻断 |
| `evs_core` / `libevs_core.so.1` | 底层无固定业务号 | `RknnBackend`、`Preprocessor`、`create_decoder()` | 模型加载、预处理、推理、检测头解析、坐标逆映射 |
| `alog` / `libalog.so.1` 或 `libalog.a` | 无 | `alg_log_set_cb()` | 转发日志到宿主回调 |

三个业务库均为独立共享库，通过普通 C++ 符号直接调用，不再是旧登记插件。预处理和解码已合入core；core内部包含 `detection_rows.h` 与 `yolo_decode.h`，会做网格、DFL、筛选和 NMS，不能理解为只返回原始 SDK 张量。[核心实际编译单元](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:30)、[后端输出分流](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:431)

### 1.2 先理解这些术语

| 报告中的名称 | 含义 |
| --- | --- |
| 宿主／主控 | 调用算法库的程序，提供图像与工况，读取结果并执行报警 |
| Detector | 一个功能的检测器对象，保存模型、配置和必要的跨帧状态 |
| 预处理／letterbox | 将原图调整为模型需要的颜色和尺寸；letterbox保持比例、空余处填灰 |
| 推理／RKNN／NPU | 用模型计算检测结果；RKNN是这里使用的运行接口，NPU是板端的计算硬件 |
| 解码／后处理 | 把模型输出的数字还原为目标类别、分数和检测框 |
| NMS | 去掉高度重叠的重复框，通常优先保留分数较高的框 |
| HSV计量 | 用颜色的饱和度、亮度等特征挑选疑似冰雪像素，再计算面积比例 |
| stub／桩运行时 | 主机测试用的替代运行库，不执行真实模型，固定输出零分数据 |
| 影子输入 | 给外部并行分析系统使用的目标列表；本项目各列表实际过滤程度不同，见第五章 |
| 地面映射 | 将图像中的目标位置换成真实地面上的米制位置，人员区域告警依赖它 |

### 1.3 主控怎样调用它

一次完整接入按以下顺序进行：

1. **创建检测器**：选择人员、限位或冰雪功能，创建相应Detector对象。
2. **初始化一次**：填入模型与阈值配置，调用 `initialize()`；返回0后继续。
3. **逐帧检测**：提供有效图像；人员和限位还要提供工况，调用 `detect()`。
4. **先判断调用是否成功，再读业务结果**：返回0后，分别看目标、测量值、最终判定和告警。调用成功并不等于识别到了目标，也不等于确认安全。
5. **结束时释放**：调用 `release()`。更换模型也先释放，再重新初始化。

同一检测器要持续复用并串行调用，限位窗口等状态才能跨帧保留。最小调用见[11.1](#111-场景一主机stub最小人员调用)。

## 二、支持平台

### 2.1 平台与运行时矩阵

| 环境 | 源码／构建现状 | 本次验证 |
| --- | --- | --- |
| Linux x86_64＋vendored stub | 默认配置可构建 C++ 业务库与测试，不执行模型计算 | 默认与静态日志构建、CTest 已运行 |
| Linux aarch64＋真实 RKNN | 工具链、环境变量与 runtime 选择存在；目标 RK3576/RK3588 | 未交叉编译、未上板 |
| Windows C++ | 有 MSVC UTF-8 配置，仍围绕共享库和 RKNN | 未构建；新增自动导出配置但作用域存在问题，未确认可交付 |
| Python Windows 桌面工具 | Tk/OpenCV 标定、相机、地面测量及 PyInstaller 脚本 | 原提交Linux虚拟显示74项记录；本轮缺Tk未完成复验，未打Windows包 |
| Python RKNN 探针 | 动态加载 `librknnrt`，直接执行单类 YOLOX | 未运行 NPU／相机 |
| ONNX、QNN、旧 mock | 当前无相应 C++ 产品实现 | 不适用；入库 ONNX 不等于有执行入口 |

顶层 core 和业务库均显式 `SHARED`；`EVS_ALOG_STATIC` 只改变日志库，不恢复全静态产品。旧 `EVS_BACKEND`、`EVS_BUILD_SHARED`、`EVS_BUILD_TOOLS`、`EVS_WITH_GSTREAMER` 等开关不再控制现行构建。[顶层目标](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:36)、[业务目标](/home/tronlong/lyp/code/edgevision/modules/person_detection/CMakeLists.txt:16)

### 2.2 库与宿主的边界

客户入口仅接受紧凑 RGB24／灰度，不直接采集 `/dev/video*`，不接收相机流地址，也不执行主控报文解析。NV12/BGR、stride、DMA 等只在底层 `Frame/Preprocessor` 中可见，不能原样传给 `ImageData`。宿主需要做格式整备、图像时间戳管理、相机身份关联以及工况与图像的同步。

当前库无独立工作线程、队列、异步回调结果、动态插件管理或网络服务。`height_limit_threading` 中的 threading 指穿绳／穿孔判定，不是多线程执行框架。[客户图像结构](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:49)、[穿孔类型](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.h:12)

## 三、目录结构总览

```text
edgevision/
├── CMakeLists.txt                  core、SDK选择、安装、CTest、格式检查
├── include/evs/
│   ├── types.h                     错误、结果枚举、相机打包、内部Target
│   ├── infer_prepost.h             Frame、Preprocessor、Map、行decoder
│   ├── rknn_backend.h              公开RKNN后端
│   └── export.h                    公共符号导出宏；版本头在build中生成
├── src/
│   ├── preprocess.cpp、detection_decoder.cpp
│   └── backend/rknn/
│       ├── rknn_backend.cpp
│       ├── detection_rows.h        显式单张量解析
│       └── yolo_decode.h           通用80类兼容解码
├── modules/
│   ├── include/alg/alg_common.h    ImageData、工况、业务框与模块号
│   ├── person_detection/          include/alg、src、config
│   ├── height_limit/              Detector＋安装姿态／穿孔
│   └── winch_snow/                Detector＋HSV计量
├── third_party/
│   ├── alog/                      共享／PIC静态日志回调
│   └── rknn_stub/                 主机桩runtime与最小SDK头
├── tests/                         types、person、height、snow四个冒烟程序
├── examples/
│   ├── height_limit/              独立C++图片示例、配置、模型、构建脚本
│   └── person_detection_py/       RKNN探针、标定／地面GUI、模型与样例图
├── models/                        winch_model.rknn、yolov5s.onnx
├── docs/                          三组业务API说明
├── cmake/                         包导出、版本模板、工具链、警告与平台配置
├── CHANGELOG.md                   变更记录
├── .gitlab-ci.yml
└── Doxyfile
```

阅读次序建议：先看对应 `modules/*/include/alg/*.h` 与 `alg_common.h`，沿同名 `.cpp` 进入模型调用，再按需要读 `rknn_backend.cpp` 的两条分流。只读 README 容易遗漏 core 内部后处理、客户相机字段和阈值校验的实际差异。

版本头由 `cmake/version.h.in` 生成到构建目录并安装；源码目录不再保存四份版本头。`src/` 下预处理与decoder已拍平，`modules/` 保存三组功能及共享客户结构。

## 四、核心架构设计

### 4.1 整体分层

```mermaid
flowchart TD
    HOST["主控：采集图像、同步工况、执行报警"]
    subgraph BUSINESS["业务共享库：按功能选择"]
        PERSON["person_detection<br/>三个人员Detector、区域策略"]
        HEIGHT["height_limit<br/>重锤安装判断、检测窗口"]
        SNOW["winch_snow<br/>卷扬候选、HSV面积判断"]
    end
    subgraph COMMON["公共处理库"]
        CORE["evs_core<br/>预处理、推理、行解码、坐标逆映射"]
    end
    HOST --> PERSON
    HOST --> HEIGHT
    HOST --> SNOW
    PERSON --> CORE
    HEIGHT --> CORE
    SNOW --> CORE
    CORE --> RT["librknnrt：板端真实运行库／主机stub"]
    HEIGHT -. "启用穿孔判断" .-> CV["OpenCV：core、imgproc"]
    SNOW -. "像素计量必需" .-> CV
    BUSINESS -. "日志" .-> LOG["ALOG → 主控日志回调"]
    CORE -. "日志" .-> LOG
```

图中实线为处理调用，虚线为辅助能力。三个业务库直接导出C++类，没有旧插件注册、自动发现或 `dlopen` 管理器；宿主按[11.7](#117-业务共享库的链接与部署)链接所需业务库。ELF依赖与日志两种链接方式见[8.1](#81-目标版本与链接)。

业务对象自行持有 backend、预处理器、配置和跨帧状态。人员三个类共用 `PersonEngine`，但每个实例的模型和计数各自独立；限位、冰雪各自持有 decoder。`shared_ptr<RknnBackend>` 是持有方式，不再对应进程级模型缓存。[人员引擎](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:313)

### 4.2 可替换点与实际耦合

模型路径和输入尺寸可由客户结构设置；core 提供显式格式 API及 `IDetectionDecoder`。但是产品 Detector 的格式选择固定在实现中：人员走通用 80 类，限位与冰雪固定单类 YOLOX。配置中没有 backend、decoder 或 mapper 名称，不能靠 YAML 换成其它解码器。

`create_decoder()` 已是闭集分支，不使用注册表。新增功能可建立新的业务库复用 core；新增模型输出通常要同时检查 SDK 形状、收行逻辑、业务类别数与预处理锚点。[工厂闭集](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:258)

### 4.3 生命周期、所有权与并发

所有客户 Detector 使用 PIMPL、禁用拷贝与移动。成功初始化后再次 `initialize()` 返回 0 并忽略新配置；替换模型须 `release()` 后重新初始化。初始化局部 backend 与回滚对象避免普通失败留下已提交的半成品；成功 warmup 要求实际推理返回成功。

`detect()` 同步执行。RGB 借用原图，灰度在每次调用的局部 vector 中扩展为 RGB；预处理和后处理还会分配局部缓冲，旧版跨帧复用灰度缓冲的描述不再适用。输入有效期覆盖整个调用，结果 vector 由调用者持有。

同一实例的初始化、检测、热更新和释放必须串行。实现没有互斥锁；`loaded_` 的 atomic 只保护一个状态位，不保护 SDK 上下文与容器。不同实例各有上下文，真实 SDK 多上下文并发吞吐与驱动约束仍需板测。[后端并发契约](/home/tronlong/lyp/code/edgevision/include/evs/rknn_backend.h:23)、[客户灰度转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:239)

### 4.4 调用失败时怎样处理

客户 `detect()` 将 `bad_alloc` 转成模块 `MemoryAllocation`，其它 `std::exception` 转成 `PostprocessFailed`，并重置结果；`initialize()` 仅显式捕获 `bad_alloc`。限位安装适配的内部try段先捕获 `std::exception` 并降为Unknown，其中的分配异常不会再到达外层错误码转换；该try段外的转色等异常仍向外传播。构造对象本身仍可抛分配异常，入口未声明 `noexcept`，宿主日志回调也不应抛异常。

限位拒帧只清公开结果，不清累计窗口；后续有效帧继续原窗口。冰雪就绪拒帧保留配置相机号，未初始化／释放后返回未知相机。`release()` 可重复调用；底层 `RknnBackend` 的直接使用还有重复 load、旧尺寸与耗时残留问题，见5.2与12.1。

## 五、核心模块深度解析

### 5.1 Preprocessor：把原图变成模型输入

公共配置包含输入宽高、目标 RGB/BGR、letterbox 和 `letterbox_top_left`。`configure()` 仅检查输入宽高为正；CPU 输出紧密 uint8 NHWC，字节数为模型宽×高×3，灰边 114，不依赖 OpenCV/RGA。

处理先将原图转紧密三通道缓冲，再做 6 位定点双线性缩放。letterbox 采用最小缩放比，缩放尺寸四舍五入，默认居中；左上锚点将 pad 置 0。三类业务中，人员和冰雪居中，限位左上锚定，不能用同一组 pad 假设替代。[缩放与填充](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:177)、[限位锚点](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:336)

`map_target_to_original()` 对中心减 pad、除 scale，并对宽高作相应缩放，最终除以原图尺寸。它不裁框、不检查 scale 是否为零／有限；调用者应保证 map 与实际输入一致，业务再将框转成可用像素坐标。[逆映射](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:298)

**本次确认的预处理问题：**

- NV12 查表把 U、V 的贡献各完整算了一遍，再叠加两表，R 多了 U 项、B 多了 V 项，G 的权重也错误。2×2、所有 Y=100、U=255、V=128 的实际输出为 `(255,0,255)`；OpenCV 4.6 `COLOR_YUV2RGB_NV12` 为 `(98,48,255)`。中性 U/V 不容易暴露问题；RGB/灰度客户入口不经过此转色函数。[建表](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:30)、[叠加](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:83)
- 采样要求第二邻点也落在原图内。1:1 输入最后一行／列因邻点越界被填 114；宽或高为 1 可能整图变灰。这是源码边界行为，不能把相同尺寸理解为字节恒等变换。[邻点判断](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:206)
- 底层 `run()` 未充分校验 stride、NV12 奇数尺寸、枚举或缓冲长度。`Frame` 无长度字段，宿主须保证真实布局；客户 `ImageData` 自有更严格的尺寸／通道检查，但仍无法验证指针后可读字节数。[输入检查](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:143)

### 5.2 RknnBackend：加载模型并执行推理

`load()` 读取整个非空模型文件后调用 `rknn_init`，查询输入 0 和输出信息。输入要求 4 维、batch=1、NHWC/NCHW；I/O 数量只要求至少一个输入，没有严格拒绝多输入模型，后续只设置输入 0。专用验证才要求三通道与单输出。[模型加载](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:156)

| 环节 | 实际行为 |
| --- | --- |
| 空模型路径 | `InvalidParameter (0x1001)` |
| 文件不可读／空文件 | `StorageRead (0x6001)`，不是统一 `ModelLoadFailed` |
| `rknn_init`／I/O 查询失败 | `ModelLoadFailed (0x2002)` |
| 输入形状／专用输出不符 | `ModelInvalidFormat (0x2003)` |
| 输入为空／短于模型元素数 | `NullPointer`／`InvalidImageSize` |
| SDK 设置输入、运行、取输出失败 | `InferFailed (0x3001)` |

`init_timeout_s` 仍被忽略；客户头现明确“初始化超时控制预留，当前实现未启用”，没有实际deadline。`EVS_NPU_CORE_MASK` 可设置核亲和，但返回值未处理；这不是自动负载均衡或重试机制。

FLOAT32 输入将 uint8 乘 `EVS_RKNN_INPUT_SCALE`（默认 1.0）转为 float；其它输入统一按 UINT8 提交给 SDK，`pass_through=0`，由 runtime 处理转换。输出 `want_float=1`，量化反量化由 SDK 完成；当前代码没有显式审核输出类型／zero-point／scale，因此不能宣称做过完整量化契约校验。[输入设置](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:376)

输入实现只拒绝 `input.size()<need`，允许额外尾字节；UINT8 提交整个向量长度，FLOAT32 只转换前 need 个字节。通用 `infer()` 将 `ri.fmt` 设为模型格式，却未把公开约定的 NHWC 数据重排；NCHW 模型存在被错误解释的风险。专用 `inferDetectionRows()` 固定提交 NHWC，避免这一处标记冲突。[布局分支](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:369)

成功取得 SDK 输出后，`OutputGuard` 保证异常／失败也归还输出，公开 vector 保存解码后数据。`last_run_us` 从 `rknn_run` 前计到取输出、查询和解码结束，**不是纯 NPU run 时间**，也不包含业务外部的预处理／HSV／穿孔。失败可能保留旧耗时。[计时与归还](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:404)

直接使用底层 API 时还须注意：`load()` 没有先释放既有上下文；重复 load 可能覆盖旧 ctx。`release()` 销毁 ctx 并清模型，但没有清输入宽高和耗时，`input_shape()` 只看旧宽度，释放后仍可能返回旧尺寸；业务封装通过销毁整个 backend 规避部分残留。[释放／形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:499)

### 5.3 模型输出怎样变成检测框

后端提供两种解析方式，三个业务库的选择已经写在实现里。更换模型时，应先确认它属于哪一种，再核对输出形状。

| 使用者 | 调用 | 模型输出的处理方式 |
| --- | --- | --- |
| 限位、冰雪 | `inferDetectionRows()` | 按指定格式严格检查单个输出，形状不符会报错 |
| 人员 | `infer()` | 尝试兼容多种检测头，整理成固定80类行数据；未识别的头可能只返回空结果 |

#### 5.3.1 限位和冰雪使用的单输出解析

这是限位和冰雪使用的通路。它先验证实际输入尺寸、三通道、一个输出、类别数 1～4096，再按固定格式收行。头注释称“不含 80 类”，实现并未排除 80；模型能力应按代码条件判断。[验证入口](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:290)

| 格式 | 原始矩阵形状 | 解析结果／限制 |
| --- | --- | --- |
| `flat6` | `[R,6]` 或 `[1,R,6]` | `[class,conf,cx,cy,w,h]`；类别整数且合法、分数0～1、全部有限 |
| `yolov8` | `[R,4+C]`／`[1,R,4+C]`，也支持通道前置转置 | 像素中心与宽高除输入尺寸，概率要求0～1 |
| `yolox` | `[R,5+C]` 或 `[1,R,5+C]` | 输入边长可被32整除，R精确匹配stride8/16/32网格总数 |

R 范围 1～100000，元素数与矩阵严格相符。YOLOX 采用 `(raw+grid)*stride` 与 `exp(raw)*stride`，分数为 objectness×class，假设概率已 sigmoid；该通路不读取 `EVS_YOLOX_SIGMOID`。零分仍保留合法几何；零分且几何无法表达时保留空行，正分几何异常则整帧失败。[形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:39)、[数值解析](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:107)

此通路不做 NMS、Top-K 或业务阈值过滤，不接受任意 YOLOX 网格、v8 split 多输出或 v11 多头。限位和冰雪并不会自动获得通用 helper 中所有输出格式的兼容能力。

#### 5.3.2 人员使用的通用兼容解析

人员 Detector 调用 `infer()`，交给 `yolo::decode_heads()` 尝试识别 YOLOv11 DFL 分离头、YOLOv8 split/fused、YOLOX packed／多尺度、YOLOv5 三锚头。最终统一输出每行 84 个 float：`cx,cy,w,h,s0...s79`，只有胜出类别得分非零。[分派](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:999)

融合v8会尝试通道主序和锚主序，按通道内的概率命中选分数通道，保留解出框更多的布局；它不是仅按维度读取固定的前4列。负分值经sigmoid，>1不作概率；多块融合输出循环解码会覆盖前块候选，最终只保留最后一块匹配张量的结果。[融合v8实现](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:729)

内部包含固定候选阈值 0.05、NMS 前 Top3000、通常 IoU0.45／YOLOX0.5 等处理；很多几何依赖 640 输入常量。v8 部分布局可识别较少类数并扩成84列，但这不是客户人员接口对任意模型／尺寸的承诺。**人员影子列表已经经过这里的筛选和 NMS，不能称为原始全候选。**[常量与NMS](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:36)

未知头可能没有任何分支匹配，`decode_heads()` 仍输出空行，`infer()` 返回 0；成功空结果无法区分“无目标”与“模型没解开”。开启 `EVS_RKNN_DEBUG` 时直接读前六个 float，未检查输出是否足够短，异常输出存在额外调试越界风险。[通用返回](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:471)

| 环境变量 | 实际作用与时机 |
| --- | --- |
| `EVS_RKNN_HEAD_MODE`／`EVS_YOLO_HEAD_MODE` | load时前者优先，默认3(Auto)；0原始logits、1目标／类别已激活、2完整Detect已融合 |
| `EVS_YOLO11_SIGMOID` | 通用v11默认已激活；值为1时再做sigmoid，首次调用静态缓存 |
| `EVS_YOLOX_SIGMOID` | 通用YOLOX在Auto时读取；Raw强制激活，ClsAct／AllAct不再激活 |
| `EVS_RKNN_DEBUG`／`EVS_YOLO_DUMP` | 环境中存在即输出张量／候选诊断，不按字符串0自动关闭 |

v5在Auto模式还会读取并缓存 `EVS_YOLO_HEAD_MODE`，不能仅由load时的头模式值推断最终激活方式。这些通用兼容选项不能改变专用Rows通路要求概率在0～1的校验。环境变量是进程级设置，部分首次读取后缓存，不是客户Detector的逐帧热更新配置。[头模式读取](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:221)、[v11激活](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:372)

### 5.4 检测框转换器：把行数据变成目标

`create_decoder()` 接受空串／flat6、yolov8、yolo11、yolo11_raw、yolo11_decoup、yolox；未知返回空。`yolo11/yolox` 进入行decoder时已是行矩阵，不能直接将 SDK 原始 DFL 或 YOLOX raw 当作这种行输入。

flat6 仅做长度与阈值判断，不按 person 类过滤；原 `decode_person()` 已更名为 `decode_flat6()`，不保留旧符号别名。v8/v11/x 按 `4+num_classes` 分行、argmax、类别与阈值过滤，阈值相等保留，不做 NMS。直接调用decoder 的数值校验弱于专用 RKNN 收行通路。[flat6](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:31)、[行 decoder](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:83)

### 5.5 人员检测库

**作用**：识别人员，判断人员是否进入吊钩或大臂附近的危险区域。**当前关键缺口**：框识别与区域规则之间缺少地面距离计算，公开入口暂时不能完成区域告警。以下先说明输入和处理，再解释这一缺口的原因。

#### 5.5.1 多路输入与模型约定

`NearLoadDetector` 一次接收臂头、左长焦、右长焦三张图；`UnderLoadDetector`／`UnderBoomDetector` 接收左右长焦两张。空 data 跳过该路，全部为空返回模块 `InvalidImageData`；任何非空路非法或推理失败，整次调用清空结果，不提供部分成功。[多路执行](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:383)

各路按顺序串行预处理与推理，按固定 80 类 84列解析，argmax 必须是类0且正分。`shadow_input` 不受客户 confidence 阈值影响，`display_objects` 再按阈值筛选；它们都来自后端已筛选的输出。目标只拼接，没有跨相机去重、关联、跟踪，也没有每目标相机号。`inference_time_ms` 将各路 backend 计时求和后整数除1000，`result_code` 只表示展示列表非空。[人员行筛选](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:261)

客户 `nms_threshold` 在人员业务中未使用；底层仍有固定 NMS。输入尺寸任一非正时两维都取模型值，正值未事先验证与模型一致；阈值初始化／热更新没有有限性与范围校验。

#### 5.5.2 已保留的区域策略

| 模块 | 区域源码 | 无效工况策略 |
| --- | --- | --- |
| 0x0004 | 吊钩参考10m圆，连续3帧 | 仅已定位区内人员可立即报警 |
| 0x0005 | 10m圆减去轴90°±25°遮挡扇区 | 仅记录 |
| 0x0006 | 半径`max(50,hoist_radius)`、轴0°±40°扇区 | 仅记录 |

工况会检查臂长／幅度0～200、臂角0～90、`is_working` 为0或1，且浮点有限；作业为 `context_valid && (is_working!=0 || hoist_moving || telescope_moving)`。静止清计数；作业中的未知距离帧既不推进也不清零；明确无区内且无未知目标才清零。计数属于一次多路合并调用，不属于单人／单相机。[区域及状态](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:81)、[策略常量](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:163)

#### 5.5.3 当前不能完成区域告警

实际链路没有 mapper，`Target.distance_m` 从创建到策略始终为 -1，`to_object()` 也明确写出距离／角度 -1。策略先把所有未知距离目标移出可报警区，没有公开接口注入映射距离。因此三个 Detector 即使连续检出人员，当前也只能返回框并保持 `ALERT_NONE`。无效工况下的 near-load 同样不能直接因“有人”报警。[拒绝未知距离](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:83)、[未知距离分流](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:109)、[输出未知位置](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:303)

这是源码确定的功能缺口；当前人员冒烟全部为空目标，无法揭示该问题。旧版 homography、crane_pose、参考点变换和标定文件自动加载的说明均不再适用；Python 标定工具也没有自动补回这条 C++ 链路。

### 5.6 高度限位库

**作用**：先找限位开关重锤，再看钢丝绳是否穿过中心孔；在一轮检测结束时返回安装状态。理解本功能要分清“这一帧看到了什么”和“这一轮最终决定了什么”。

#### 5.6.1 模型、观察结果与状态枚举

固定单类 YOLOX＋RGB 左上 letterbox。解码时直接使用配置置信度阈值，最高分框进入安装判定；公开 `detections` 是已经过阈值的框，与头文件“未过滤影子输入”注释不符。`nms_threshold` 未用于业务 NMS，不能靠更新此参数改变重框抑制。[解码与选框](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:195)

**零阈值边界**：行decoder按“分数≥阈值”保留框，限位没有额外的正分检查。将置信度设为合法值0，会把stub的8400个零分框全部当作检出；无OpenCV时第10帧从默认阈值下的Missing＋WARN变为Unknown＋NONE。零阈值并非仅用于显示低分候选，它会改变对象存在性与最终报警。[阈值与选框](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:203)

新版 `LimitSwitchState` 为 **Correct=0、Wrong=1、Missing=2、Unknown=3**，与旧 `Result.limit_state` 语义不同。`result_code` 也不恒等于有框：窗口结束无框会返回 `MATCH+decided+Missing+WARN`；无法判断姿态可返回 `MATCH+decided+Unknown+NONE`。[新版枚举](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:38)、[结束裁决](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:140)

#### 5.6.2 检测窗口

每次先完成推理，再处理工况与窗口；窗口外仍会消耗推理资源。

| 条件 | 状态变化／输出 |
| --- | --- |
| 工况无效或角度<5° | 清窗口、帧数与静止标志，Unknown、不报警 |
| 角度在[5°,75°] | 每次有效 detect 累计一次 |
| 累计达到10次 | 用本次观测结束一轮 |
| 相邻角差<0.05°且图像时间累积≥15000ms | 用本次观测结束一轮 |
| 角度>75° | 提前结束；当前无活动窗口、计数为0且本帧无框时给Unknown |

实现只校验 `boom_length` 范围，没有“基本臂长”的基准或比较；任何合法臂长都可启动窗口。没有累计框存在性、安装状态投票或最佳历史帧，**最终结论只取结束帧**：前9帧正确而第10帧漏检仍报 Missing。结束后立即复位，下帧若还在角度区间内又开始新一轮，无结果锁存与离窗重置门。[窗口实现](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:221)

静止超时用 `ImageData.timestamp_ms`，默认0不会推进时长；倒退会按无符号回绕理解，可能提前裁决，真实回绕计算还少计1ms。库没有15秒墙钟 deadline。检测错误只清输出，不清轮次，宿主需明确失败帧应怎样影响业务连续性。

#### 5.6.3 OpenCV 穿孔启发式

`judge_switch_mount()` 从原图转 BGR，四舍五入并裁取重锤 ROI，调用 `ThreadingDetector`。Threaded→内部3、NotThreaded→2、Uncertain或内部try捕获的异常→0，再映射到客户枚举；不能直接把内部整数当公开枚举。[安装适配](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_mount.cpp:22)

启发式采用固定中心孔先验 `Rect(0.37,0.45,0.34,0.40)`，输入短边至少48、最大边归一化256。通过5%～95%灰度分位对比度≥20、Laplacian方差≥12的质量门后，执行灰度拉伸、去噪、LSD线段检测，在方向和宽长比限制下扫描穿过孔区的带状结构。最多80条候选，方向与水平夹角限制60°。[参数](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.h:23)

分数由双侧边缘、成对支持与带内均匀度加权，主要权重0.35／0.25／0.40；≥0.65判穿过、≤0.60判未穿、中间不确定。质量门通过却找不到候选时可能以0分判未穿。这是依赖 ROI、方向与纹理的图像启发式，分数不是经标定的概率，未做现场精度评测。[扫描及分类](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.cpp:270)

未启用 OpenCV 时库仍可初始化，安装入口恒返回未知；有框无法确认正确／错误安装，无框结束仍可 Missing+WARN。源码要求 OpenCV≥4.5.4，配置回退找到更老版本并不保证编译成功。

### 5.7 卷扬冰雪库

**作用**：先找卷扬，再估计卷扬框内疑似冰雪的面积。这里的面积来自颜色规则，实际还会计入框内背景。**当前状态**：所需OpenCV分支编译失败，下面的算法步骤来自源码核查。

#### 5.7.1 新接口与编译状态

新入口为 `evs::winch_snow::Detector`，未知比例常量为 `kSnowRatioUnknown=-1`。公开 `WinchSnowResult` 只有 `snow_detections`、单个 `snow_ratio`、结果与告警、耗时及相机号，没有旧 `objects[]/valid/ratio` 或掩码。[客户结果](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:63)

初始化校验相机0～254、非空路径、尺寸0～8192、三个阈值有限且0～1；任一维0则两维取模型自报值。合法配置在无 OpenCV 时返回 `0x00081009`，没有公开可用的纯框降级模式。热更新整组校验，非法返回 OutOfRange 并保留原配置。[初始化的能力检查](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:362)

**本次 OpenCV 全量构建失败**：`snow_measurement.h` 在 `namespace evs` 中为 `SnowMeasurement::ratio` 使用未限定 `kSnowRatioUnknown`，该常量只在 `evs::winch_snow` 内定义。无 OpenCV 时该结构未编译，所以默认4/4不能发现这一阻断。以下算法描述是源码分析，未通过当前提交的完整 HSV 编译运行。[错误位置](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.h:50)

#### 5.7.2 候选、业务对象与像素裁剪

固定单类 YOLOX、RGB 居中 letterbox，后端保留候选后，core内decoder用零阈值解码。映回原图后检查几何／分数有限性，裁四边至[0,1]并四舍五入像素端点；零面积或零像素框先被剔除。[候选分流](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:155)

| 集合 | 筛选与含义 |
| --- | --- |
| `snow_detections` | 保留合法非零像素框的模型顺序、零／低分、重复；成功帧内不受三个业务阈值筛减 |
| 内部 selected | 类0、正分、达到 confidence，再按 IoU>nms_threshold 做 NMS |
| 内部计量对象 | NMS后最多2个，按x/y排序；过小或交叠可无效 |

候选实为**卷扬定位框**，不是独立检测出的冰雪附着物。NMS 后超过两个对象整帧 OutOfRange 并清结果，不能当成截断到两个。当前先丢零像素框再选业务对象，旧版“零像素业务对象可能没有对应候选”的边界不再成立。[NMS限制](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:197)

#### 5.7.3 HSV 面积与有效性

整帧准备 BGR、gray、HSV候选；H不受限、S≤80、V≥180。每框至少3×3，保留框任意像素交叠则不计量；灰度均值<12，或均值≥250且标准差<3，视为不可观测。候选在框内做3×3开、闭运算，重裁回框，比例分母是整个矩形框面积，包含背景。[HSV与质量门](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:107)、[逐框计量](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:164)

这仍是面积粗估，没有语义分割或独立冰雪分类，不能从代码推出已可靠区分白漆、反光、原始纹理和真实冰雪。暗雪漏计、亮背景误计、定位框背景占比均需现场数据验证。

任一内部有效对象比例≥面积阈值即 WARN，每帧重算、不锁存。`result_code=MATCH` 仅表示存在业务对象；`snow_ratio` **只有业务对象总数恰为1且它有效**才给数值。两个对象即使有效并触发报警也返回 -1；一个有效一个无效也返回 -1。由于逐对象状态已隐藏，宿主无法从公开结果知道哪个对象报警或哪个失效。[汇总](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:336)

### 5.8 哪些配置可以动态修改

三组初始化只接受 C++ Config，没有路径重载或库内 YAML 解析器。五份业务 YAML 是模板，`camera.video_channel/image_width/image_height`、`canary.canary_enabled` 由宿主解释，无法自动开启多路、改格式或灰度测试。路径按进程当前环境交后端，不按 YAML 所在目录自动解析。

| 更新项 | 人员 | 高度限位 | 冰雪 |
| --- | --- | --- | --- |
| confidence | 赋值使用，但不校验 | 赋值使用，但不校验 | 有限／0～1校验后使用 |
| nms | 仅保存；后端固定NMS | 仅保存，未接业务NMS | 参与业务NMS |
| snow_ratio_threshold | 无 | 无 | 校验后用于报警 |
| 模型／输入尺寸 | 需释放重建 | 需释放重建 | 需释放重建 |
| 跨帧状态 | 更新不清连续计数 | 更新不清窗口 | 无跨帧告警状态 |

客户头写有“自动校验、非法不更新”，但人员／限位 `updateConfig()` 只有直接赋值，NaN、负值、>1可返回成功，不能将头注释当成已经落实的契约。[人员更新](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:541)、[限位更新](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:400)

## 六、工具与辅助能力详解

### 6.1 ALOG：只有宿主回调，没有旧 Logger 桥

包含 `alg/alog.h`，在工作线程启动前调用 `alg_log_set_cb()`。级别为 Debug=0、Info=1、Notice=2、Warn=3、Error=4、Fatal=5。没有库内阈值、文件／ring／sink、默认 stderr 桥、TaskDebug 或取证策略；未注册时立即返回，过滤与持久化由宿主承担。Fatal 本身不会终止进程。[日志实现](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:38)

消息在栈上以1024字节 `vsnprintf` 格式化，过长截断。tag/file/msg 只在回调期间有效，异步写日志必须复制。回调为同步执行，会加入调用延迟；未注册只是不格式化／不回调，宏实参仍会求值，不能理解成绝对零开销。

`g_cb` 是无锁非 atomic 全局函数指针。并发注册／注销与 emit 有数据竞争，且检查与调用之间再次读取它。建议在启动阶段注册，工作线程全部停止后再注销；不要在回调里递归发相同日志，也不要抛异常。[回调状态](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:14)

从根工程构建时，默认共享 alog 保持一份回调状态；静态模式仅把 PIC 归档嵌入 core，业务从 core 解析日志符号。业务目录独立构建的fallback仍会查找并链接alog，没有同样的单份嵌入处理；若找到静态归档，或宿主再把另一份 `libalog.a` 装入自身，可能形成不同回调状态，需避免重复嵌入。[静态模式链接](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:59)、[独立业务构建分支](/home/tronlong/lyp/code/edgevision/modules/person_detection/CMakeLists.txt:46)

### 6.2 高度限位 C++ 图片示例

示例现在链接 `edgevision::height_limit`、`edgevision::evs_core` 和所需日志目标，头文件由目标接口传递，旧 `common/include` 缺日志头问题已修复。根工程可用 `EVS_BUILD_EXAMPLES=ON` 构建；本轮在OpenCV配置下定向构建 `height_limit_example` 成功。

独立配置通过 `find_package(edgevision)` 寻找包，显式传 `edgevision_DIR` 最可靠。脚本默认根构建目录为 `build_env`，示例默认搜索 `build`，两者不一致；脚本的共享alog复制仍遗漏 `third_party/alog` 产物目录。

部署仍有两项源码问题：设置 `$ORIGIN` 的条件在导入目标已存在后再次判断 `NOT TARGET`，该分支不会执行；glibc238兼容目标仍仅 `add_dependencies`，未直接链接，且fmod替代的符号语义风险保留。上述部署链路未上板验证。

示例默认固定45°、最多5帧，通常达不到10帧；若图像时间戳跨度达到15秒也可能静止超时结窗，因此不保证有最终判定；模型及图片路径相对启动目录。配置YAML仍未被示例程序读取。

### 6.3 Python 人员 RKNN 探针

`examples/person_detection_py/person_detect.py` 通过脚本自己的 RKNNLite 封装直接调用 runtime，不调用 C++ `person_detection`。固定640、BGR、左上letterbox、填114；单类YOLOX按8400网格解码，objectness×class，默认类0，也可all-classes。先逆映射、裁剪到原图并去除退化框，再按类NMS，最后取整输出像素框；脚点取底边中心。[预处理](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:56)、[解码](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:682)

它与 C++ 人员的 RGB／居中／通用80类通路不同，不能把该脚本跑通等同于客户库适配成功。入库模型已由 `person_v3.rknn` 原样改名为默认的 `person.rknn`，默认缺文件问题已修复。README 的80类 `[1,8400,85]` 描述与本次模型元数据的单类 `[1,8400,6]` 不符。[默认模型名](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:749)

JSON 默认写当前工作目录，标注图可指定 `--save-dir`。批量运行应从临时输出目录启动，避免误写源码。推理计时只覆盖 runtime inference 调用，不含脚本预后处理和地面测量，不能与 C++ backend 计时直接比较。

### 6.4 Python 标定、地面测量与相机工具

`code/` 使用 Tkinter、OpenCV、NumPy、Pillow。requirements 为 OpenCV≥4.8且<5、NumPy≥1.26且<3、Pillow≥10且<13；它是独立桌面工具集合，不是核心库依赖。[依赖声明](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/requirements.txt:1)

| 工具 | 实现要点 | 边界 |
| --- | --- | --- |
| `camera_app.py` | 手动开相机；后台线程读帧；Windows后端回退；镜像预览／拍照一致；JPEG独占创建 | 本次测试用假摄像头，无实机采集 |
| `calibration.py/app` | 棋盘格内角点、内容去重、尺寸分组、亚像素、`calibrateCameraExtended` | 至少3帧可解；质量提示不等于现场精度 |
| `ground_geometry.py/app` | raw／calibrated／compare；四点单应、姿态、真值误差统计 | 要求分辨率一致，外推和地平线附近要拒绝或提示 |
| `desktop_app.py` | 标定与地面工具统一窗口 | 不包含手动拍照入口 |

棋盘内角点行列3～100，方格长有限且为正，支持mm/cm/m；先经典检测再SB，图片过大缩放后恢复原像素角点。以内容SHA去重，选有效角点最多的尺寸组；仅当整组角点相对首张都近乎完全相同时拒绝求解，并未逐对剔除相似视角。RMS为角点重投影像素误差，内参K仍以像素计；改变方格单位主要影响外参尺度。支持JSON/YAML/NPZ，NPZ禁止pickle。[标定求解](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/calibration.py:153)

独立启动四点工具默认raw，不自动读内参文件；从已有棋盘标定结果进入时携带内参并默认camera校正模式；校正模式先去畸变，再IPPE估姿。退化对应点、地平线、背向平面被拒绝，位于四点区域外标外推；姿态RMS>5px时禁用到相机距离。compare共用对应点与真值，分别报告两方法误差及方法间差值，无效值保持None，不当作0计入RMSE。[地面模型](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/ground_geometry.py:142)

GUI要求参考图、测量图和内参尺寸一致；`person_detect.py` 的加载器允许宽高比在1%容差内缩放回标定尺寸，二者不能混作同一契约。脚本显式 `--ground` 加载失败报错；自动寻找 `data/*地面标定*.json` 失败则可告警并关闭定位。

入库 `相机1地面标定_20261028_141506.json` 为1920×1080、约0.803×1.604m四点区域；`world_points_m` 已是米，不因原输入单位cm再乘0.01。文件中的历史相机姿态／RMS不是本次独立标定结果，更不是 C++ 人员模块可用的距离数据源。[数据文件](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/data/相机1地面标定_20261028_141506.json:1)

### 6.5 Windows 包装与文档生成

打包脚本限定 Windows x64，PyInstaller onedir/windowed，排除camera入口、测试及不相关大依赖；冻结后数据优先EXE旁data，不可写回退LOCALAPPDATA。验证脚本解压到新中文目录，清理Python／Conda环境，运行EXE `--self-test`，覆盖合成棋盘／投影、文件读写及Tk窗口，不开相机。[构建脚本](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/build_windows.py:67)、[包装验证](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/verify_windows_package.py:15)

本次没有生成或执行 Windows EXE/ZIP，74项Linux测试不能替代Windows移机验证。Doxyfile已改为当前alog和modules目录，并新增 `docs/groups.dox`；仍遗漏共享客户头所在的 `modules/include`，生成版本头也不在源码扫描目录。[Doxyfile](/home/tronlong/lyp/code/edgevision/Doxyfile:10)

### 6.6 模型资产与元数据

以下字节数与SHA-256均为本次直接读取目标树得到：

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `models/winch_model.rknn` | 10,665,756 | `aa328d06f185bdf126a10b0357a28caa1249246e89e14474eb7669b9237550b7` |
| `examples/person_detection_py/person.rknn` | 10,665,756 | `1276daa08004ff2d37ec84ffdb83a968647038bcdac14e2e86f109e91aa7ced5` |
| `examples/height_limit/zch_generalize_int8.rknn` | 6,747,548 | `9ef3d7cdcb3f31fefe9f5f7bd86efc29e6e1ab7b8783f9050848f1f5d1c3e8bf` |
| `models/yolov5s.onnx` | 28,932,988 | `1adc5b06dfe402427af2657ce5cdd9098ef3c5b1e718c9ad1362247f6eb0102e` |

三份 RKNN 可打印元数据均声明 RK3588、compiler2.1.0、原始输入 `[1,3,640,640]`、输出 `[1,8400,6]`，并有 `rgb2bgr=true`；量化布局声明为 int8 输入／输出。它们大小相同或形状相同不代表权重相同。元数据不能证明 RK3576兼容、输入RGB/BGR配套正确、SDK实际查询格式、推理精度或性能，仍须真实运行。这里依据模型二进制中的可打印元数据，不以README作为这些张量声明的证据；可用 `strings <模型文件> | head -9` 复查。

## 七、关键数据流分析

### 7.1 客户初始化与配置装配

```mermaid
flowchart TD
    CFG["主控读取配置，填业务Config"] --> INIT["Detector.initialize"]
    INIT --> READY{"已经初始化？"}
    READY -- 是 --> KEEP["返回0，保留原配置"]
    READY -- 否 --> CHECK["执行本模块的配置／能力检查"]
    CHECK --> LOAD["新建后端、读模型、rknn_init、查询输入输出"]
    LOAD --> SIZE["确定输入尺寸，配置预处理和所需decoder"]
    SIZE --> WARM{"配置warmup？"}
    WARM -- 否 --> OK["保存后端与配置，标记initialized"]
    WARM -- 是 --> RUN["用空白张量执行对应推理通路"]
    RUN -- 成功 --> OK
    CHECK -- 失败 --> ERR["返回模块错误码，回滚未提交资源"]
    LOAD -- 失败 --> ERR
    SIZE -- 失败 --> ERR
    RUN -- 失败 --> ERR
```

配置检查程度因模块而异：冰雪校验阈值、相机号并要求OpenCV，人员和限位的校验较弱。客户库不解析YAML，也不监听配置文件。输出格式验证取决于warmup与后端通路，详见5.2～5.3。

### 7.2 CPU 单帧检测主链

```mermaid
flowchart TD
    I["主控调用detect：ImageData＋所需工况"] --> V{"已初始化且本路图像合法？"}
    V -- 否 --> ERR["清公开结果，返回模块错误码"]
    V -- 是 --> RGB["借用RGB／灰度扩展为RGB"]
    RGB --> PRE["evs_core：缩放、letterbox，保存逆映射参数"]
    PRE --> API{"业务选择推理通路"}
    API -- 人员 --> GENERIC["infer：RKNN＋通用检测头解析／NMS<br/>输出84列人员兼容行"]
    API -- 限位／冰雪 --> ROWS["inferDetectionRows：RKNN＋显式单类YOLOX收行"]
    GENERIC --> PERSON["rows_to_persons：提取类别0与正分目标"]
    ROWS --> DEC["IDetectionDecoder：YOLOX行转Target"]
    PERSON --> MAP["map_target_to_original：回到原图坐标"]
    DEC --> MAP
    MAP --> RULE{"执行本模块规则"}
    RULE -- 人员 --> P["逐路完成并合并目标，执行区域策略"]
    RULE -- 限位 --> H["选框、安装观察、更新窗口并按条件裁决"]
    RULE -- 冰雪 --> S["候选分流、NMS、HSV计量与报警"]
    P --> OUT["填业务Result，返回0"]
    H --> OUT
    S --> OUT
    PRE -. "失败" .-> ERR
    GENERIC -. "失败" .-> ERR
    ROWS -. "失败" .-> ERR
    S -. "对象数量超限等错误" .-> ERR
```

人员的空data路会跳过，所有路均空才拒绝；非空路非法或推理失败时整次返回错误。图中错误出口清公开结果，但限位已有窗口状态保留，见4.4。客户框为原图像素左上点＋宽高，内部 `Target` 为归一化中心＋宽高。

### 7.3 人员多路与告警链路

```mermaid
flowchart TD
    INPUT["一次调用的2路或3路图像"] --> NEXT["取下一非空路"]
    NEXT --> INFER["居中RGB预处理 → infer通用解码／NMS"]
    INFER --> MAP["类别0正分框 → 映回原图"]
    MAP --> SHADOW["加入shadow_input"]
    MAP --> CONF{"达到业务置信度？"}
    CONF -- 是 --> DISPLAY["加入display_objects与策略目标"]
    CONF -- 否 --> MORE{"还有非空路？"}
    DISPLAY --> MORE
    MORE -- 是 --> NEXT
    MORE -- 否 --> POLICY["合并目标，执行一次人员区域策略"]
    POLICY --> UNKNOWN["当前distance全部为-1，不进入报警区域"]
    UNKNOWN --> OUT["返回目标列表，ALERT_NONE"]
```

当前没有“标定JSON→C++距离”的分支，没有输出路号或跨路跟踪。目标展示能工作与安全区域判定能工作是两项独立能力，当前只具备前一项源码通路。

### 7.4 限位窗口与最终裁决

```mermaid
flowchart TD
    F[本帧推理与安装观察] --> C{工况有效且角度至少5度}
    C -- 否 --> X[清窗口，Unknown，无报警]
    C -- 是 --> A{角度超过75度}
    A -- 是 --> E[结束；无本轮累计且无框则Unknown]
    A -- 否 --> N[帧数加1并检查静止时长]
    N --> Q{10帧或静止15秒}
    Q -- 否 --> U[本帧观察，decided=false]
    Q -- 是 --> E
    E --> Z[仅用结束帧：Missing／Wrong报警，Correct／Unknown不报警]
    Z --> R[复位；后续在窗帧可立即重开]
```

### 7.5 冰雪候选与计量分流

```mermaid
flowchart TD
    ROW["单类YOLOX行 → 原图逆映射／数值检查／像素裁剪"]
    ROW --> CAND["合法非零像素框 → snow_detections<br/>保留低分、零分和重复"]
    ROW --> FILTER["正分且达到业务置信度 → NMS"]
    FILTER --> COUNT{"业务对象超过2个？"}
    COUNT -- 是 --> ERR["整帧OutOfRange，清结果"]
    COUNT -- 否 --> VALID["逐对象检查小框、交叠、暗或均白"]
    VALID -- 有效 --> HSV["HSV阈值＋形态学，计算矩形框比例"]
    VALID -- 无效 --> INVALID["内部比例-1，不参与报警"]
    HSV --> ALARM["任一有效对象比例达到阈值 → ALERT_WARN"]
    HSV --> RATIO["仅总对象数为1且有效时，公开snow_ratio"]
    CAND --> OUT["成功结果：候选列表、报警、可用时的比例"]
    ALARM --> OUT
    RATIO --> OUT
    INVALID --> OUT
```

该流程当前受 OpenCV 编译错误阻断。图示描述源码意图，不作为本次运行成功证据。

### 7.6 日志与时间

```text
ALOG宏 → alg_log_emit（1024字节同步格式化） → 宿主回调
backend计时：run前 → run → 获取SDK输出 → 解析 → 结束
detect总时间：图像检查＋预处理＋backend计时＋业务判定＋日志等
```

没有内建总链路P50/P95、FPS、超时或取证；性能验收应由宿主另计墙钟时间，并说明是单路还是一次多路合并调用。

## 八、编译构建体系

### 8.1 目标、版本与链接

当前合并为一个核心库：`evs_core` 包含RKNN后端、预处理和decoder，不再生成 `libevs_tool`。默认主机stub交付六个运行库：core、三组业务、alog和rknnrt；静态日志配置将alog嵌入core，运行库减少为五个。真实SDK构建不安装RKNN运行库。

core和三个业务版本均为1.0.0.0、SONAME主版本1；alog仍为1.0.0。四份版本头通过 `cmake/version.h.in` 从各自project版本生成到build目录，安装后包含路径不变。升版本只改对应CMake project；宏仍代表编译时头版本，没有运行时版本查询接口。

新增 `edgevisionConfig.cmake`、版本文件和导出目标，构建树与安装SDK均支持 `find_package(edgevision CONFIG REQUIRED)`。目标为 `edgevision::evs_core`、`edgevision::person_detection`、`edgevision::height_limit`、`edgevision::winch_snow`、`edgevision::alog`；stub配置另导出rknnrt。接入示例见11.7。安装包按默认include/lib布局验证；导出头路径硬写include，修改 `CMAKE_INSTALL_INCLUDEDIR` 后可能失配。构建树包包含源码／build绝对路径，不具有安装SDK同样的目录迁移能力。

| 配置 | 主要依赖和搜索路径 |
| --- | --- |
| 默认共享日志＋stub | 业务→core/alog；core→alog/rknnrt；core安装RUNPATH为 `$ORIGIN`，stub随安装交付 |
| 静态日志＋stub | alog归档仅嵌入core；业务→core；core→rknnrt |
| 真实SDK | SDK头和runtime为core私有依赖，不导出编译机SDK路径；core不写SDK RPATH，宿主负责目标库搜索路径 |
| OpenCV | height启用穿孔实现，height/snow链接core/imgproc；完整snow构建仍失败 |

core与业务默认隐藏内部ELF符号，公共类和函数用 `EVS_API` 导出。`decode_person` 改为 `decode_flat6` 且没有旧别名；旧宿主需更新符号和链接配置并重编。隐藏符号、库合并与生成头均不构成旧ABI兼容保证。

Windows新增统一配置函数和自动导出意图，但函数内设置 `CMAKE_WINDOWS_EXPORT_ALL_SYMBOLS` 未向调用作用域传递，不能据此认定自动导出生效；本轮未构建Windows。

### 8.2 现行选项与依赖

| 选项／变量 | 现行语义 |
| --- | --- |
| `BUILD_TESTING` | CTest提供，默认ON；OFF不创建四个测试 |
| `EVS_WITH_OPENCV` | 默认OFF；ON启用冰雪计量与限位穿孔，目前冰雪编译失败 |
| `EVS_ALOG_STATIC` | 默认OFF；ON只把日志改PIC静态并嵌入core |
| `RKNN_API_LIB` | 真实runtime文件；可用同名环境变量 |
| `RKNN_API_LIB_DIR` | 不给完整库路径时搜索rknnrt/rknn_api |
| `RKNN_API_INCLUDE_DIR` | 真实SDK头目录 |
| `OpenCV_DIR` | OpenCV CMake包，可同名环境变量 |
| `EVS_OPENCV_INCLUDE/CORE/IMGPROC` | 三个**环境变量**同时给出时替代find_package |
| `EVS_BUILD_EXAMPLES` | 默认OFF；ON纳入高度限位C++示例，需OpenCV图像读写依赖 |
| `CLANG_FORMAT` | 指定检查程序；没有可执行程序就不创建check-format |

任一 RKNN_API_* 有值即进入真实SDK分支；未找到库变量或缺头目录时配置失败。直接给不存在的完整库路径可能到链接阶段才报错，配置通过不证明SDK路径有效。三个值全部未设置时自动用stub，并打印 `No RKNN SDK given`。stub只保证SDK接口存在，不检查模型内容；后端仍要求路径存在且文件非空。[SDK选择](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:93)

真实SDK分支也会默认创建同一批使用占位模型的测试；它们不是硬件模型测试，板端构建应设 `BUILD_TESTING=OFF`。

旧 `EVS_BACKEND=mock/x86/onnx` 不会切换运行时；旧 `EVS_BUILD_SHARED=OFF` 也不会产生core／业务静态归档。继续使用旧命令即使配置结束，也可能只是带未使用变量的默认stub构建。

### 8.3 固定提交的本次构建验证

环境：Linux x86_64、GNU C/C++13.3.0、CMake3.28.3、C++ OpenCV4.6.0。源码未修改；未安装clang-format，未运行风格检查。

本节实测提交为 **`e60d3be`**；到 `807fd77` 未修改构建及C++／Python实现，本轮未重复这些构建。以下命令仍可用于复现当前相同实现，从源码仓库外的可写目录执行，先确认HEAD为报告基线：

```bash
EVS_SRC=/home/tronlong/lyp/code/edgevision
EVS_WORK="$PWD/edgevision-work"
mkdir -p "$EVS_WORK"
git -C "$EVS_SRC" rev-parse --short HEAD
```

以下均为 `e60d3be` 的已执行结果；`807fd77` 的CI本地检查另见8.6：

| 验证项 | 结果 | 验证范围 |
| --- | --- | --- |
| 默认构建，无OpenCV、共享日志 | 构建成功，CTest 4/4 | 主机stub、空目标和错误路径 |
| 无OpenCV、静态日志 | 构建成功，CTest 4/4 | 日志嵌入core；业务库仍为共享库 |
| OpenCV＋示例 | 全量编译失败；其它三个测试定向3/3通过 | 限位穿孔代码已编译，未执行有目标分类；冰雪未编译通过 |
| 安装与外部最小调用 | 两种安装成功，人员空结果调用成功 | 安装内容、动态依赖、客户头与库调用 |
| NV12对照与限位示例 | 复现偏色；示例定向编译通过 | 转色数值对照、示例编译；未运行真实模型 |

#### 8.3.1 默认配置：构建与CTest 4/4

```bash
cmake -S "$EVS_SRC" \
  -B "$EVS_WORK/build/default" -DCMAKE_BUILD_TYPE=Release
cmake --build "$EVS_WORK/build/default" -j4
ctest --test-dir "$EVS_WORK/build/default" --output-on-failure
```

配置明确使用vendored stub。`test_types`、`test_winch_snow`、`test_height_limit`、`test_person_detection`全部通过。无OpenCV的snow测试主要验证合法配置返回NotSupported；它没有执行HSV检测。限位覆盖第10个空目标帧返回Missing+WARN；人员覆盖空路／全空路、空结果与释放。[测试入口](/home/tronlong/lyp/code/edgevision/tests/CMakeLists.txt:6)

stub固定640×640×3 NHWC UINT8，单输出 `[1,8400,6]`、全零float分数；`inputs_set/run`无条件成功，不需要NPU。输出类别／形状不具备真实模型多样性，因此不能据此验证NCHW、量化、复杂输出、有人告警、穿孔或有卷扬计量。[stub](/home/tronlong/lyp/code/edgevision/third_party/rknn_stub/stub.c:11)

#### 8.3.2 静态日志：构建与CTest 4/4

```bash
cmake -S "$EVS_SRC" \
  -B "$EVS_WORK/build/static_alog" \
  -DCMAKE_BUILD_TYPE=Release -DEVS_ALOG_STATIC=ON
cmake --build "$EVS_WORK/build/static_alog" -j4
ctest --test-dir "$EVS_WORK/build/static_alog" --output-on-failure
```

四项通过。`readelf`确认core不再依赖libalog.so，`nm -D`确认core导出 `alg_log_set_cb/alg_log_emit`。这是**静态日志配置**，core/业务仍是共享库，不能记作“纯静态构建”。

#### 8.3.3 OpenCV：全量编译失败，定向子集3/3

```bash
cmake -S "$EVS_SRC" \
  -B "$EVS_WORK/build/opencv" \
  -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "$EVS_WORK/build/opencv" -j4
```

配置通过，编译失败于 `modules/winch_snow/src/snow_measurement.h:50`：

```text
error: ‘kSnowRatioUnknown’ was not declared in this scope
       did you mean ‘evs::winch_snow::kSnowRatioUnknown’?
```

在同一原始源码树中定向构建其它三个测试：

```bash
cmake --build "$EVS_WORK/build/opencv" \
  --target test_height_limit test_person_detection test_types -j4
ctest --test-dir "$EVS_WORK/build/opencv" \
  -R 'test_(types|height_limit|person_detection)$' --output-on-failure
```

结果3/3。stub无框，未执行有ROI的穿孔分类；冰雪测试与HSV计量未运行。

#### 8.3.4 安装、动态依赖与外部调用

```bash
cmake --install "$EVS_WORK/build/default" \
  --prefix "$EVS_WORK/sdk/default"
cmake --install "$EVS_WORK/build/static_alog" \
  --prefix "$EVS_WORK/sdk/static_alog"
```

两种安装成功，安装集合新增CMake包与stub运行库，删除独立tool；四份生成版本头随SDK安装。按文件与符号链接去重计数，默认43个、静态日志41个。

模型、Python工具和测试不自动安装。主机stub配置的 `librknnrt.so` 已随SDK交付，真实SDK配置仍需板端自行提供runtime；二者不能混用。安装CMake包支持外部宿主链接，完整命令见11.7。

使用安装头／库编译11.1的独立人员调用，使用安装包的库搜索路径后输出：

```text
status=0 display=0 shadow=0 alert=0 camera=0xffffffff
```

这同时确认当前人员成功结果未填写相机字段，不能据公共打包函数推测其已实现。

安装头的版本探针编译通过，四个分量与 `EVS_CORE_VERSION_HEX == 0x01000000` 断言成立，打印 `1.0.0.0 0x1000000`。

#### 8.3.5 NV12探针与独立示例

NV12探针配置为2×2、禁letterbox，输入 `[100,100,100,100,255,128]`，对比首像素。本次输出：

```text
rc=0 evs=255,0,255 opencv=98,48,255
```

参考调用为 `cv::cvtColor(..., cv::COLOR_YUV2RGB_NV12)`。探针对比的是首像素，避开最后行列填灰边界；与源码查表错误相互支持，不是量化或模型误差。

探针完整源码如下，保存为 `$EVS_WORK/nv12_probe.cpp`：

```cpp
#include <iostream>
#include <vector>
#include <opencv2/imgproc.hpp>
#include "evs/infer_prepost.h"

int main() {
    uint8_t pixels[] = {100, 100, 100, 100, 255, 128};
    evs::Frame frame;
    frame.width = frame.height = frame.stride = 2;
    frame.format = evs::PixelFormat::NV12;
    frame.data = pixels;
    evs::PreprocessConfig cfg;
    cfg.input_width = cfg.input_height = 2;
    cfg.letterbox = false;
    cfg.target_format = evs::PixelFormat::RGB;
    evs::Preprocessor pre;
    if (!pre.configure(cfg)) return 1;
    std::vector<uint8_t> out;
    evs::PreprocessMap map;
    const auto rc = pre.run(frame, out, map);
    if (rc != 0) return 2;
    cv::Mat source(3, 2, CV_8UC1, pixels), reference;
    cv::cvtColor(source, reference, cv::COLOR_YUV2RGB_NV12);
    const auto rgb = reference.at<cv::Vec3b>(0, 0);
    std::cout << "rc=" << rc << " evs="
              << int(out[0]) << ',' << int(out[1]) << ',' << int(out[2])
              << " opencv=" << int(rgb[0]) << ',' << int(rgb[1])
              << ',' << int(rgb[2]) << '\n';
}
```

完成默认安装且系统具备OpenCV开发包后编译运行：

```bash
c++ -std=c++17 "$EVS_WORK/nv12_probe.cpp" \
  -I"$EVS_WORK/sdk/default/include" -L"$EVS_WORK/sdk/default/lib" \
  -Wl,-rpath-link,"$EVS_WORK/sdk/default/lib" \
  -levs_core $(pkg-config --cflags --libs opencv4) -o "$EVS_WORK/nv12_probe"
env LD_LIBRARY_PATH="$EVS_WORK/sdk/default/lib" "$EVS_WORK/nv12_probe"
```

高度限位示例复现：

```bash
cmake -S "$EVS_SRC" -B "$EVS_WORK/build/opencv" \
  -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "$EVS_WORK/build/opencv" --target height_limit_example -j4
```

定向构建已通过，旧日志头包含错误已消除；完整构建仍受snow计量错误阻断。示例运行和板端部署未验收。

#### 8.3.6 全文复核的定向验证

以下为 `e60d3be` 新增边界探针，不计入仓库CTest数量：

| 检查 | 输入与方法 | 结果 |
| --- | --- | --- |
| 人员／限位像素转换 | 直接调用各源码转换函数；100×100图，Target中心(0,0)、宽高(0.4,0.4) | 均输出(0,0,40,40)，正确图内交集为20×20，见9.2 |
| 限位零阈值 | 默认无OpenCV SDK＋stub，64×64 RGB128；臂长30m、臂角30°、时戳1～10秒，各阈值新建实例跑10帧 | 阈值0.5：0框、Missing/WARN；阈值0：8400框、Unknown/NONE，均返回0且decided=true |
| 业务target头传播 | 构建树包消费者只链接 `edgevision::person_detection`，包含其客户头 | 配置成功，编译缺 `evs/export.h`；同时链接core的11.7示例已通过 |
| Windows配置作用域 | CMake脚本include平台函数并调用，检查调用后的变量 | `CMAKE_WINDOWS_EXPORT_ALL_SYMBOLS` 仍未定义；未构建Windows二进制 |

无目标stub不代表任意阈值下列表都为空；零阈值结果也不代表真实模型精度。框转换探针检查的是原函数，未修改源码或绕过OpenCV编译错误。

### 8.4 Python工具测试与可复现环境

**原测试提交为 `8aabec8`**；此后Python代码、依赖清单和测试未变；`e60d3be` 全文复核时因依赖缺失未完成动态复验。原环境为Python3.12.3、OpenCV4.10.0、NumPy2.1.3、Pillow10.4.0、Tk8.6，在Linux虚拟显示下完成 **74/74**。

复现时准备Python虚拟环境，按源码 `requirements.txt` 安装依赖；Tk、Xvfb由系统提供。确认 `import cv2, numpy, PIL, tkinter` 成功后，在源码目录执行：

```bash
cd "$EVS_SRC/examples/person_detection_py/code"
PYTHONDONTWRITEBYTECODE=1 xvfb-run -a python3 -m unittest -v \
  test_desktop test_ground test_calibration test_camera
```

覆盖几何、读写、隐藏Tk窗口和模拟相机生命周期；不包含顶层 `person_detect.py` 自己复制的CPU解码／定位代码。

`e60d3be` 复核时重新尝试因环境缺Tk，四个模块导入失败，未进入74项测试；该依赖错误不作为业务回归失败。16个Python文件均通过AST语法解析。真实相机／RKNN、Windows包和现场精度仍未验证。

### 8.5 交叉编译与板端部署

仓库工具链读取 `EVS_CC/EVS_CXX`，默认PATH上的aarch64 GNU编译器；`EVS_SYSROOT`只设置 `CMAKE_FIND_ROOT_PATH`，**没有设置 `CMAKE_SYSROOT`**。编译器自身sysroot与显式选项仍须核对，不能认为设置这个变量就配置好了编译和链接的全部系统头／库。[工具链](/home/tronlong/lyp/code/edgevision/cmake/aarch64-linux-gnu.toolchain.cmake:14)

下面是源码支持的配置方式，**本次未执行交叉验证**：

```bash
export EVS_CC=/path/to/aarch64-linux-gnu-gcc
export EVS_CXX=/path/to/aarch64-linux-gnu-g++
export EVS_SYSROOT=/path/to/target/sysroot
cmake -S "$EVS_SRC" \
  -B "$EVS_WORK/build/aarch64" \
  -DCMAKE_TOOLCHAIN_FILE="$EVS_SRC/cmake/aarch64-linux-gnu.toolchain.cmake" \
  -DBUILD_TESTING=OFF \
  -DRKNN_API_LIB=/path/to/aarch64/librknnrt.so \
  -DRKNN_API_INCLUDE_DIR=/path/to/rknn/include
cmake --build "$EVS_WORK/build/aarch64" \
  --target person_detection height_limit winch_snow -j4
```

示例未开OpenCV，因此snow虽能编译，却不能成功初始化；正式计量需先解决当前源码编译阻断再启用OpenCV。每次换工具链使用新build目录；检查产物架构、runtime／SDK版本、glibc与OpenCV ABI、模型适配、库搜索路径及宿主重编。不能复制x86 stub到板端代替真实runtime。

### 8.6 CI与风格检查的覆盖范围

CI约定使用带 `edgevision` 标签的shell runner。机器须预装cmake、C++17编译器、make、clang-format，以及打包所需的tar、curl、支持 `grep -P` 的grep等工具。[CI配置](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:1)

| 阶段／job | 执行内容 | 产物 |
| --- | --- | --- |
| check／`check-format` | Debug配置→格式检查；缺clang-format时目标不存在，job失败 | 无 |
| build／`build-and-test` | Debug配置→编译→CTest→安装 | `build/ci-install/`，artifact声明保留1周 |
| release／`package-release` | 版本检查→压缩安装树→上传Generic Package→创建Release及下载链接 | `edgevision-<版本>.tar.gz` |

默认产物是 **Debug＋主机RKNN桩**，未启用OpenCV或示例。runner中的 `RKNN_API_*` 环境变量可改用真实SDK，脚本没有强制隔离；当前也没有板端交叉构建步骤。[构建参数](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:39)

**触发条件与风险：**

- workflow允许MR、分支和任意tag，抑制已有MR的分支流水线。但两个检查／构建job没有rules，按GitLab默认排除MR作业的语义推导，可能出现MR无检查、分支又被抑制的漏跑风险；尚未经服务器CI Lint验证。[本仓规则](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:7)、[GitLab规则说明](https://docs.gitlab.com/ci/jobs/job_rules/)
- 发布job只匹配v前缀tag，并要求去v后的字符串等于根project版本。当前 `v1.0.0.0` 通过，`v1.0.0`、`v1.0.0.1` 被拒绝；非v标签仅检查／构建。脚本不比对CHANGELOG或各业务版本。[版本检查](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:58)
- release通过默认artifact传递取得前序安装树，无需共用job工作目录。[GitLab产物传递规则](https://docs.gitlab.com/ci/jobs/job_artifacts/)
- 包上传用 `CI_JOB_TOKEN`，创建Release用 `GITLAB_RELEASE_TOKEN`。HTTP错误使curl失败；若第二步失败，包可能已上传，脚本不回滚。[发布请求](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:73)

**验证范围：** 本地YAML解析和三个job的Shell语法检查通过；以替代curl模拟发布，正确tag能生成压缩包及合法Release JSON，错误tag被拒绝。实际runner、服务端lint、权限、上传和Release均未验收。

风格检查覆盖modules、examples的C++／头、alog、include/src/tests，未覆盖Python、示例compat.c及stub头。CI未启用OpenCV和示例，不能覆盖冰雪可选分支编译错误或真实有目标业务场景；本机缺clang-format，未执行格式检查。[扫描范围](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:206)

### 8.7 历史测试与板端记录的使用限制

上一版 `e3e86d9` 的mock共享6/6、纯静态4/4，`d6b63ba` 的OpenCV／CLI／模型回归，以及更早设备帧率和UI取证，均属于旧架构。当前测试、输入、库名、模型路径、日志和业务接口已变化，不能转写为当前 `807fd77` 的实测保证。

本报告保留历史基线和变更对照以解释迁移；旧截图、Base64架构图、过时命令及逐次历史结果不再置于现行实现正文。旧SDK和 `archives/` 可用于历史追溯，不能作为本提交二进制。若需重用旧结论，必须同时复核提交、模型SHA、设备、runtime、预处理与宿主版本。

## 九、接口设计与数据契约

### 9.1 客户头、类型与ABI迁移

客户包含 `alg/person_detection.h`、`alg/height_limit.h`、`alg/winch_snow.h`，共享业务结构由 `alg/alg_common.h` 定义，错误类型由 `evs/types.h` 提供。现行 `evs::winch_snow` 与旧 `evs::winch_ice` 不同，类／命名空间／结构字段／库名都发生变化，不能只重命名so替换旧插件。

PIMPL减少实现细节暴露，但接口仍含 `std::string/std::vector/std::unique_ptr` 和C++名字修饰，依赖工具链、标准库与编译ABI。SONAME=1和版本1.0.0.0不构成对任意旧宿主的ABI兼容承诺；应同步整套客户头、core及业务库并重编宿主。没有旧冻结头／插件混用测试，也没有C ABI算法包装。

### 9.2 图像、框与缓冲

| 类型 | 坐标／格式 | 宿主应注意 |
| --- | --- | --- |
| `ImageData` | 紧凑RGB24或8位灰度；uint32尺寸；timestamp_ms | 无stride、buffer length、相机号或颜色枚举 |
| 底层 `Frame` | RGB/BGR/NV12，字节stride，timestamp_us，camera_id | CPU必须有data；dma_fd不能替代它 |
| 内部 `Target` | 归一化中心x/y与w/h | decoder阶段相对模型；逆映射后才相对原图 |
| `Detection`／`DetectedObject` | 原图像素左上x/y＋width/height，uint32 | 不能再套中心坐标公式；不要重复乘图宽 |
| 人员位置 | distance_m=-1、angle_deg=-1 | 当前始终未知，不按0米处理 |

客户make_frame会拒绝空指针、非正尺寸、不支持通道以及可能溢出的尺寸；人员允许部分空路，限位／冰雪单路空输入报错。RGB借用至返回，灰度局部扩展，库不负责释放原始像素。没有缓冲长度可校验实际可读内存，也不应把BGR字节标成RGB送入。

`map_target_to_original`不裁剪归一化框。人员／限位的像素转换先钳制左上点，再以原宽高限制右下边界，左／上越界时没有扣掉被裁去部分，可能把框向图内画大。例如100×100图、中心(0,0)、归一化宽高(0.4,0.4)，正确图内交集为20×20，两个转换函数实测均输出(0,0,40,40)。冰雪按四边先裁剪再舍入，此例为20×20；差异不只是1像素舍入。[人员转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:289)、[限位转换](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:91)

### 9.3 工况、单位与同步

`WorkingCondition.context_valid` 默认true，焦距默认0，臂长／幅度为米、角度为度；包含is_working、起升／伸缩动作和timestamp_us。库不检查图像／工况时间差，也不要求时间单调；限位自身用图像timestamp_ms算静止时长，倒退存在前述风险。[工况定义](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:70)

人员会校验更多业务数值，限位只围绕臂长／臂角有效性处理，冰雪detect没有工况参数。焦距没有参与当前人员地面定位；不能由字段存在推导已经实现变焦适配。

### 9.4 相机号：三种现行行为

通用 helper 定义低字节先放第一路、空字节0xFF。例如 `pack_camera_channel(7)==0xFFFFFF07`，相机0为合法值。但客户实现没有统一遵守这个形式：

| 模块／入口 | 本提交实际值 | 影响 |
| --- | --- | --- |
| 三个人员结果 | 成功也保持默认`0xFFFFFFFF` | 合并目标无法识别来源，目标本身也无相机号 |
| 高度限位结果 | 成功也保持`0xFFFFFFFF` | 不能靠返回字段判断实际通道 |
| 卷扬冰雪结果 | 直接写配置单号，如`7==0x00000007` | 高字节不是0xFF；不可按通用打包解释 |
| 冰雪未初始化／释放后失败 | `0xFFFFFFFF` | 就绪失败仍保留配置原值 |

冰雪当前测试也断言camera==7，说明这不是报告中的进制显示问题。宿主应明确按模块处理并在外部保存路由信息；公共头引用pack的注释与实现不一致，应作为接口整改项。[冰雪赋值](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:272)、[人员结果发布](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:517)

### 9.5 返回值、结果与错误码

先区分三个不同的问题：

| 读取顺序 | 看哪个值 | 它回答什么 |
| --- | --- | --- |
| 1 | `detect()`返回的 `ErrorCode` | 这次调用是否成功执行？0为成功，非0先处理错误 |
| 2 | 结果中的 `result_code`，以及功能专有字段 | 得到了什么业务结果？例如限位还要看是否已结束一轮 |
| 3 | `alert_level` | 本次业务判断是否要求报警？不要由“有框”或“调用成功”替代它 |

`ErrorCode`非0时按`0xMMMMEEEE`解释。`ResultCode` 和 `AlertLevel` 都是int32枚举0／1，`AlarmState`则是内部0／1／2，不按数字互换。

`make_error(module,status)` 对成功0、module0或已带模块码原样返回，否则补高16位；`make_module_error()`在低16位0xC000～0xFFFF生成模块自有码。旧 `with_module/make_status` 已删除。[错误工具](/home/tronlong/lyp/code/edgevision/include/evs/types.h:105)

| 例码 | 当前典型触发 |
| --- | --- |
| `0x00041007` | 人员near-load未初始化／释放后调用 |
| `0x00043002` | near-load全部路为空或非1/3通道 |
| `0x00046001` | near-load模型文件不可读（StorageRead） |
| `0x00071002` | 限位单路data为空 |
| `0x00073003` | 限位图像尺寸非法 |
| `0x00081009` | 冰雪合法配置但构建无OpenCV |
| `0x00081003` | 冰雪非法热更新，或NMS后对象超过2个 |
| `0x00084001` | 冰雪初始化配置非法 |
| `0x00082003` | 冰雪模型／输出形状不符（在对应验证被执行时） |

不要把头文件常见错误码清单当成每条失败路径的穷举。特别是文件打不开返回StorageRead；成功初始化也不等于所有输出验证已经执行，通用infer甚至可成功空结果。

### 9.6 冰雪专用接口的数据契约

宿主读取顺序为：返回0→读取候选（不要求MATCH）→区分MATCH与比例→读取告警。候选数组可在NO_RESULT时非空；MATCH不保证有可用比例；比例-1不保证无报警。

| 情形 | result_code | snow_ratio | alert |
| --- | --- | --- | --- |
| 只有低分合法卷扬候选 | NO_RESULT | -1 | NONE |
| 一个业务对象，计量有效 | MATCH | 0～1 | 按阈值 |
| 一个业务对象，过小／不可观测 | MATCH | -1 | NONE |
| 两个业务对象，至少一个有效并过阈值 | MATCH | -1 | WARN |
| NMS后超过两个对象 | 调用错误并清结果 | -1 | NONE |
| 无OpenCV正常初始化 | 返回NotSupported，不能进入合法检测 | 不适用 | 不适用 |

相比旧接口，宿主无法逐个读取valid、ratio或掩码；不要继续编译旧的 `result.objects[i].valid`，也不要用 `snow_ratio>=0` 作为是否处理告警的先决条件。此表是源码契约，当前有目标HSV分支未完成编译运行验收。

### 9.7 宿主接入ALOG回调

```cpp
#include <cstdio>
#include "alg/alog.h"

static void host_log(int level, const char* tag, const char* file,
                     int line, const char* message) {
    if (level < ALG_LOG_WARN) return;
    std::fprintf(stderr, "[%s] %s:%d %s\n", tag, file, line, message);
}

// 在任何算法工作线程启动之前调用：
// alg_log_set_cb(host_log);
// 停止全部日志调用后再执行 alg_log_set_cb(nullptr)。
```

回调参数在函数返回前使用；若投递到宿主队列，应复制文本。静态日志模式将这两个符号解析到core，不再另外链接一份私有日志状态。日志级别过滤在宿主回调中执行。

## 十、输入、诊断与功能安全边界

### 10.1 源码与模型的可审查性

旧x86受保护源已删除，当前参与构建的C/C++实现可按明文检查；RKNN／ONNX模型仍为二进制，本文不从metadata推测网络实际语义、训练数据或识别精度。没有检查SDK内部内存管理、驱动隔离或芯片兼容性。

### 10.2 输入与内存边界

公开图像指针没有长度字段，尺寸检查不能证明缓冲足够。底层Frame还缺充分stride／奇数NV12检查，SDK通用输出的尺寸防御也弱于专用通路。宿主必须提供可信布局，模型与runtime也应配套；不能把模型张量或本地输入当成已经经过完整恶意输入防护。

日志可能包含模型路径、源码文件路径和现场诊断信息；宿主决定保存范围与访问控制。当前没有旧共享内存输入，因此上一版 `/picshare`／`/detection_boxes` 并发协议、安全边界和性能参数不再描述现行库。

### 10.3 告警可用性与未知值

算法库输出的是观测与判断，不负责执行联锁、保持报警、恢复策略或传感器故障处置。`ALERT_NONE` 可表示无对象、未知距离、未知姿态、计量无效或窗口未结束，不能一律解释为确认安全。人员当前甚至所有正常识别都不能进入区域告警，必须在正式接入前解决。

头文件中的≤1秒、≤15秒、≥1fps是需求／说明，当前没有相应强制执行与本次硬件验收。五处初始化注释已由“约60秒返回Timeout”改为“超时控制预留，当前实现未启用”；这次是说明纠正，没有增加超时机制。SDK卡死、低帧率、时戳倒退、相机离线后的主控行为须由产品定义并验证。[初始化说明](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:108)

## 十一、典型接入与验证场景

### 11.1 场景一：主机stub最小人员调用

把以下程序保存为宿主工程的 `main.cpp`。模型路径从命令行传入，库由11.7的CMake链接。该调用已用默认安装头／库和stub验证，输出成功空结果；真实人员模型适配见11.2。

```cpp
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <vector>
#include "alg/person_detection.h"

int main(int argc, char** argv) {
    if (argc != 2) {
        std::cerr << "usage: evs_host MODEL_PATH\n";
        return 1;
    }
    evs::person::PersonNearLoadConfig config;
    config.model_config.Model_path = argv[1];
    evs::person::NearLoadDetector detector;
    const auto init_status = detector.initialize(config);
    if (init_status != 0) {
        std::cerr << "initialize=0x" << std::hex << init_status << '\n';
        return 2;
    }

    std::vector<uint8_t> pixels(64 * 64 * 3, 128);
    evs::ImageData image;
    image.data = pixels.data();
    image.width = 64;
    image.height = 64;
    image.channels = 3;
    image.timestamp_ms = 1000;
    evs::ImageData absent;
    evs::WorkingCondition condition;
    condition.context_valid = true;
    condition.is_working = 1;
    evs::person::PersonNearLoadResult result;
    const auto status =
        detector.detect(image, absent, absent, condition, result);
    if (status != 0) {
        std::cerr << "detect=0x" << std::hex << status << '\n';
        return 3;
    }
    std::cout << "status=" << status
              << " display=" << result.display_objects.size()
              << " shadow=" << result.shadow_input.size()
              << " alert=" << static_cast<int>(result.alert_level)
              << " camera=0x" << std::hex << result.camera_channel << '\n';
    detector.release();
    return 0;
}
```

无图像的路传空 `ImageData`；实际图像缓冲保持到 `detect()` 返回。告警读取 `alert_level`，返回值只表示调用是否成功。完整编译、运行命令见11.7。

### 11.2 场景二：接入真实人员模型

先用真实SDK配置构建，确认没有落到stub；准备兼容当前通用80类解码的模型，核对输入格式／尺寸和输出日志，再使用同样的客户调用形状。不要直接拿单类 `person.rknn` 替代80类模型后假定自动兼容。

即使框已正确显示，仍须恢复C++地面定位、参考点／角度、相机来源及多路策略后再验收告警。Python单类探针可用于独立模型与标定联调，但不能自动改变C++业务库。

### 11.3 场景三：限位窗口接入

使用 `LimitStatusConfig` 与 `WorkingCondition`，输入紧凑RGB／灰度，提供合理递增图像时间戳。返回0后分别处理本帧 `detections`、`decided`、`switch_state` 与 `alert_level`；最终Unknown不能按Wrong/Missing自动报警，当前实现为Unknown不报警。

有框分类需OpenCV且需独立带标签ROI测试；正确／错误安装、低对比、模糊、方向偏转和孔位置偏差应分别验收。窗外不等于不推理，频率与功耗需宿主调度。现行基本臂、终帧裁决与重开逻辑应先明确业务期望再修实现。

### 11.4 场景四：冰雪接入

先解决OpenCV编译阻断，再构建并验证真实runtime；以 `WinchSnowConfig` 绑定一个0～254相机号，一实例一路，主副卷扬各建实例。`detect(image,result)` 无工况参数，工况门控／重试／锁存由宿主做。

读取告警前不以 `snow_ratio!=-1` 为门槛，双对象报警仍可能比例未知；`snow_detections` 用于观察卷扬候选。若现场必须逐卷扬显示比例／有效性，目前公开接口信息不足，需要补充契约后实现。

### 11.5 场景五：现场标定和离线误差对照

最小操作顺序：启动 `code/ground_app.py`，导入固定机位照片，标记4个不共线地面点并填写实测坐标／单位，计算单应后导入同分辨率人员图，手工点击脚底接地点并填写独立真值。GUI不自动检测人员；自动框脚点由顶层RKNN探针提供。

使用Python `code/` 完成内参、raw／calibrated四点和独立真值统计。记录分辨率、是否镜像、畸变参数、世界单位与参考点，外推点与地平线附近单独标记。可比较方法差值，但方法差值不是对真实距离的精度。

当前库没有旧OfflineEvaluator或mAP CLI；检测模型现场精度需独立人工标注数据与另外的评测流程。文件中的历史RMS、模型自产标注或合成测试都不能替代现场真值。

### 11.6 场景六：新增业务与模型格式

复用业务目录的客户头／PIMPL／版本／Config／CMake组织，新增模块号、模型验证和实际边界测试。无需恢复旧插件登记，直接链接core；但若功能需要新的输出形式，先明确是扩展显式单张量收行还是通用80类兼容解码，避免误把一个通路的能力套到另一个。

增加参数时保证它确实参与计算，并让非法更新不改变旧状态。公开结果应区分检测存在性、计量有效性和报警，提前决定多路来源标记与未知值。构建验证须覆盖OpenCV、共享／静态日志、安装消费者以及真实模型至少一种正例。

### 11.7 业务共享库的链接与部署

旧版的“插件库”现为三个直接链接的业务共享库。宿主包含客户头、链接所需业务库、创建Detector并调用接口；当前无注册入口、插件目录扫描或 `dlopen` 加载流程。

| 接入功能 | 包含的客户头 | 业务链接目标／库 | 创建的对象 |
| --- | --- | --- | --- |
| 人员三功能 | `alg/person_detection.h` | `person_detection` / `libperson_detection.so` | `evs::person::NearLoadDetector`、`UnderLoadDetector`、`UnderBoomDetector` |
| 高度限位 | `alg/height_limit.h` | `height_limit` / `libheight_limit.so` | `evs::height_limit::Detector` |
| 卷扬冰雪 | `alg/winch_snow.h` | `winch_snow` / `libwinch_snow.so` | `evs::winch_snow::Detector` |

各检测器使用自己的Config和Result；下面类型名沿用上表对应命名空间，`condition` 为 `evs::WorkingCondition`：

| 检测器 | 初始化配置 | 结果类型 | 检测调用 |
| --- | --- | --- | --- |
| `NearLoadDetector` | `PersonNearLoadConfig` | `PersonNearLoadResult` | `detect(boom, left, right, condition, result)` |
| `UnderLoadDetector` | `PersonUnderLoadConfig` | `PersonUnderLoadResult` | `detect(left, right, condition, result)` |
| `UnderBoomDetector` | `PersonUnderBoomConfig` | `PersonUnderBoomResult` | `detect(left, right, condition, result)` |
| 限位 `Detector` | `LimitStatusConfig` | `LimitStatusResult` | `detect(image, condition, result)` |
| 冰雪 `Detector` | `WinchSnowConfig` | `WinchSnowResult` | `detect(image, result)` |

公共依赖为core及日志运行库，真实推理另需同架构 `librknnrt.so`。正式冰雪要求OpenCV，限位有框安装判断也要启用OpenCV；当前冰雪编译错误见8.3.3。

**方式一：宿主与源码一起构建。** 宿主目录放置11.1的 `main.cpp` 和下面的 `CMakeLists.txt`，配置时传 `-DEDGEVISION_SOURCE_DIR="$EVS_SRC"`；OpenCV和日志选项按第八章设置。

```cmake
cmake_minimum_required(VERSION 3.16)
project(evs_host LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(EDGEVISION_SOURCE_DIR "" CACHE PATH "EdgeVision source directory")
add_subdirectory("${EDGEVISION_SOURCE_DIR}" "${CMAKE_BINARY_DIR}/edgevision")
add_executable(evs_host main.cpp)
target_link_libraries(evs_host PRIVATE
    edgevision::person_detection edgevision::evs_core)
```

**方式二：使用已安装SDK或构建树的CMake包。** 同一 `main.cpp` 对应的完整CMake如下：

```cmake
cmake_minimum_required(VERSION 3.16)
project(evs_host LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
find_package(edgevision CONFIG REQUIRED)
add_executable(evs_host main.cpp)
target_link_libraries(evs_host PRIVATE
    edgevision::person_detection edgevision::evs_core)
```

将两个文件放入 `$EVS_WORK/host`，先完成默认构建和安装，再执行：

```bash
cmake -S "$EVS_WORK/host" -B "$EVS_WORK/build/host" \
  -DCMAKE_PREFIX_PATH="$EVS_WORK/sdk/default"
cmake --build "$EVS_WORK/build/host" -j4
# 仅用于主机stub；板端传入真实模型。
printf 'stub' > "$EVS_WORK/example.stub.rknn"
env LD_LIBRARY_PATH="$EVS_WORK/sdk/default/lib" \
  "$EVS_WORK/build/host/evs_host" "$EVS_WORK/example.stub.rknn"
```

构建树方式将包位置改为 `-Dedgevision_DIR="$EVS_WORK/build/default/cmake"`，无需先安装。需要限位或冰雪时替换／追加对应 `edgevision::height_limit`、`edgevision::winch_snow` 并使用各自接口；公共头由目标接口传递。**构建树接入必须保留显式core链接**：业务目标对core是PRIVATE依赖，单独链接业务目标不能传播其公共客户头所需的evs包含目录；安装后头被合并到同一include目录，可能掩盖这一问题。

`e60d3be` 核验时验证了两种接入方式、默认／静态日志SDK，并将默认SDK复制到新前缀重新查找包、编译和运行；均输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff`。不再需要手工查找tool或额外指定stub构建目录；生成版本头也经安装包编译检查。

**板端部署。** 保持下列目录关系，将实际so文件及 `.so.1` 符号链接一同交付；真实SDK配置不自动安装RKNN运行库，模型也需单独交付。

```text
deploy/
├── bin/evs_host
├── lib/                    所需业务库、core、默认模式下的alog
│                           配套librknnrt及所需OpenCV运行库（或使用板端系统库）
└── models/                 经验证的真实RKNN模型
```

在 `deploy/` 下启动人员示例：

```bash
env LD_LIBRARY_PATH="$PWD/lib" bin/evs_host "$PWD/models/person.rknn"
```

宿主负责模型路径和YAML到Config的转换，库不自动读取安装的配置模板。默认共享日志下，宿主若直接调用 `alg_log_set_cb()`，还需包含 `alg/alog.h` 并链接 `edgevision::alog`；`EVS_ALOG_STATIC=ON` 时该符号由core提供，勿重复嵌入日志归档。设备上的库、头、模型与工具链须配套，主机stub不可部署为板端runtime。

## 十二、问题清单、后续重点与验证边界

### 12.1 已确认问题与影响

以下问题按影响分组，证据分为实测、源码确认和待环境验证的风险。

**第一组：优先处理，会影响识别或报警。**

| 问题 | 会出现什么现象 | 核验方式与详细入口 |
| --- | --- | --- |
| 人员没有地面映射 | 识别到人也不能判断是否在危险区域，区域告警无法触发 | 源码确认；[5.5.3](#553-当前不能完成区域告警) |
| 冰雪OpenCV分支编译失败 | 所需像素计量功能无法完成全量构建 | 实测；[8.3.3](#833-opencv全量编译失败定向子集33) |
| 人员／限位左上越界框转换错误 | 输出框可能大于真实图内交集；不是单纯舍入误差 | 定向探针；[9.2](#92-图像框与缓冲) |
| 限位confidence=0保留零分框 | 无目标stub可从Missing报警变成Unknown不报警 | 公开API探针；[5.6.1](#561-模型观察结果与状态枚举) |
| CPU的NV12颜色转换错误 | 彩色图像明显偏色，可能影响模型输入 | 实测；[5.1](#51-preprocessor把原图变成模型输入) |
| 通用推理的NCHW标记与NHWC数据不一致 | 对应模型可能按错误布局读取图像 | 源码风险，需真实SDK确认；[5.2](#52-rknnbackend加载模型并执行推理) |
| 限位窗口只采用最后一帧 | 前面多帧正确，最后一帧漏检也会被判未安装 | 源码确认；[5.6.2](#562-检测窗口) |

**第二组：对外接口与业务约定不一致。**

| 问题 | 会出现什么现象 | 详细入口 |
| --- | --- | --- |
| 人员／限位不校验更新阈值，NMS配置未接入 | 非法参数返回成功；调整NMS阈值不改变对应业务行为 | [5.8](#58-哪些配置可以动态修改) |
| 各模块相机字段不统一 | 人员／限位未填路号；冰雪单号不能按通用打包格式解释 | [9.4](#94-相机号三种现行行为) |
| 限位未检查基本臂条件，结束后可立即重开 | 与头文件描述的检测时机不完全一致 | [5.6.2](#562-检测窗口) |
| 通用解码不认识输出头仍可能返回成功 | 模型适配失败可能被当成“没有目标” | [5.3.2](#532-人员使用的通用兼容解析) |
| 影子列表并非完整原始候选 | 人员已过后端筛选，限位已过置信度过滤 | [5.5](#55-人员检测库)、[5.6](#56-高度限位库) |
| 冰雪隐藏逐对象比例与有效性 | 两个对象中有一个触发报警，公开比例仍可能是-1 | [9.6](#96-冰雪专用接口的数据契约) |
| 限位依赖图像时间戳，错误帧不清窗口 | 时间倒退、失帧后的裁决可能不符合宿主预期 | [5.6.2](#562-检测窗口) |
| 初始化超时明确预留，响应与帧率仍只有需求描述 | 不能把超时保护、1秒响应等写成已实现保证 | [10.3](#103-告警可用性与未知值) |

**第三组：构建、资源管理和部署仍需完善。**

| 问题 | 会出现什么现象 | 详细入口 |
| --- | --- | --- |
| MR流水线可能漏跑检查job | workflow放行MR，但检查job未显式加入MR；分支又可能被抑制 | 规则推导，待服务器验证；[8.6](#86-ci与风格检查的覆盖范围) |
| 示例脚本构建目录与包搜索目录不一致 | 默认可能找不到新包或拾取旧build；独立RPATH设置分支未执行 | 源码确认；[6.2](#62-高度限位-c-图片示例) |
| 真实SDK安装不带runtime | 板端仍须部署配套RKNN和OpenCV；主机stub包已包含runtime | 源码确认；[8.3.4](#834-安装动态依赖与外部调用) |
| 构建树业务target未传播core公共头依赖 | 只链接业务target会缺evs头，当前需显式再链接core | 编译探针；[11.7](#117-业务共享库的链接与部署) |
| 日志回调注册与输出没有同步 | 并发修改回调存在数据竞争 | [6.1](#61-alog只有宿主回调没有旧-logger-桥) |
| 底层重复load及release后的状态处理不完整 | 旧上下文可能被覆盖，仍可读到旧尺寸和耗时 | [5.2](#52-rknnbackend加载模型并执行推理) |
| 预处理边缘和布局检查不足 | 同尺寸末行列填灰；畸形stride／NV12有越界风险 | [5.1](#51-preprocessor把原图变成模型输入) |
| 示例部署与文档覆盖仍有缺口 | 默认模型名已修复；脚本目录、运行库复制和Doxygen扫描仍需修正 | [第六章](#六工具与辅助能力详解)、[8.6](#86-ci与风格检查的覆盖范围) |

### 12.2 如何判断是否具备交付条件

目前已有三组业务库、合并核心、CMake包导出、客户接口及默认主机构建和调用验证。要作为现场安全功能交付，还需同时确认：**能识别目标、业务判断正确、无效输入处理符合约定、目标设备持续运行稳定**。

当前三个功能各有未完成环节：人员缺地面定位与区域告警；限位缺完整窗口证据处理和现场穿孔验收；冰雪需先修复编译，再验证比例与报警。前三章的架构说明和主机测试结果不替代这些业务验收。

### 12.3 建议实施顺序

1. 解除冰雪OpenCV编译阻断并修正示例独立部署，建立OpenCV构建验证分支。
2. 补回人员的地面位置来源和路号，验证正例能真正进入区域告警；同步确定参考点与多路计数语义。
3. 修正NV12转换和NCHW输入标记，建立颜色／几何对照样例，固定各模型RGB/BGR与letterbox锚点。
4. 明确限位一轮的进入、证据累计、终止与重开条件，补基本臂、失帧和时间戳场景。
5. 对齐参数校验、NMS、相机打包、影子输出和冰雪逐对象信息，更新客户头与实现的共同契约。
6. 补齐安装runtime策略、示例部署、格式／Doxygen目录和CI矩阵，再做真实SDK交叉与板端验收。

### 12.4 本报告的验证边界

`e60d3be` 已执行主机stub构建、测试、安装、接口调用及数值探针，含越界框、限位零阈值和构建树头传播检查；`807fd77` 仅追加CI／README核对与本地脚本模拟，详见[8.3](#83-固定提交的本次构建验证)；Python前轮记录见[8.4](#84-python工具测试与可复现环境)。未执行真实NPU／模型、相机、现场精度、长期运行、交叉编译、Windows打包或旧二进制混用验证。

### 12.5 核验依据与复现入口

| 依据 | 复核方法 |
| --- | --- |
| 固定源码 | `git -C /home/tronlong/lyp/code/edgevision show 807fd77:<路径>` |
| 本轮增量 | `git -C /home/tronlong/lyp/code/edgevision diff e60d3be 807fd77` |
| 模型身份 | 6.6的文件大小与SHA-256 |
| C++构建与错误 | `e60d3be`；8.3的选项、命令、测试数与错误位置 |
| 新版CI | `807fd77`；8.6的阶段、规则、打包流程与本地模拟 |
| 数值异常 | 8.3.5的输入、探针源码和实际输出 |
| 客户库调用 | 11.1的完整程序、11.7的CMake与运行命令 |
| Python前轮结果 | 8.4的原提交、依赖版本及测试命令 |

### 12.6 源码规模与核查覆盖

本次按目标提交 `git ls-files` 统计，不包含 `build/`、本地 `spec/` 或未跟踪交付物；行数含注释及空行，生成版本头不计入跟踪源码。

| 项目 | 数量 |
| --- | ---: |
| 跟踪文件 | 101 |
| `.cpp` / `.h` / `.c` / `.py` | 15 / 16 / 2 / 16 |
| Markdown / `.yaml` / `.yml` | 11 / 6 / 1 |
| `src/`＋`include/` 的 C++／头文件 | 9 个，2,951 行 |
| `modules/` 的 C++／头文件 | 13 个，3,316 行 |
| `tests/` 的 C++／头文件 | 5 个，436 行 |
| `examples/` 的 C/C++／头／Python | 18 个，5,782 行 |
| 入库模型 | 3 个 `.rknn`、1 个 `.onnx` |

已核查 CMake、全部现行公共头、RKNN 后端与共享解码、预处理、三组业务实现、日志、stub、四个 CTest、C++ 限位示例、Python 人员探针及标定工具。模型权重、SDK／驱动内部及客户需求原文未独立核验；需求差异依据当前头注释、仓库说明与实现判断。

### 12.7 相对旧基线的变化

`e3e86d9 → 8aabec8` 的架构重构共 **30个提交、233个变更文件、14,839行增加、26,747行删除**，主要变化如下。后续更新见12.8。

| 旧版设施 | 本提交状态／替代 |
| --- | --- |
| `VisionTask`、`TaskConfig`、`MachineContext` | 已删除；客户 Detector、各模块 Config、`WorkingCondition` |
| `ModelRegistry` 跨任务共享 | 已删除；每个 Detector 新建自己的 RKNN 上下文 |
| `IFunctionPlugin`、hooks、静态登记、整库保留 | 已删除；三个业务共享库直接链接 core |
| `mock/x86/onnx/rknn` 后端工厂 | 只保留 RKNN；主机使用 `third_party/rknn_stub` |
| `include/evs/status.h`、`with_module()` | `types.h`、`make_error()` |
| `frame.h/preprocess.h/detection_decoder.h` | 合并为 `infer_prepost.h` |
| homography、crane_pose、ground metrics | 已删除；当前人员距离与角度未恢复 |
| `evs::winch_ice`、`objects/valid` | `evs::winch_snow`；公开结果已无逐对象有效性 |
| `Logger` 默认桥、ring/sink、TaskDebug、取证与评测 | 已删除；保留 ALOG 回调与示例自有输出 |
| `tools/v4l2_detect`、共享内存、RGA、Qt 冰雪 demo | 当前跟踪树已删除 |
| 根 `configs/` 与通用配置解析 | 各 `modules/<库>/config/` 模板，由宿主读取 |

关键演进节点：`54ad8ec/4ad827b` 收敛 RKNN，`7d13ada/e1335eb/b1da4cf` 落地独立业务库并删除插件层，`290cc0e` 引入穿孔与示例，`b04c061` 增加版本化／安装／冒烟／CI，`31a2287/f760209` 清理旧基础设施，`d5fa9b8` 移动日志目录，`84762a3` 确定现行预后处理头名称，`8aabec8` 更新 README。

### 12.8 本轮增量核验

`e60d3be → 807fd77`：**3个提交、2个变更文件、80行增加、36行删除**。只修改README和CI，六张图、核心实现、接口和业务库接入仍适用。

| 提交 | 变化 | 影响 |
| --- | --- | --- |
| `f73007e` | README安装说明改为现行库、生成头、包导出与stub条件 | 安装清单与现行交付对齐 |
| `3afb7cc` | 改为shell runner、workflow去重、合并构建测试并保存安装树 | 保存安装树1周；MR规则存在漏跑风险 |
| `807fd77` | v前缀tag版本检查、打包、上传Generic Package并创建Release | 发布默认Debug／stub包；须匹配四段版本 |

此前 `c383395 → e60d3be` 的9个提交完成modules迁移、tool合入core、版本头生成和CMake包导出，本次未改变这些实现。人员距离、限位窗口、冰雪OpenCV编译等现存问题继续见第五章与12.1。
