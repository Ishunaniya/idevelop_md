# EdgeVision 仓库深度分析报告

**核验至 `refactor / cb5fd0627919617c0ea66d53c28faa02eca8dfd4`（2026-11-29）。** 源码仓库位于 `/home/tronlong/lyp/code/edgevision`，核验时本地与 GitLab `refactor` 一致。增量 `aa67258..cb5fd06` 含 1 个提交、19 个变更路径，覆盖高度限位与卷扬冰雪示例 ZIP、交叉编译配置和测试。参见[交付流程](#sub-8-9)、[构建实测](#sub-8-3)和[完整路径清单](#sub-11-12)。

业务实现分析基于 `aa67258`。该轮覆盖 MobileSAM 分割示例与 YAML、人员推理并发统计和竖屏四点标定交互。五个提交的范围见 [11.11](#sub-11-11)，业务 API 迁移及 SONAME 见 [9.1](#sub-9-1)。真实 RKNN 推理、板端相机、现场精度和持续性能仍待设备验收。

**阅读提示**：本报告用于源码维护、宿主接入和技术交接。先看一个人员框如何变成告警，再查模块实现、接口与验证边界。

**项目定位**：EdgeVision接收图像和起重机工况，返回人员、限位开关或卷扬冰雪的检测结果。相机采集、界面显示和实际执行报警由主控程序负责。

**当前功能状态（aa67258）**

| 功能 | 代码现在做了什么 | 还缺什么／有什么限制 |
| --- | --- | --- |
| 人员检测 | NearLoad 可选臂头独立模型；UnderLoad 支持自动 SAM、异步缓存、候选及面积输出；模板稳定性阈值为 0.88，提供独立分割示例和并发统计脚本 | 缓存有时效和刷新条件。阈值 0.88 的真实模型效果、核绑定效果及现场精度尚未验收 |
| 高度限位 | 角度窗口内取证，完成后锁存结果；穿孔阈值及模型颜色可配置 | 基本臂条件未落实；边界与复位条件见5.6；穿孔效果未现场验收 |
| 卷扬冰雪 | 非作业时定位卷扬、自动提取工作面并计量；最大有效对象比例参与连续三帧确认；支持模型RGB/BGR切换 | 工作面不可靠时未知，不退回整框；逐对象有效性未公开，真实精度／性能未验收 |

**业务库迁移。** 三组业务公共头各自定义图像、结果框、工况及模块号。人员、限位和冰雪的 SONAME 分别为 2、4、3，core 为 1。宿主须使用配套头库并重编。

| 你想了解什么 | 建议阅读顺序 |
| --- | --- |
| 先把项目看懂 | [7.1：人员框到告警](#sub-7-1) → [4.1：库之间的分工](#sub-4-1) → [1.4：术语](#sub-1-4) |
| 看三个功能的实现与缺口 | [5.5：人员](#sub-5-5)、[5.6：限位](#sub-5-6)、[5.7：冰雪](#sub-5-7) |
| 编写主控接入代码 | [8.8：业务库链接与部署](#sub-8-8) → [7.8.1：最小调用](#sub-7-8-1) → [第九章：输入输出约定](#sec-09) |
| 自己重跑验证 | [8.3：C++构建与测试](#sub-8-3)、[8.4：Python工具测试](#sub-8-4) |
| 排查接入或运行异常 | [第12章：按症状定位](#sec-12) → [11.1：已确认问题](#sub-11-1) |
| 生成客户示例 ZIP，判断是否具备交付条件 | [8.9：示例交付 ZIP](#sub-8-9)、[11.1：问题及影响](#sub-11-1) |
| 查代码证据、版本变化 | [1.3：文件覆盖](#sub-1-3)、[第13章：源码定位](#sec-13)、[11.12：本次增量](#sub-11-12)、[11.6：架构迁移](#sub-11-6) |

阅读时区分五种结论：**本次实测**来自本次执行；**源码确认**来自固定提交的实现；**推导风险**来自调用条件；**历史记录**适用于注明的版本；**未验证**表示未执行对应链路。源码相对路径以实际仓库根为准。本地源码链接打开工作树，固定版本使用 `git show` 复核。

## 文档目录

- [1. 仓库概述与核验范围](#sec-01)
  - [1.1 产品定位、固定版本与交付](#sub-1-1)
  - [1.2 核验层次](#sub-1-2)
  - [1.3 源文件覆盖索引](#sub-1-3)
  - [1.4 先理解这些术语](#sub-1-4)
  - [1.5 主控怎样调用它](#sub-1-5)
- [2. 支持平台与版本基线](#sec-02)
  - [2.1 平台与运行时矩阵](#sub-2-1)
  - [2.2 库与宿主的边界](#sub-2-2)
- [3. 文档与源码目录总览](#sec-03)
  - [3.1 文档入口与路径约定](#sub-3-1)
  - [3.2 源码结构与阅读顺序](#sub-3-2)
- [4. 核心架构设计](#sec-04)
  - [4.1 整体分层](#sub-4-1)
  - [4.2 可替换点与实际耦合](#sub-4-2)
  - [4.3 生命周期、所有权与并发](#sub-4-3)
  - [4.4 调用失败时怎样处理](#sub-4-4)
- [5. 核心模块深度分析](#sec-05)
  - [5.1 Preprocessor：把原图变成模型输入](#sub-5-1)
  - [5.2 RknnBackend：加载模型并执行推理](#sub-5-2)
  - [5.3 模型输出怎样变成检测框](#sub-5-3)
    - [5.3.1 三组业务使用的单输出解析](#sub-5-3-1)
    - [5.3.2 底层保留的通用兼容解析](#sub-5-3-2)
  - [5.4 检测框转换器：把行数据变成目标](#sub-5-4)
  - [5.5 人员检测库](#sub-5-5)
    - [5.5.1 多路输入、模型与输出](#sub-5-5-1)
    - [5.5.2 标定、倍率与任务坐标](#sub-5-5-2)
    - [5.5.3 区域告警与现存边界](#sub-5-5-3)
    - [5.5.4 可选多相机合并](#sub-5-5-4)
    - [5.5.5 载荷垂直足迹、MobileSAM与臂况修正](#sub-5-5-5)
  - [5.6 高度限位库](#sub-5-6)
    - [5.6.1 模型、观察结果与状态枚举](#sub-5-6-1)
    - [5.6.2 检测窗口](#sub-5-6-2)
    - [5.6.3 OpenCV 穿孔启发式](#sub-5-6-3)
  - [5.7 卷扬冰雪库](#sub-5-7)
    - [5.7.1 接口、初始化与颜色顺序](#sub-5-7-1)
    - [5.7.2 候选、业务对象与像素裁剪](#sub-5-7-2)
    - [5.7.3 自动工作面、面积与三帧告警](#sub-5-7-3)
  - [5.8 哪些配置可以动态修改](#sub-5-8)
- [6. 基础工具与资源管理](#sec-06)
  - [6.1 ALOG：只有宿主回调，没有旧 Logger 桥](#sub-6-1)
  - [6.2 C++场景示例](#sub-6-2)
  - [6.3 Python 人员 RKNN 探针](#sub-6-3)
  - [6.4 Python 标定、地面测量与相机工具](#sub-6-4)
  - [6.5 Windows 包装与文档生成](#sub-6-5)
  - [6.6 模型资产与元数据](#sub-6-6)
- [7. 关键数据流与典型场景](#sec-07)
  - [7.1 一个人员框怎样变成区域告警](#sub-7-1)
  - [7.2 客户初始化与配置装配](#sub-7-2)
  - [7.3 CPU 单帧检测主链](#sub-7-3)
  - [7.4 人员多路与告警链路](#sub-7-4)
  - [7.5 限位窗口与最终裁决](#sub-7-5)
  - [7.6 冰雪候选与计量分流](#sub-7-6)
  - [7.7 日志与时间](#sub-7-7)
  - [7.8 典型接入与验证场景](#sub-7-8)
    - [7.8.1 场景一：主机stub最小人员调用](#sub-7-8-1)
    - [7.8.2 场景二：接入真实人员模型](#sub-7-8-2)
    - [7.8.3 场景三：限位窗口接入](#sub-7-8-3)
    - [7.8.4 场景四：冰雪接入](#sub-7-8-4)
    - [7.8.5 场景五：现场标定和离线误差对照](#sub-7-8-5)
    - [7.8.6 场景六：新增业务与模型格式](#sub-7-8-6)
- [8. 编译构建与部署](#sec-08)
  - [8.1 目标、版本与链接](#sub-8-1)
  - [8.2 现行选项与依赖](#sub-8-2)
  - [8.3 固定提交的本次构建验证](#sub-8-3)
    - [8.3.1 历史：默认配置：构建与CTest 4/4](#sub-8-3-1)
    - [8.3.2 历史：日志内嵌与符号验证](#sub-8-3-2)
    - [8.3.3 历史：OpenCV：全量构建与CTest 5/5](#sub-8-3-3)
    - [8.3.4 历史：安装、动态依赖与外部调用](#sub-8-3-4)
    - [8.3.5 历史：示例编译与独立构建历史](#sub-8-3-5)
    - [8.3.6 历史：定向探针与历史边界](#sub-8-3-6)
  - [8.4 Python工具测试与可复现环境](#sub-8-4)
  - [8.5 交叉编译与板端部署](#sub-8-5)
  - [8.6 CI与风格检查的覆盖范围](#sub-8-6)
  - [8.7 历史测试与板端记录的使用限制](#sub-8-7)
  - [8.8 业务共享库的链接与部署](#sub-8-8)
  - [8.9 高度限位与卷扬冰雪示例交付 ZIP](#sub-8-9)
- [9. 接口契约与配置映射](#sec-09)
  - [9.1 客户头、类型与ABI迁移](#sub-9-1)
  - [9.2 图像、框与缓冲](#sub-9-2)
  - [9.3 工况、单位与同步](#sub-9-3)
  - [9.4 相机号：三种现行行为](#sub-9-4)
  - [9.5 返回值、结果与错误码](#sub-9-5)
  - [9.6 冰雪专用接口的数据契约](#sub-9-6)
  - [9.7 宿主接入ALOG回调](#sub-9-7)
- [10. 输入与数据可信边界](#sec-10)
  - [10.1 源码与模型的可审查性](#sub-10-1)
  - [10.2 输入与内存边界](#sub-10-2)
  - [10.3 告警可用性与未知值](#sub-10-3)
- [11. 源码问题与验证结论](#sec-11)
  - [11.1 已确认问题与影响](#sub-11-1)
  - [11.2 如何判断是否具备交付条件](#sub-11-2)
  - [11.3 建议实施顺序](#sub-11-3)
  - [11.4 本报告的验证边界](#sub-11-4)
  - [11.5 核验依据与复现入口](#sub-11-5)
  - [11.6 相对旧基线的变化](#sub-11-6)
  - [11.7 前轮增量核验（历史）](#sub-11-7)
  - [11.8 五个指定提交与分支差异核验（历史）](#sub-11-8)
  - [11.9 从 7d47290 到 6aaf99e 的变更](#sub-11-9)
  - [11.10 6aaf99e 的审计覆盖和验证深度](#sub-11-10)
  - [11.11 从 6aaf99e 到 aa67258 的变更](#sub-11-11)
  - [11.12 从 aa67258 到 cb5fd06 的变更](#sub-11-12)
- [12. 设备与宿主异常排查](#sec-12)
- [13. 源码定位索引](#sec-13)

<a id="一仓库概述"></a>
<a id="sec-01"></a>

## 1. 仓库概述与核验范围

<a id="11-产品定位与现行交付"></a>
<a id="sub-1-1"></a>

### 1.1 产品定位、固定版本与交付

源码根为 `/home/tronlong/lyp/code/edgevision`。业务实现基线为 `aa67258`，构建与交付增量核验至 `cb5fd06`。资料目录与源码仓库分开管理。

EdgeVision 是面向起重机安全检测的 C++17 算法库；客户检测调用同步返回，UnderLoad可在内部异步刷新载荷分割缓存。宿主负责采集图像、装配工况、读取 YAML、调度实例和执行报警联锁；业务库把输入图像变成客户结构中的检测结果。当前正式推理实现只有 RKNN，主机调试用同一后端链接桩运行时。[构建入口](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:25)

| 交付库／目标 | 功能号 | 公共入口 | 当前能力 |
| --- | --- | --- | --- |
| `person_detection` / `libperson_detection.so.2` | `0x0004/0x0005/0x0006` | `evs::person::{PersonNearLoadDetector,PersonUnderLoadDetector,PersonUnderBoomDetector}` | 人员YOLOX、地面定位与告警；UnderLoad可选MobileSAM足迹；臂头臂况修正及可选跨路合并 |
| `height_limit` / `libheight_limit.so.4` | `0x0007` | `evs::height_limit::HeightLimitDetector` | 单类 YOLOX、窗口状态机、可选 OpenCV 穿孔判定 |
| `winch_snow` / `libwinch_snow.so.3` | `0x0008` | `evs::winch_snow::WinchSnowDetector` | 卷扬定位＋自动工作面计量，相交框独立计量、最大有效比例与三帧告警 |
| `evs_core` / `libevs_core.so.1` | 底层无固定业务号 | `RknnBackend`、`Preprocessor`、`create_decoder()` | 模型加载、预处理、检测头解析、坐标逆映射及inferRaw多输入／原始float输出 |
| 内嵌ALOG（不单独交付） | 无 | core导出的 `alg_log_set_cb()` | PIC静态归档仅链接进core；宿主使用客户集成套件的alog.h |

三个业务库均为独立共享库，通过普通 C++ 符号直接调用，不再是旧登记插件。预处理和解码已合入core；core内部包含 `detection_rows.h` 与 `yolo_decode.h`，会做网格、DFL、筛选和 NMS，不能理解为只返回原始 SDK 张量。[核心实际编译单元](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:32)、[后端输出分流](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:561)

<a id="sub-1-2"></a>

### 1.2 核验层次

| 层次 | 核验内容 | 结论边界 |
| --- | --- | --- |
| 固定版本与增量 | `cb5fd06`，较 `aa67258` 有 1 个新提交、19 个变更路径 | 本轮范围见 11.12，前轮范围见 11.11 |
| 静态源码 | 公共头、核心处理、三组业务、标定／倍率、配置、日志及示例 | 说明实际路径与触发条件，不保证所有缺陷均已发现 |
| 当前主机构建与测试 | 无 OpenCV CTest 5/5，启用 OpenCV 和打包后 CTest 7/8，唯一失败为 `test_load_area`。11 个普通示例编译成功 | 主机使用 RKNN stub。限位与冰雪示例 ZIP 另以 RK3576 SDK 交叉构建和解包重编，见 8.3 |
| 独立探针 | aa67258 用合成输入验证分割 CLI、人员并发与失败后旧数据问题，用替身进程验证核掩码传递。0836b37 的人员预处理、NMS、时间戳及布局探针保留原记录 | 独立探针不计入 CTest |
| 历史证据 | Python、旧数值探针和CI模拟均标明原提交 | 不转写为当前硬件或最新接口验收 |
| 目标设备与现场 | 本次固定快照验证覆盖主机测试和交叉构建 | 真实模型、相机、现场精度和长期运行尚待板端验收，见 11.4 |

本轮复核 `aa67258..cb5fd06` 的构建与交付增量，业务实现和历史执行记录按原提交引用。

<a id="126-源码规模与核查覆盖"></a>
<a id="sub-1-3"></a>

### 1.3 源文件覆盖索引

下表按职责对应正文，通配符只匹配固定提交中的跟踪文件。当前同时包含load_area、臂况修正、冰雪示例、work_surface和Qt标定工具，增量与验证见8.3；“覆盖”表示说明职责、活动入口或关键限制，不等于逐行审计，也不表示模型权重和SDK内部可审查。

| 文件或文件组（相对源码根） | 处理范围 | 正文位置 |
| --- | --- | --- |
| `include/evs/types.h`（已合并原export.h） | 错误／结果／内部Target与符号导出 | 9.1、9.5、8.1 |
| `include/evs/infer_prepost.h`、`src/preprocess.cpp` | 底层Frame、预处理和坐标逆映射 | 5.1、7.3、9.2 |
| `include/evs/rknn_backend.h`、`src/backend/rknn/rknn_backend.cpp` | SDK生命周期、输入布局、检测解码及新增inferRaw原始张量通路 | 5.2、5.3 |
| `src/backend/rknn/detection_rows.h`、`src/backend/rknn/yolo_decode.h` | 显式单类YOLOX及通用检测头／NMS | 5.3 |
| `src/detection_decoder.cpp` | 行矩阵转Target，闭集decoder工厂 | 5.4 |
| `modules/person_detection/include/alg/person_detection.h`、`modules/person_detection/src/person_detection.cpp` | 三种任务入口、来源数组、节流、合并与告警 | 5.5、7.4、9.4 |
| `modules/person_detection/src/person_calibration.*`、`boom_condition.h` | JSON、单应、去畸变、镜像、最近倍率与臂况修正 | 5.5.2、5.5.5 |
| `modules/person_detection/src/load_area/*.{cpp,hpp}` | 标定、候选、轮廓、垂直足迹、MobileSAM及编排 | 5.5.5 |
| `modules/person_detection/src/load_area/third_party/json/nlohmann/json.hpp` | 内置JSON依赖；不将第三方24,765行计作自主算法审计 | 5.5.5、1.3 |
| `modules/height_limit/include/alg/height_limit.h`、`modules/height_limit/src/height_limit.cpp` | 窗口、周期、观察缓存、枚举及结果 | 5.6、7.5 |
| `modules/height_limit/src/height_limit_mount.*`、`modules/height_limit/src/height_limit_threading.*` | 重锤ROI与穿孔启发式；threading不指线程 | 5.6.3 |
| `modules/winch_snow/include/alg/winch_snow.h`、`modules/winch_snow/src/*` | 卷扬候选、业务对象、HSV与公开比例 | 5.7、7.6、9.6 |
| `third_party/alog/include/alg/alog.h`、`third_party/alog/src/alog.cpp` | 同步日志回调、所有权与并发边界 | 6.1、9.7 |
| `third_party/rknn_stub/include/rknn_api.h`、`third_party/rknn_stub/stub.c` | 最小SDK、普通零分输出及MobileSAM标记模拟，不执行真实模型 | 8.3.1 |
| `tests/*.cpp`、`tests/test_util.h` | 无OpenCV五个、OpenCV六个C++测试程序；OpenCV另含冰雪示例测试，冰雪有隔离脚本runtime | 8.3、11.1 |
| `examples/height_limit/*_demo/main.cpp`、`examples/height_limit/*_demo/demo_common.h` | 六种限位场景、配置适配、批量标注；重复头按内容对照 | 6.2、8.3.5 |
| `examples/person_detection/*_demo/main.cpp`、`examples/person_detection/*_demo/demo_common.h` | 三种人员场景与独立 MobileSAM 批量分割示例，输出 JSON 和图片 | 6.2、8.3 |
| `examples/person_detection/bench_concurrent.sh` | 人员示例串行、并发和单路拆分测量，支持设置 NPU 核掩码 | 6.2、11.11 |
| `examples/person_detection/under_load_demo/verify_board.sh` | 板端手动运行辅助，未实际执行；脚本会清理输出目录 | 6.2、11.8 |
| `examples/*/build.sh`、`examples/*/compat/*` | 交叉构建／复制部署与glibc兼容代码的限制 | 6.2、8.5 |
| `examples/person_detection_py/person_detect.py` | 独立单类RKNN推理与可选地面测量 | 6.3 |
| `examples/person_detection_py/code/calibration.py`、`examples/person_detection_py/code/ground_geometry.py` | 内参与地面几何、误差统计 | 6.4 |
| `examples/person_detection_py/code/*_app.py` | 相机、标定、地面及桌面窗口与资源生命周期 | 6.4 |
| `examples/person_detection_py/code/app_runtime.py`、`examples/person_detection_py/code/launch.py` | 可写数据目录、解释器与依赖启动入口 | 6.4、6.5 |
| `examples/person_detection_py/code/packaged_selftest.py`、`examples/person_detection_py/code/test_*.py`、`examples/person_detection_py/code/tools/*.py` | GUI／几何测试、Windows打包与包自检；非本轮板端证据 | 6.5、8.4 |
| `CMakeLists.txt`、`**/CMakeLists.txt`、`cmake/*` | 目标、安装包、版本生成、平台配置与检查入口 | 8.1～8.3、8.8 |
| `cmake/*Delivery*.cmake`、`cmake/delivery/`、`tests/test_delivery_packaging.py` | 示例 ZIP 构建、暂存、ELF 校验、解包重编和测试 | 8.3、8.9、11.12 |
| `modules/*/config/*.yaml`、`modules/person_detection/config/calibration/*`、`examples/person_detection_py/data/*.json` | 业务配置模板和标定格式；现场文件不能以样例替代 | 5.5.2、5.8、6.4 |
| `tools/distance_calibration_demo{,_portrait}/` | 两个独立 Qt/OpenCV/GStreamer 工程，含相机、内参、四点标定和测试。竖版另有独立启动与部署脚本 | 6.4、8.3 |
| `models/*`、`examples/person_detection_py/person.rknn`、根目录 `stub_model_*.rknn` | 7 份实际 RKNN（含 Python 副本）、1 份 ONNX、3 份 stub 文件 | 6.6、8.3.1 |
| README／CHANGELOG、`docs/`、Doxyfile、CI、格式配置及Python依赖／启动脚本 | 说明、依赖、文档生成和CI；历史记录按原版本解释 | 6.4～6.5、8.4、8.6 |

`cb5fd06` 有 **275 个跟踪路径**。相对 `aa67258` 的 19 个变更路径见 11.12。业务调用链及相关模块的覆盖范围以各节所列证据为准。第三方 JSON 的核查范围为包含关系与业务调用，二进制模型的核查范围为文件身份与可打印元数据。

<a id="12-先理解这些术语"></a>
<a id="sub-1-4"></a>

### 1.4 先理解这些术语

| 报告中的名称 | 含义 |
| --- | --- |
| 宿主／主控 | 调用算法库的程序，提供图像与工况，读取结果并执行报警 |
| 业务检测器 | 一个功能的检测器对象，保存模型、配置和必要的跨帧状态 |
| 预处理／letterbox | 将原图调整为模型需要的颜色和尺寸；letterbox保持比例、空余处填灰 |
| 推理／RKNN／NPU | 用模型计算检测结果；RKNN是这里使用的运行接口，NPU是板端的计算硬件 |
| 解码／后处理 | 把模型输出的数字还原为目标类别、分数和检测框 |
| NMS | 去掉高度重叠的重复框，通常优先保留分数较高的框 |
| HSV计量 | 用颜色的饱和度、亮度等特征挑选疑似冰雪像素，再计算面积比例 |
| stub／桩运行时 | 主机测试用的替代运行库，不执行真实模型，普通模型输出零分，MobileSAM标记生成合成掩膜 |
| 影子输入 | 给外部并行分析系统使用的目标列表；本项目各列表实际过滤程度不同，见第五章 |
| 地面映射 | 将图像中的目标位置换成真实地面上的米制位置，人员区域告警依赖它 |

<a id="13-主控怎样调用它"></a>
<a id="sub-1-5"></a>

### 1.5 主控怎样调用它

一次完整接入按以下顺序进行：

1. **创建检测器**：选择人员、限位或冰雪功能，创建相应的业务检测器。
2. **初始化一次**：填入模型与阈值配置，调用 `initialize()`；返回0后继续。
3. **逐帧检测**：提供有效图像和工况，调用 `detect()`；冰雪仅使用is_working字段决定跳帧。
4. **先判断调用是否成功，再读业务结果**：返回0后，分别看目标、测量值、最终判定和告警。调用成功并不等于识别到了目标，也不等于确认安全。
5. **结束时释放**：调用 `release()`。更换模型也先释放，再重新初始化。

同一检测器要持续复用并串行调用，限位窗口等状态才能跨帧保留。最小调用见[7.8.1](#sub-7-8-1)。

<a id="二支持平台"></a>
<a id="sec-02"></a>

## 2. 支持平台与版本基线

<a id="sub-2-1"></a>

### 2.1 平台与运行时矩阵

| 环境 | 源码／构建现状 | 本次验证 |
| --- | --- | --- |
| Linux x86_64＋vendored stub | 默认配置可构建 C++ 业务库与测试，不执行模型计算 | `cb5fd06` 无 OpenCV CTest 5/5，OpenCV 加打包 CTest 7/8（载荷失败），见 8.3 |
| Linux aarch64＋SDK 的 RKNN runtime | CMake 接受 SDK 头、库及交叉工具链。模型与目标板须单独核对 | `cb5fd06` 生成限位及冰雪 ZIP，解包后重编 7 个示例。`aa67258` 的竖屏工具与人员示例交叉编译见 8.3 历史记录 |
| Windows C++ | 有 MSVC UTF-8 配置，仍围绕共享库和 RKNN | 未构建；新增自动导出配置但作用域存在问题，未确认可交付 |
| Python Windows 桌面工具 | Tk/OpenCV 标定、相机、地面测量及 PyInstaller 脚本 | 原提交 Linux 虚拟显示 74 项。6aaf99e 的 16 个 Python 文件通过 AST 解析，本机缺 cv2、NumPy 和 Tk，未执行 GUI 动态测试 |
| Python RKNN 探针 | 动态加载 `librknnrt`，直接执行单类 YOLOX | 未运行 NPU／相机 |
| ONNX、QNN、旧 mock | 当前无相应 C++ 产品实现 | 不适用；入库 ONNX 不等于有执行入口 |

顶层core和业务库均显式 `SHARED`，日志固定静态嵌入core，不提供全静态产品。`EVS_ALOG_STATIC` 已删除；旧 `EVS_BACKEND`、`EVS_BUILD_SHARED`、`EVS_BUILD_TOOLS`、`EVS_WITH_GSTREAMER` 等开关也不再控制现行构建。[顶层目标](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:38)、[业务目标](/home/tronlong/lyp/code/edgevision/modules/person_detection/CMakeLists.txt:39)

<a id="sub-2-2"></a>

### 2.2 库与宿主的边界

客户入口仅接受紧凑 RGB24／灰度，不直接采集 `/dev/video*`，不接收相机流地址，也不执行主控报文解析。NV12/BGR、stride、DMA 等只在底层 `Frame/Preprocessor` 中可见，不能原样传给 `ImageData`。宿主需要做格式整备、图像时间戳管理、相机身份关联以及工况与图像的同步。

当前UnderLoad默认使用后台线程刷新载荷分割，通过detect返回缓存与状态字段；不是回调式结果API。其余检测主链同步执行。无动态插件管理或网络服务。`height_limit_threading` 中的 threading 指穿绳／穿孔判定，不是多线程执行框架。[人员图像结构](/home/tronlong/lyp/code/edgevision/modules/person_detection/include/alg/person_detection.h:55)、[冰雪图像结构](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:37)、[限位图像结构](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:47)、[穿孔类型](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.h:12)

<a id="三目录结构总览"></a>
<a id="sec-03"></a>

## 3. 文档与源码目录总览

<a id="sub-3-1"></a>

### 3.1 文档入口与路径约定

本报告面向固定版本的源码理解与接入；源码仓库中的 `docs/person_detection.md`、`docs/height_limit.md`、`docs/winch_snow.md` 是配套说明，接口和分支行为仍以对应公共头及实现为准。资料目录README、AGENTS及旧专题可能停留在旧架构，不作为本提交接口依据。构建与部署见第8章，问题见第11章，按症状定位见第12章。

<a id="sub-3-2"></a>

### 3.2 源码结构与阅读顺序

以下是固定提交 `aa67258` 的源码导航树，按阅读需要展开。构建目录、本地交付目录及生成版本头不属于跟踪源码。模型按实际存放位置标注。

```text
edgevision/
├── CMakeLists.txt                  core、SDK选择、模块／示例装配、安装与测试
├── README.md
├── CHANGELOG.md
├── .clang-format
├── .gitignore
├── .gitlab-ci.yml
├── Doxyfile
├── include/evs/
│   ├── types.h                     EVS_API、错误／结果枚举、相机打包、内部Target
│   ├── infer_prepost.h             Frame、Preprocessor、PreprocessMap、行decoder
│   └── rknn_backend.h              公开RKNN后端；core版本头由构建生成
├── src/
│   ├── preprocess.cpp             颜色转换、缩放／letterbox、坐标逆映射
│   ├── detection_decoder.cpp      检测行转Target及decoder工厂
│   └── backend/rknn/
│       ├── rknn_backend.cpp        模型加载、推理及SDK资源管理
│       ├── detection_rows.h        显式单张量格式校验与解码；业务用单类YOLOX
│       └── yolo_decode.h           底层通用80类兼容解码；非当前业务选择入口
├── modules/
│   ├── CMakeLists.txt              装配三组业务库
│   ├── README.md
│   ├── person_detection/
│   │   ├── CMakeLists.txt          libperson_detection及生成版本头
│   │   ├── include/alg/person_detection.h
│   │   ├── src/
│   │   │   ├── person_detection.cpp
│   │   │   ├── person_calibration.cpp
│   │   │   ├── person_calibration.h
│   │   │   ├── boom_condition.h       臂况闭式修正
│   │   │   └── load_area/            标定、候选、几何、分割、MobileSAM、JSON依赖
│   │   └── config/                三种人员任务YAML及calibration/标定样例
│   ├── height_limit/
│   │   ├── CMakeLists.txt          libheight_limit及生成版本头
│   │   ├── include/alg/height_limit.h
│   │   ├── src/                   height_limit.cpp、mount及threading的cpp／h
│   │   └── config/height_limit.yaml
│   └── winch_snow/
│       ├── CMakeLists.txt          libwinch_snow及生成版本头
│       ├── include/alg/winch_snow.h
│       ├── src/
│       │   ├── winch_snow.cpp      四API、候选／NMS与三帧确认
│       │   ├── snow_measurement.cpp
│       │   ├── snow_measurement.h
│       │   ├── work_surface.cpp
│       │   └── work_surface.h
│       └── config/winch_snow.yaml
├── third_party/
│   ├── alog/                      CMake、include/alg/alog.h、src/alog.cpp
│   │                              PIC静态日志回调，仅内嵌core
│   └── rknn_stub/                 CMake、include/rknn_api.h、stub.c
│                                  普通零分／SAM合成runtime；不运行真实模型
├── tests/
│   ├── CMakeLists.txt
│   ├── test_types.cpp
│   ├── test_height_limit.cpp
│   ├── test_person_detection.cpp
│   ├── test_person_calibration.cpp OpenCV时启用
│   ├── test_winch_snow.cpp         普通及隔离脚本runtime、合成图／时序回归
│   ├── test_load_area.cpp          几何、SAM及臂况修正
│   └── test_util.h
├── examples/
│   ├── README.md
│   ├── height_limit/              CMake、README、build.sh、compat/
│   │                              basic／batch／angle／interval／count／still_demo
│   ├── person_detection/          CMake、README、build.sh、compat/
│   │                              near_load／under_load／under_boom_demo
│   │                              segment_batch_demo、bench_concurrent.sh
│   ├── winch_snow/                图片／序列示例与CLI／构建回归
│   └── person_detection_py/       person_detect.py、person.rknn、person_images/
│                                  code/标定／地面GUI及测试工具、data/标定样例
├── models/
│   ├── README.md
│   ├── limit_switch_v1.rknn
│   ├── person_detection_v1.rknn
│   ├── person_near_load_boom_v1.rknn   臂头独立模型
│   ├── winch_model_v1.rknn
│   ├── mobilesam_encoder_rk3588_fp16_v1.rknn
│   ├── mobilesam_decoder_rk3588_fp16_v1.rknn
│   └── yolov5s_v1.onnx
├── stub_model_height_limit.rknn    根目录3个4字节stub占位文件，不是真实模型
├── stub_model_person.rknn
├── stub_model_winch_snow.rknn
├── tools/distance_calibration_demo/          独立 Qt 标定工具
├── tools/distance_calibration_demo_portrait/  竖屏标定工具
├── docs/                          三组业务API说明及groups.dox
└── cmake/                         包导出／打包、版本模板、工具链与平台／警告／格式检查
```


阅读次序建议：先看对应 `modules/*/include/alg/*.h`，沿同名 `.cpp` 进入模型调用，再按需要读 `rknn_backend.cpp` 的检测收行、通用检测解码和新增原始张量三条通路。只读 README 容易遗漏 core 内部后处理、客户相机字段和阈值校验的实际差异。

版本头由 `cmake/version.h.in` 生成到构建目录并安装；源码目录不再保存四份版本头。`src/` 下预处理与decoder已拍平，`modules/` 保存三组功能和各自独立的客户结构。

<a id="四核心架构设计"></a>
<a id="sec-04"></a>

## 4. 核心架构设计

<a id="sub-4-1"></a>

### 4.1 整体分层

```mermaid
flowchart TD
    HOST["主控：采集图像、同步工况、执行报警"]
    subgraph BUSINESS["业务共享库：按功能选择"]
        PERSON["person_detection<br/>三个人员检测器、标定、可选合并、区域策略"]
        HEIGHT["height_limit<br/>重锤安装判断、检测窗口"]
        SNOW["winch_snow<br/>作业跳帧、卷扬候选、HSV面积判断"]
    end
    subgraph COMMON["公共处理库"]
        CORE["evs_core<br/>预处理、推理、行解码、坐标逆映射、内嵌ALOG"]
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
    PERSON -. "标定／载荷轮廓与读图" .-> CALIB["OpenCV：core、imgproc、calib3d、imgcodecs"]
    JSON["各相机／倍率标定JSON"] --> PERSON
    BUSINESS -. "日志" .-> LOG["ALOG → 主控日志回调"]
    CORE -. "日志" .-> LOG
```

图中实线为处理调用，虚线为辅助能力。三个业务库直接导出C++类，没有旧插件注册、自动发现或 `dlopen` 管理器；宿主按[8.8](#sub-8-8)链接所需业务库。ELF依赖与日志内嵌方式见[8.1](#sub-8-1)。

业务对象自行持有backend、预处理器、decoder、配置和跨帧状态。人员三个类共用PersonEngine实现，各实例的模型和计数独立；NearLoad可为臂头另建流水线。UnderLoad启用SAM时另持有encoder／decoder两个RKNN上下文，默认后台刷新缓存，不共享跨实例模型缓存。`shared_ptr<RknnBackend>` 是持有方式，不再对应进程级模型缓存。[人员引擎](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp)

<a id="sub-4-2"></a>

### 4.2 可替换点与实际耦合

模型路径和输入尺寸可由客户结构设置；core 提供显式格式 API及 `IDetectionDecoder`。但是产品 Detector 的格式选择固定在实现中：三组业务的目标检测均固定单类YOLOX；UnderLoad另有MobileSAM分割通路，人员已不再走通用80类通路。配置中没有 backend、decoder 或 mapper 名称，不能靠 YAML 换成其它解码器。

`create_decoder()` 已是闭集分支，不使用注册表。新增功能可建立新的业务库复用 core；新增模型输出通常要同时检查 SDK 形状、收行逻辑、业务类别数与预处理锚点。[工厂闭集](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:325)

<a id="sub-4-3"></a>

### 4.3 生命周期、所有权与并发

五个业务检测类使用 PIMPL、禁用拷贝与移动。成功初始化后再次 `initialize()` 返回 0 并忽略新配置；替换模型须 `release()` 后重新初始化。人员检测模型与冰雪等路径使用局部backend及回滚对象，成功warmup要求实际推理成功；不能据此认定三组初始化所有阶段都完整回滚。UnderLoad的LoadAreaEngine在逐份标定加载后再读调试掩膜／SAM，后续失败可暂存已加载标定；外层在该失败路径直接返回，直到下次initialize、release或析构才清理，见8.3补充探针。这不表示初始化成功，也不是已证明不可回收的永久泄漏。

`detect()` 同步返回；UnderLoad启用异步时会复制臂头图像交给后台线程。人员推理、限位和冰雪的RGB 借用原图，灰度在每次调用的局部 vector 中扩展为 RGB；预处理和后处理还会分配局部缓冲，旧版跨帧复用灰度缓冲的描述不再适用。输入有效期覆盖整个调用，异步任务保留自身图像副本；结果 vector 由调用者持有。

同一实例的初始化、检测、热更新和释放必须串行。客户入口没有整体并发保护；UnderLoad内部worker／缓存有互斥和条件变量，不能据此并发调用同一检测器（load_area的warn_once另有日志去重锁）；`loaded_` 的 atomic 只保护一个状态位，不保护 SDK 上下文与容器。不同实例各有上下文，真实 SDK 多上下文并发吞吐与驱动约束仍需板测。[后端并发契约](/home/tronlong/lyp/code/edgevision/include/evs/rknn_backend.h:50)、[客户灰度转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:759)

<a id="sub-4-4"></a>

### 4.4 调用失败时怎样处理

人员三个前台detect在engine成功后才赋新结果，限位在前置校验后才重置；未初始化、坏图或早期推理失败可能保留旧结果，后段分配失败可能留下部分本帧结果。前台bad_alloc转模块MemoryAllocation，其它捕获std::exception转PostprocessFailed，不代表所有执行路径都捕获异常。UnderLoad后台loop没有catch，异常逸出线程入口可终止进程，详见5.5.5。

冰雪普通错误及捕获标准异常统一清结果与三帧计数；6139472错误残留只是历史行为。UnderLoad运行时载荷失败通常回退2m圆，异步模式可保留未超龄旧成功多边形并标STALE；这与整次人员失败不同。非法配置、坏标定或模型初始化失败仍报错，不能泛称都降级成功。宿主始终先检查返回码，再判定结果来源、有效性及缓存状态。

<a id="五核心模块深度解析"></a>
<a id="sec-05"></a>

## 5. 核心模块深度分析

<a id="sub-5-1"></a>

### 5.1 Preprocessor：把原图变成模型输入

公共配置包含输入宽高、目标 RGB/BGR、letterbox 和 `letterbox_top_left`。`configure()` 仅检查输入宽高为正；CPU 输出紧密 uint8 NHWC，字节数为模型宽×高×3，灰边 114，不依赖 OpenCV/RGA。

处理先将原图转紧密三通道缓冲，再做 6 位定点双线性缩放。letterbox 采用最小缩放比，缩放尺寸四舍五入，默认居中；左上锚点将 pad 置 0。三类业务中，人员为BGR、左上锚定，限位为input_bgr可选RGB/BGR、左上锚定，冰雪同样可选RGB/BGR且居中；客户入口仍统一是RGB／灰度，人员内部负责转BGR。不能把BGR字节直接当RGB输入，也不能复用同一组pad假设。[缩放与填充](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:177)、[限位锚点](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:619)

`map_target_to_original()` 对中心减 pad、除 scale，并对宽高作相应缩放，最终除以原图尺寸。它不裁框、不检查 scale 是否为零／有限；调用者应保证 map 与实际输入一致，业务再将框转成可用像素坐标。[逆映射](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:298)

**源码确认仍存在的预处理问题（数值探针均属注明提交的历史记录，本轮未重跑）：**

- NV12 查表把 U、V 的贡献各完整算了一遍，再叠加两表，R 多了 U 项、B 多了 V 项，G 的权重也错误。2×2、所有 Y=100、U=255、V=128 的实际输出为 `(255,0,255)`；OpenCV 4.6 `COLOR_YUV2RGB_NV12` 为 `(98,48,255)`。中性 U/V 不容易暴露问题；RGB/灰度客户入口不经过此转色函数。[建表](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:30)、[叠加](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:83)
- 采样要求第二邻点也落在原图内。1:1输入最后一行／列因邻点越界被填114；放大时左上边缘也可能变灰，宽或高为1可能整图变灰。0836b37历史64×32→640×640定向探针首像素为114，而内部样本颜色正确；左上锚定不等于与OpenCV边缘逐像素一致。这是源码边界行为，不能把相同尺寸理解为字节恒等变换。[邻点判断](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:206)
- 底层 `run()` 未充分校验 stride、NV12 奇数尺寸、枚举或缓冲长度。`Frame` 无长度字段，宿主须保证真实布局；客户 `ImageData` 自有更严格的尺寸／通道检查，但仍无法验证指针后可读字节数。[输入检查](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:143)

<a id="sub-5-2"></a>

### 5.2 RknnBackend：加载模型并执行推理

`load()` 读取整个非空模型文件并创建上下文，先查询 I/O 数量和输入 0 属性，再尝试查询各输出供日志。输出属性查询失败会跳过该条日志。专用 `validateDetectionModel()` 才把输出属性查询失败、输出形状或元素数不符视为错误。它确认实际尺寸、三通道、单输出，未要求输入张量数等于 1。检测调用只提交输入 0；另有 `inferRaw()` 支持多输入。[模型加载](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:158)、[专用校验](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:293)

| 环节 | 实际行为 |
| --- | --- |
| 空模型路径 | `InvalidParameter (0x1001)` |
| 文件不可读／空文件 | `StorageRead (0x6001)`，不是统一 `ModelLoadFailed` |
| `rknn_init` 失败／上下文为 0，或 I/O **数量**查询失败／输入数为 0 | `ModelLoadFailed (0x2002)` |
| 输入 0 属性查询失败，输入维度、batch 或布局非法，或专用检测输出不符合契约 | `ModelInvalidFormat (0x2003)` |
| 输入 vector 为空／短于 `in_w * in_h * in_c` 个输入字节 | `NullPointer`／`InvalidImageSize` |
| SDK 设置输入、运行、取输出失败 | `InferFailed (0x3001)` |

`init_timeout_s` 为预留参数。核配置使用 `load(..., core_mask)`，非负参数优先，负值才取 `EVS_NPU_CORE_MASK`。结果为 0 时使用运行时默认，正值调用 `rknn_set_core_mask()`，当前未处理其返回值。人员从初始化时的 `DetectConfig` 传值，限位和冰雪走默认参数。

FLOAT32 输入将 uint8 乘 `EVS_RKNN_INPUT_SCALE`（默认 1.0）转为 float；其它输入统一按 UINT8 提交给 SDK，`pass_through=0`，由 runtime 处理转换。输出 `want_float=1`，量化反量化由 SDK 完成；当前代码没有显式审核输出类型／zero-point／scale，因此不能宣称做过完整量化契约校验。[输入设置](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:506)

输入实现只拒绝 `input.size()<need`，允许额外尾字节；UINT8 提交整个向量长度，FLOAT32 只转换前 need 个字节。通用 `infer()` 将 `ri.fmt` 设为模型格式，却未把公开约定的 NHWC 数据重排；NCHW模型在直接调用通用infer时存在被错误解释的风险。专用 `inferDetectionRows()` 固定提交NHWC，当前三组业务均走该专用通路，避免这一处标记冲突。[布局分支](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:499)

成功取得 SDK 输出后，`OutputGuard` 保证异常／失败也归还输出，公开 vector 保存解码后数据。`last_run_us` 从 `rknn_run` 前计到取输出、查询和解码结束，**不是纯 NPU run 时间**，也不包含业务外部的预处理／HSV／穿孔。失败可能保留旧耗时。[计时与归还](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:534)

直接使用底层 API 时还须注意：`load()` 没有先释放既有上下文；重复 load 可能覆盖旧 ctx。`release()` 销毁 ctx 并清模型，但没有清输入宽高和耗时，`input_shape()` 只看旧宽度，释放后仍可能返回旧尺寸；业务封装通过销毁整个 backend 规避部分残留。[释放／形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:633)

**原始张量通路**：inferRaw接受与模型输入数量一致的RknnInput数组，逐项检查指针／字节数，按调用者的float32标记和RknnInputLayout提交、固定pass_through=0；输出want_float=1并复制到RknnRawOutput，保存data及shape，SDK输出由guard释放。它不做YOLO解码或业务NMS。MobileSAM先编码RGB，再将embedding及点坐标／标签送入五输入decoder。原来的infer/inferDetectionRows仍为检测路径，不能把多输入支持套到它们。详见`include/evs/rknn_backend.h`和`src/backend/rknn/rknn_backend.cpp`的inferRaw实现；当前定位见第13章。

<a id="sub-5-3"></a>

### 5.3 模型输出怎样变成检测框

后端仍提供两种解析方式，但当前三组业务检测器均已选择严格的单类YOLOX通路。底层保留的通用兼容接口需要单独区分。

| 使用者 | 调用 | 模型输出的处理方式 |
| --- | --- | --- |
| 人员、限位、冰雪 | `inferDetectionRows(...,"yolox",1,...)`＋独立YoloXDecoder | 严格检查单输出／单类YOLOX张量，收成每行5个float的归一化框与分数 |
| UnderLoad的MobileSAM分割支路 | `inferRaw()` | encoder单输入、decoder五输入；返回SDK浮点张量与shape，由分割模块后处理，不经过YOLOX收行 |
| 直接使用底层RknnBackend的调用方 | `infer()` | 保留通用检测头兼容与84列输出；当前业务检测器不经过此接口 |

人员初始化创建decoder，预热及逐帧检测均改用Rows。warmup=false时模型格式验证仍可能延后到首帧；warmup=true的Rows错误统一映为ModelLoadFailed。仅initialize成功不能代替实际推理验证。[人员初始化](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp)、[实际推理](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp)

<a id="sub-5-3-1"></a>

#### 5.3.1 三组业务使用的单输出解析

这是当前人员、限位和冰雪共用的通路。它先验证实际输入尺寸、三通道、一个输出、类别数 1～4096，再按固定格式收行。头注释称“不含 80 类”，实现并未排除 80；模型能力应按代码条件判断。[验证入口](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:293)

| 格式 | 原始矩阵形状 | 解析结果／限制 |
| --- | --- | --- |
| `flat6` | `[R,6]` 或 `[1,R,6]` | `[class,conf,cx,cy,w,h]`；类别整数且合法、有限置信度钳到0～1、全部有限 |
| `yolov8` | `[R,4+C]`／`[1,R,4+C]`，也支持通道前置转置 | 像素中心与宽高除输入尺寸，有限概率钳到0～1 |
| `yolox` | `[R,5+C]` 或 `[1,R,5+C]` | 输入边长可被32整除，R精确匹配stride8/16/32网格总数 |

R 范围 1～100000，元素数与矩阵严格相符。YOLOX 采用 `(raw+grid)*stride` 与 `exp(raw)*stride`，分数为clamp(objectness,0,1)×clamp(class,0,1)，tw/th先钳到[-20,20]再exp；仍假设分数已sigmoid；该通路不读取 `EVS_YOLOX_SIGMOID`。零分仍保留合法几何；零分且几何无法表达时保留空行，正分几何异常则整帧失败。[形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:39)、[数值解析](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:108)

此通路不做 NMS、Top-K 或业务阈值过滤，不接受任意 YOLOX 网格、v8 split 多输出或 v11 多头。三组业务检测器均不会自动获得通用helper的所有输出头兼容能力；人员自己的分数下限和NMS在业务层执行。

<a id="sub-5-3-2"></a>

#### 5.3.2 底层保留的通用兼容解析

底层 `infer()` 交给 `yolo::decode_heads()` 尝试识别 YOLOv11 DFL 分离头、YOLOv8 split/fused、YOLOX packed／多尺度、YOLOv5 三锚头。人员已退出这条通路；这里仍统一输出每行84个float：`cx,cy,w,h,s0...s79`，只有胜出类别得分非零。[分派](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h)

融合v8会尝试通道主序和锚主序，按通道内的概率命中选分数通道，保留解出框更多的布局；它不是仅按维度读取固定的前4列。负分值经sigmoid，>1不作概率；多块融合输出循环解码会覆盖前块候选，最终只保留最后一块匹配张量的结果。[融合v8实现](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:729)

内部包含固定候选阈值 0.05、NMS 前 Top3000、通常 IoU0.45／YOLOX0.5 等处理；很多几何依赖 640 输入常量。v8 部分布局可识别较少类数并扩成84列，但这不是客户人员接口对任意模型／尺寸的承诺。**这些阈值／Top3000／NMS属于底层通用接口，不再决定当前人员影子列表；人员的0.05下限和业务NMS见5.5.1。**[常量与NMS](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:36)

`decode_heads()`现返回是否识别头；通用infer没有匹配检测头时返回ModelInvalidFormat(0x2003)，已识别但无目标仍可成功空结果。此修复不能保证所有兼容形状都正确解释；不是完整语义校验。开启 `EVS_RKNN_DEBUG` 时直接读前六个 float，未检查输出是否足够短，异常输出存在额外调试越界风险。[通用返回](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:601)

| 环境变量 | 实际作用与时机 |
| --- | --- |
| `EVS_RKNN_HEAD_MODE`／`EVS_YOLO_HEAD_MODE` | load时前者优先，默认3(Auto)；0原始logits、1目标／类别已激活、2完整Detect已融合 |
| `EVS_YOLO11_SIGMOID` | 通用v11默认已激活；值为1时再做sigmoid，首次调用静态缓存 |
| `EVS_YOLOX_SIGMOID` | 通用YOLOX在Auto时读取；Raw强制激活，ClsAct／AllAct不再激活 |
| `EVS_RKNN_DEBUG`／`EVS_YOLO_DUMP` | 环境中存在即输出张量／候选诊断，不按字符串0自动关闭 |

v5在Auto模式还会读取并缓存 `EVS_YOLO_HEAD_MODE`，不能仅由load时的头模式值推断最终激活方式。这些通用兼容选项不能改变专用Rows对有限概率钳到0～1的处理。环境变量是进程级设置，部分首次读取后缓存，不是客户Detector的逐帧热更新配置。[头模式读取](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:224)、[v11激活](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:372)

<a id="sub-5-4"></a>

### 5.4 检测框转换器：把行数据变成目标

`create_decoder()` 接受空串／flat6、yolov8、yolo11、yolo11_raw、yolo11_decoup、yolox；未知返回空。`yolo11/yolox` 进入行decoder时已是行矩阵，不能直接将 SDK 原始 DFL 或 YOLOX raw 当作这种行输入。

`404750f` 已将YOLOX拆为独立 `YoloXDecoder`，`format()` 返回yolox；yolo11及其两个别名仍创建 `YoloV11Decoder`。两者消费相同的后端归一化行，输入宽高仅保存，网格／指数和objectness处理仍在后端。拆类没有新增原始检测头支持。[独立YOLOX类](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:198)

flat6 仅做长度与阈值判断，不按 person 类过滤；原 `decode_person()` 已更名为 `decode_flat6()`，不保留旧符号别名。v8/v11/x 按 `4+num_classes` 分行、argmax、类别与阈值过滤，阈值相等保留，不做 NMS。直接调用decoder 的数值校验弱于专用 RKNN 收行通路。[flat6](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:32)、[行 decoder](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:84)

<a id="sub-5-5"></a>

### 5.5 人员检测库

人员链路已接通“检测框→各相机地面坐标→任务参考点→区域规则”。未配置标定时仍可出框，但位置未知，不参与区域报警；配置标定需要OpenCV。

<a id="sub-5-5-1"></a>

#### 5.5.1 多路输入、模型与输出

NearLoad仍接收臂头、左右长焦3路，UnderLoad接收同样3个图像但臂头只供载荷识别，UnderBoom接收左右2路。三个类均使用单类YOLOX、内部BGR、左上letterbox；NearLoad新增可选boom_model_config：Model_path为空时三路串行复用同一个模型流水线；非空时臂头持有第二套独立backend/decoder/preprocessor，左右长焦仍串行共用主流水线，两个模型分别按自己的尺寸及warmup设置初始化。它们不并行执行人员推理，也不共享跨实例模型缓存。证据：person_detection.cpp:1179、1193、1261、1331、1487、1612；person_detection.h:231。

其余人员候选规则未变：固定0.05下限后逐路业务NMS，再分shadow与display；shadow无地面映射且不是原始全候选；display继续用confidence及地面标定。NMS最坏平方比较、无Top-K，IoU未最终限幅。两模型共用DetectConfig和同一连续帧状态，公开inference_time_ms仅累计本次各路人员backend的last_run_us并整除1000，不含预处理、业务NMS、SAM、CPU足迹、异步图像及结果复制。证据：person_detection.cpp:96、1504、1511、1562。


`PersonNearLoadDetector` 接收臂头、左长焦、右长焦3路；`PersonUnderLoadDetector` 也接收这3个图像参数，臂头用于载荷分割和足迹计算，不进入人员YOLOX推理。`PersonUnderBoomDetector` 接收左右2路。空data人员推理路跳过，全部人员推理路为空报错（UnderLoad即左右长焦均空，臂头非空也不能代替）；任一实际执行路非法或推理失败，整次返回错误且可能保留旧公开结果。各路串行使用角色绑定的后端，NearLoad臂头可独立，固定单类YOLOX；按模型实际输入尺寸执行Rows解析，再由YoloXDecoder取类0。[执行入口](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1374)

客户图像仍为紧凑RGB24／灰度；内部目标格式改成BGR，letterbox贴左上、其余填114。单类模型、颜色和锚点与Python方向对齐，但CPU定点插值、边缘和后处理顺序仍不相同，不能据此认定真实输出已经一致。[预处理配置](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp)

| 分流步骤 | 当前行为 |
| --- | --- |
| 固定影子下限 | objectness×class分数≥0.05才进入all_persons；恰好0.05保留，零分／更低分丢弃 |
| 逐路业务NMS | 原模型坐标、映回原图前，按置信度降序贪心保留；IoU>cfg.nms_threshold则抑制，不跨相机NMS |
| shadow_input | NMS后的候选映回原图并转像素框；不再按业务confidence筛选、不做地面映射，距离／角度保持-1 |
| display_objects | 在同一批NMS后候选上再检查业务confidence，然后定位及可选跨路地面点合并 |

因此影子不是全候选，且会随nms_threshold变化；confidence即使降到0.05以下，也不能恢复先前被固定下限或NMS剔除的框。NMS阈值在使用处钳到[0,1]，NaN及负值按0，但updateConfig仍直接接受并保存非法值。IoU未做最终限幅，本机相同0.2宽高框曾算出1.000000238，阈值1时也可能抑制同框。此实现没有旧通用helper的Top3000，候选多时最坏平方比较，未测真实模型开销。[NMS实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:92)、[列表分流](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1510)

`result_code`只表示展示列表非空，耗时为各路backend计时之和整除1000；新业务NMS不在这个耗时字段内。NearLoad／UnderBoom的video_channel非空需有3／2项；UnderLoad支持[boom,left,right]三项并删除首项传给人员引擎，也兼容[left,right]两项，按角色映射到展示／影子平行数组；只校验长度，未校验数值范围或重复。未配置时来源数组为空，标量camera_channel仍为0xFFFFFFFF。

detect_period_ms默认0，每次推理；大于0时按非空路时间戳的低32位最大值节流。虽然公开timestamp_ms已变int64_t，内部仍显式截成uint32_t，不能等同于取完整64位最大值。未到周期人员列表／报警为空，不推进／清零人员连续计数；UnderLoad异步仍可提交任务并发布载荷缓存；周期检查早于逐路尺寸校验。[节流](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1417)

<a id="sub-5-5-2"></a>

#### 5.5.2 标定、倍率与任务坐标

`CalibrationConfig` 保存左右长焦JSON路径，以及near-load／under-load使用的 `boom_zoom_calibrations[{zoom_ratio,path}]`。适用路径全空则关闭定位；左右路径必须成对，臂头可独立配置。文件在initialize时加载，更换标定须释放重建；under-load由独立LoadAreaEngine使用臂头列表，under-boom不使用。[加载与倍率选择](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:611)

| 环节 | 当前实现与接入要求 |
| --- | --- |
| JSON格式 | `kind=four_point_ground`、format_version按整数解释为1、正整数image_size、各4个有限且不退化的image_points/world_points_m；世界坐标已是米，另乘可选正值world_scale |
| 内参与镜像 | 可选opencv_pinhole的K与畸变；有camera块就去畸变并由对应点重算单应，无camera则直接单应。输入点按image_horizontal_flip（优先）或camera.input_horizontal_flip镜像；标定点方向必须匹配 |
| 图像尺寸 | 宽高比相对误差≤1%时缩放到标定尺寸；比例不符、地平线／背面投影或非有限结果返回未知位置。四点区域外仍允许外推，没有公开外推标记 |
| 臂头倍率 | 用WorkingCondition.zoom_ratio选择最近标定倍率；未知／非正／非有限时臂头定位无效。倍率排序后等距取较小项，不插值，超范围仍取最近项；代码未强制1～30范围 |
| 取点 | 臂头取输出像素框中心，左右长焦取框底边中点；左上越界框转换缺陷也会影响定位取点，见9.2 |
| 参考点 | 标定须统一到车体坐标（大臂根部地面投影为原点、+X向大臂前方、+Y向左）：near-load／under-load减去吊钩假设位置(hoist_radius,0)，under-boom以原点为参考；角度为顺时针atan2(-dy,dx)，归一化到0～360° |

人员定位使用四点单应和可选去畸变，没有运行Python的compare模式，不读取旧H作为最终矩阵；新load_area另有自己的JSON、姿态与单应读取路径，不能将两者混述。focal_length已从人员工况删除；steel_rope_height参与载荷高度计算。NearLoad臂头定位可按标定臂况修正，见5.5.5。局部定位误差按8像素乘局部米／像素估算，仅供跨路合并使用。[映射实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:470)、[参考点变换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:858)

<a id="sub-5-5-3"></a>

#### 5.5.3 区域告警与现存边界

| 模块 | 区域及触发 | 无效工况 |
| --- | --- | --- |
| 0x0004 | 吊钩参考10m圆，作业中区内检出累计达到3次 | 策略写有区内立即报警，但参考点转换先把位置置未知，因此当前仍无法走到该分支 |
| 0x0005 | actual_lifting有限且≥1吨才启用区域；优先载荷垂直足迹多边形，失败回退吊钩参考2m圆，作业中区内检出累计达到3次才报警 | 仅记录；吊重不足或非有限时区域关闭，仍返回人员结果 |
| 0x0006 | 原点参考、半径max(50,hoist_radius)、轴0°±40°扇区，区内检出累计达到3次 | 仅记录 |

工况检查臂长／幅度0～200、臂角0～90、is_working为0或1且浮点有限；作业条件为context_valid且任一作业／起升／伸缩标志为真。有效工况下静止清计数。作业中，有区内目标即推进；无区内但有未知目标时保持，二者都没有才清零。无效工况和节流跳过也保持计数。计数属于一次多路调用，跳过或未知观察可以夹在三次命中之间。b88b8bd内部策略探针得到LogOnly、LogOnly、Alarm，证明该提交正例策略可达，未替代真实模型与标定的端到端验收。[策略实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:275)

<a id="sub-5-5-4"></a>

#### 5.5.4 可选多相机合并

`EVS_PERSON_MERGE_MULTI_CAMERA=OFF` 默认逐路输出，同一人可有多个展示框。开启后仅对地面定位有效、角色不同的候选匹配：距离门限为clamp(2×hypot(两点sigma),0.3m,2m)，按距离／门限贪心分组；位置按confidence／sigma²加权，像素框及相机号取最高检测分代表，影子列表不合并。无跨帧跟踪或身份ID。[分组实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:903)

**历史探针已复现、当前源码仍存在的可选分组缺陷**：组间合并只查本次配对端点的角色，未检查两组完整角色集合。Boom、Left、Left、Right四个相近候选可合为同一组，违背“同组同角色最多一个”的注释，可能少报人数并偏移融合位置。默认关闭时不经过此路径；开启前需修复并验证拥挤场景。

<a id="sub-5-5-5"></a>

#### 5.5.5 载荷垂直足迹、MobileSAM与臂况修正

UnderLoad初始化依次建立LoadAreaEngine、左右长焦人员引擎；async_enabled默认true时再创建后台线程。每实例各持载荷encoder/decoder上下文，不与人员模型或其它实例共享。video_channel仍允许[boom,left,right]或[left,right]，三项时删去臂头项后交给人员引擎；只有臂头图不能代替至少一份长焦人员输入。已初始化再次initialize仍忽略新配置；载荷模型、标定、自动模式及缓存参数均需release后重建。证据：person_detection.cpp:1701、1716、1746、1785、1802。

| 阶段 | 当前实现 |
| --- | --- |
| 标定与来源 | 臂头标定按倍率排序，非法/重复倍率拒绝；每份载荷JSON须有合法相机中心且Z>0。空列表仍可初始化，运行时无足迹。mask_path非空优先读固定调试掩膜；否则双模型路径成对启用SAM；三路径全空可初始化并回退圆。坏文件/几何/模型初始化直接失败；该路径不保证即时清除先前已加载标定，见4.3及8.3。 |
| 高度 | h=boom_root_height_m+L·sinθ−steel_rope_height；绳高须有限且>0、h须有限且≥0。新增load_height_camera_margin_m默认0.3，要求h<Cz−margin；不再硬编码0.5m。 |
| 原框提示模式 | auto_mode=false时保留主自动框、宽框及可选全图框；手动prompt_box替代主/宽框。每次segment仍重新预处理和encoder，没有跨重试embedding缓存；最多3次encoder+decoder。该模式仍取最大IoU token，无最小IoU门槛、无逐值有限性防御。 |
| 自动整图模式 | auto_mode=true时跳过框提示逻辑，整图保持RGB比例缩放、左上补0，一次encoder得到embedding，随后点阵逐点decoder复用；默认16×16点，每点用正点和padding点，labels=[1,-1]，读取token1/2/3。 |
| 自动筛选 | 预测质量必须有限且严格大于 `auto_pred_iou_thresh`（默认 0.88）。低分辨率稳定性用 logit>1 与 >−1 的数量比，以 `max(0, auto_stability_thresh − 0.05)` 预筛。按质量降序进行低分辨率包围框 NMS（IoU>0.7 抑制），默认最多保留 100 个，再按面积降序恢复原图。恢复后稳定性须达到 `auto_stability_thresh`。C++ 配置默认 0.95，`person_under_load.yaml` 自 cf7b66b 起显式设为 0.88。 `auto_max_masks=0` 表示保留 0 个。 |
| 轮廓和足迹 | 每份掩膜分别阈值、5×5闭运算、连通域/最大外轮廓/简化，保留面积/顶点合格候选，以地面距离、像素距离及正面积项加权选低分。边默认每2px加密，经地面单应和高度射线缩放得到垂直足迹，再校验面积0.2～100m²、等效半径≤10m及自相交。 |
| 多区域选择 | 自动模式对每个保留mask完整执行上述流程：有效足迹优先于无效足迹；同为有效/无效时选候选评分更低的mask。最终公开candidates/raw_candidates/mask来自这一份选中的mask，非整图所有auto mask的合并列表。同一个mask中最优候选足迹失败时仍不改选第二候选。 |

证据：load_area_engine.cpp:33、239、300、357、443、467、615、696；mobilesam.cpp:267、305、349、417、525、605、652、710、763；polygon.cpp:117。

异步线程的门控与人员告警门控不同：on_frame使用原始working_cond，只有is_working非0且吊重有限≥1吨才保持激活；is_working=0或吊重不足/非有限会清缓存并置取消。context_valid=false只阻止新任务入队，不直接清已有有效缓存。人员引擎稍后才sanitize工况并使用context_valid&&(is_working!=0||hoist_moving||telescope_moving)。因此is_working=0但hoist_moving=true时，人员策略认为在作业，异步载荷仍DISABLED；非法is_working=2且context_valid=true也可能先排入SAM任务，后续人员策略将工况判无效。关闭异步时，载荷计算仍只按吊重门控，静止时可能先做SAM、结果发布时再清为DISABLED；不要将同步和异步执行条件写成完全相同。主机以单个正分人员框、合成四点标定（定位距离 0.651 m）、有效工况、吊重 1 吨、is_working=0 和 hoist_moving=true 对照。同步三帧告警依次为 0、0、1，末帧的载荷缓存状态和区域来源仍为 DISABLED；异步同输入的三帧告警均为 0，状态和来源也均为 DISABLED。该探针通过隔离 stub 注入人员模型输出。同步／异步对照（历史日志 `person-work-probe/result.log`）证据：person_detection.cpp:165、449、607、713、1439、1824、1861。

后台首次无有效缓存立即尝试；有效成功缓存以其工况为比较基线，到上次推理结束后30s，任一吊重/钢绳/臂角/臂长变化达到0.5吨/.2m/5°/.5m才重推（代码为≥，头注释写“超过”不精确）。immediate_on_large_change=true允许不等周期；失败或尚无有效缓存时按周期重试，不要求工况变化。计时使用steady_clock，非图像timestamp_ms。已有有效缓存时后台重推不阻塞前台取旧结果；最近一次推理失败则仍用未超龄旧多边形并标STALE。缓存年龄从成功完成时刻开始算，默认超过300s清掉并回退2m圆；0表示不设年龄上限。过龄清除后实际状态通常为INFERRING/EMPTY/NO_RESULT，不能断言一定STALE；STALE代码实际上表示保留旧有效缓存且最近推理失败。图像内容、尺寸、zoom_ratio、hoist_radius、移动标志变化本身不参与重推条件；缓存像素轮廓/米制足迹不按当前工况重新投影。故周期未到、条件变化不足、上下文失效或换倍率时仍可能消费旧几何，须由宿主理解缓存年龄和状态，不能把输出称为当前帧重新测量。证据：person_detection.cpp:449、500、545、568、593、626。

入队时深拷贝臂头紧凑像素及工况，返回后后台不再引用宿主原缓冲；前台取shared_ptr不可变快照，再复制到公开结果。输入缓冲仍须在detect期间有效。release先设stop/cancel、join线程，再释放人员/分割后端；取消在点/token/流程间检查，不会打断已进入SDK的单次infer，释放可能等待。后台loop没有异常catch；分割/内存分配/日志回调异常若逸出线程入口，会触发std::terminate，不能套用前台detect的bad_alloc/PostprocessFailed返回码保证。实例公开initialize/detect/update/release仍须宿主串行，新增内部缓存锁未使Detector整体线程安全。证据：person_detection.cpp:517、579、593、648、1776、1883、1909。

结果除了load_polygon_px、zone_polygon_m、zone_polygon_px、load_area_source、zone_radius_m，新增candidates及selected_candidate_index、raw_candidates、load_area_mask、load_area_m2、load_area_cache_state及load_area_cache_age_ms。candidates是过滤后候选及评分；选中候选足迹失败时selected仍可true；raw_candidates为闭运算后过滤前有外轮廓的连通域，只填几何。load_area_mask是传入轮廓流程的原始分割掩膜，并非5×5闭运算后的图；顶层EVS_EXPORT_LOAD_AREA_MASK默认ON，关闭时为空。load_area_m2在面积/半径/自交校验返回前就从metrics写出，失败时也可能保留非零面积，与公共注释“校验失败为0”不完全一致。自动异步失败输出不会发布成新缓存：没有成功多边形时，前台只能看到空回退快照或旧成功快照，不能保证把最近一次失败的候选/掩膜反馈给调用方。MATCH仍只表示人员display非空，与载荷成功无关。证据：load_area_engine.cpp:477、484、505、535、585、672；person_detection.cpp:628、1814、1828；CMakeLists.txt:120。

臂况闭式修正和标定解析未实质改动（boom_condition.h只换包含公共头），原报告公式、缺锚回退、载荷在起升/伸缩时跳过修正而NearLoad人员不跳过、world_scale两路语义差异、无回转/摆动/挠曲补偿等边界继续成立。自动模式虽不需要几何预测prompt框，但仍需有效标定/相机中心/高度完成足迹；没有内参时也不保证红色地面投影可用。SAM初始化仍只验证encoder正方形3通道，不完整预热/校验decoder五输入双输出；自动模式要求4×112×112 mask数据，格式错误可逐点continue后表现为空区域，而initialize仍可成功。证据：boom_condition.h:44、82；person_calibration.cpp:734；load_area_engine.cpp:394；mobilesam.cpp:383、643。

新增自动配置只检查点阵边长≥1、最大区域数≥0、质量/稳定性有限、NMS在[0,1]；没有质量/稳定性[0,1]范围、点阵上限，density*density为int，过大值有溢出/资源风险。臂头图防御仍未修：SAM把channels==1外全部当3通道；异步入队只检查channels>0并直接按width*height*channels复制，未复用make_frame的1/3通道、尺寸与乘法溢出限制。宿主必须传正确1/3通道和足够缓冲；非法2通道可在后台按3通道越界读取。证据：load_area_engine.cpp:106；mobilesam.cpp:274、605；person_detection.cpp:467、579、735。


**C++与YAML默认值须区分**：C++双模型路径空、auto_mode=false、async_enabled=true；当前YAML显式填双模型、auto_mode=true及async=true。点阵为 16×16，质量阈值为 0.88。稳定性阈值的 C++ 默认值为 0.95，`person_under_load.yaml` 显式填 0.88。框 NMS 阈值为 0.7，掩膜上限为 100，刷新周期为 30 秒、变化门限.5吨/.2m/5°/.5m、缓存300s、immediate=false、SAM核-1。C++几何默认仍为root_height=1.5m、min_area_px=500、max_area_ratio=.5、edge_step=2px、面积.2～100m²、等效半径≤10m；原框模式半尺寸1m、margin1.5／3、min_box48、全图回退false。候选权重1／.5／.2、地面门5m、像素门300px、总分上限1.5，距离项未在1处饱和、正面积项偏向小候选；业务多边形判边界与测试辅助实现不同，测试不能保证业务边界归属。

**臂况修正**：可选JSON字段boom_length_m与boom_angle_deg须成对且合法。以标定中心C0及标定臂况为锚，head=(Lcosθ,0,Lsinθ)，当前C1=C0+head_now−head_calib；同像素地面点修正为G1=C1xy+(C1z/C0z)(G0−C0xy)，sigma同尺度变化。NearLoad修正臂头人员定位，UnderLoad将仿射修正复合进单应后构造临时mapper，长焦不修正。缺锚或当前工况无效时沿用静态映射；载荷标定没有相机中心则初始化拒绝，人员标定缺中心则禁用修正。load_area在hoist_moving或telescope_moving时跳过修正；NearLoad人员映射没有相同运动判断，不能将提交说明的运动跳过推广为两路共同行为。公式（`7d47290:modules/person_detection/src/boom_condition.h`）、人员映射（`7d47290:modules/person_detection/src/person_calibration.cpp`）、载荷修正（`7d47290:modules/person_detection/src/load_area/load_area_engine.cpp`）。

几何依赖云台朝向固定、近垂直向下、平地及轮廓处于同一水平高度；没有补偿回转角、臂挠曲、载荷厚度和摆动。运动时载荷链可能混用当前高度与标定时刻相机映射，须现场评估。自动SAM提示框／显示投影需要内参和可用外参；只有raw单应＋中心的debug掩膜足迹可以成功，但不保证自动提示框及红色显示区可用。

**同一JSON的单位语义有差异**：人员CalibrationSet读取world_scale并乘world_points_m；load_area解析器不读取world_scale，使用world_points_m或保存的raw／ideal单应。载荷路径要求世界点、单应输出及camera_center_world_m本身已统一为米。不能把5.5.2的人员world_scale支持推广到载荷支路；将厘米数值配world_scale=.01的文件直接共用可能造成两路尺度不一致。标定README的厘米换算说明没有覆盖这一差异。人员缩放（`7d47290:modules/person_detection/src/person_calibration.cpp`）、载荷读取（`7d47290:modules/person_detection/src/load_area/calibration.cpp`）、载荷单应（`7d47290:modules/person_detection/src/load_area/geometry.cpp`）。

载荷GroundMapper会从内参／单应推导外参；若推导中心与JSON给定中心差异>5cm，仅警告而不拒绝，提示框／显示投影与足迹射线缩放可能依赖不一致的姿态信息，需校验标定数据自洽。原框提示模式SAM后处理没有最小IoU门槛，也未逐值拒绝非有限IoU／logit；auto模式另有质量与稳定性门槛。触边候选仅记录标志、不因截断直接拒绝，孔洞被外轮廓填平。这些不由当前合成stub证明正确。

本节简写person_detection.cpp指`modules/person_detection/src/person_detection.cpp`；load_area_engine.cpp、mobilesam.cpp、polygon.cpp均在`modules/person_detection/src/load_area/`。行号对应 6aaf99e。测试失败与单变量诊断见8.3，不能以合成stub代替现场验收。

<a id="sub-5-6"></a>

### 5.6 高度限位库

**作用**：先找限位开关重锤，再看钢丝绳是否穿过中心孔；在一轮检测结束时返回安装状态。理解本功能要分清“这一帧看到了什么”和“这一轮最终决定了什么”。

<a id="sub-5-6-1"></a>

#### 5.6.1 模型、观察结果与状态枚举

固定单类YOLOX，左上letterbox；客户图像仍RGB／灰度，ModelConfig.input_bgr决定模型张量RGB（C++默认false）或BGR（YAML显式true）。按confidence解码，最高分框送安装判定；公开detections已经过阈值，与“未过滤影子输入”注释不符；nms_threshold仍未参与业务NMS。

限位独立使用`evs::height_limit::WorkingCondition`（context_valid、boom_length、boom_angle），库为 4.0.0.0（SONAME 4）。枚举仍为Unknown=0、NotInstalled=1、Wrong=2、Correct=3。`inferred`表示本次推理，`decided`表示已有最终判定；形成锁存后后续调用可持续decided=true且inferred=false，不是只在结窗帧置true。无框结窗为MATCH＋NotInstalled＋WARN，Unknown不报警。

**零阈值边界仍在**：confidence=0允许零分框，stub的8400个零分框可进入安装路径；无OpenCV有框返回Unknown，不能用零阈值观察低分而忽略告警变化。源码：`modules/height_limit/include/alg/height_limit.h:49`、`src/height_limit.cpp:499`（后者相对模块目录）。

<a id="sub-5-6-2"></a>

#### 5.6.2 检测窗口

AlgorithmConfig默认start=5°、finish=75°、stall=0.05°、min_frames=10、still_timeout_ms=15000；DetectConfig.detect_period_ms结构默认0，YAML为500ms。初始化要求角度有限且0≤start<finish≤90、stall≥0、帧数≥1、超时>0、周期有限非负；updateConfig仍直接赋值。

| 状态与输入 | 实际行为 |
| --- | --- |
| 无锁存，无效工况或角度<start | 不推理，清窗口，Unknown／NO_RESULT |
| 无锁存，在[start,finish]但未到周期 | 返回空结果、inferred=false，保持窗口；不检查静止超时 |
| 无锁存，在窗且到周期 | 先更新角差／静止计时。成功推理并发布观察时累计帧数，达到帧数或静止超时则结窗。转换／推理失败返回错误，已经更新的静止计时与上次角度保留 |
| 有窗口观察后角度>finish | 不推理，以已有证据结窗 |
| 无窗口观察首次角度>finish | decided＋MATCH＋Unknown，不建立锁存；之后进入区间仍可开始 |
| 已锁存 | 合法图像帧回传锁存状态、报警和result_code，decided=true、inferred=false，框空／耗时0 |
| 锁存后真实有效角度<start，再进入[start,finish] | 清锁存并开始新轮；从finish侧回落、无效工况不武装复位 |

`finish_round()`默认优先最高检测置信度的明确Wrong／Correct，缺明确结果才用末次观察，随后锁存最终状态并清窗口计数。EVS_HEIGHT_LIMIT_RESULT_BUFFER=OFF只改变结窗取证选择，不关闭锁存。最终判定的证据帧可能不同于本次展示框。updateConfig不清锁存，release及重建清除。图像校验在锁存分支之前，坏图仍可报错并保留调用方旧结果。

基本臂长基准仍未实现。start=0时，合法角度无法低于0，运行中不能武装复位，锁存后须release重建；这是实现推导，未做现场测试。内部周期及静止计时仍uint32_t。源码：`modules/height_limit/src/height_limit.cpp:302`（结窗）、`:398`（锁存与重开）、`:421`（无观察超过finish）。

<a id="sub-5-6-3"></a>

#### 5.6.3 OpenCV 穿孔启发式

最高分目标的ROI在原图上转BGR，由固定中心孔先验、双侧边缘、成对支持和带内均匀度计算穿绳评分，权重仍0.35／0.25／0.40；扫描密度256、均匀度sigma32等仅提取为常量，并非训练模型或概率标定。

新增AlgorithmConfig双精度阈值：not_threaded_threshold默认0.60、threaded_threshold默认0.64，初始化要求有限且0≤下阈值<上阈值≤1。实现以score≤下阈值判未穿、score≥上阈值判穿过，中间为未知；头／YAML的“低于”文字遗漏相等边界。两阈值经安装适配传入ThreadingDetector；updateConfig不包含它们，改变需重建。其它质量门、候选限制仍存在，真实ROI精度未验收。无OpenCV时有框为Unknown，无框仍可结窗NotInstalled。

源码：`modules/height_limit/include/alg/height_limit.h:104`、`src/height_limit.cpp:63`（初始化校验）、`src/height_limit_threading.cpp:421`（最终比较，后两者相对模块目录）。

<a id="sub-5-7"></a>

### 5.7 卷扬冰雪库

当前入口仍为 `evs::winch_snow::WinchSnowDetector` 的四个API，内部以单类YOLOX定位卷扬，新增自动工作面提取后再计量冰雪。此节取代6139472的冰雪现状描述；人员分支原有的单帧告警、两对象上限及错误残留，仅按[11.8历史分支核验](#sub-11-8)解释。

<a id="sub-5-7-1"></a>

#### 5.7.1 接口、初始化与颜色顺序

`initialize(WinchSnowConfig)`、`detect(image,working_cond,result)`、`updateConfig(DetectConfig)`、`release()`名称保留；当前类为 `WinchSnowDetector`，detect 使用本模块的图像与工况类型，C++ 符号迁移见 9.1。`ModelConfig::input_bgr` 仅控制模型预处理输出：false为RGB（C++默认），true为BGR；公共输入仍为紧凑RGB24／灰度，计量使用原图。仓库YAML显式 `input_bgr:true`、`warmup:true`，C++结构两者默认仍为false；不能从模型三通道形状推断颜色顺序。

初始化检查相机0～254、非空路径、宽高0～8192及三个阈值有限且在[0,1]；任一维0则两维取模型尺寸。通过配置校验后，无 OpenCV 构建在打开模型前返回 NotSupported。模型加载后无论warmup如何都执行 `validateDetectionModel("yolox",1,w,h)`；预热失败保留具体模块错误，不统一折叠为ModelLoadFailed。已初始化再次调用直接成功，不切配置；改变input_bgr、模型或相机须release后重建。

检测先校验初始化及图像，只有is_working恰为1时成功跳过，清候选、比例、耗时与连续计数，保留配置相机号。普通错误返回及捕获的标准异常统一清结果、清计数，相机回到0xFFFFFFFF。本模块WorkingCondition现仅保留is_working一个int，不再有其它工况字段。

<a id="sub-5-7-2"></a>

#### 5.7.2 候选、业务对象与像素裁剪

模型张量按input_bgr生成、居中letterbox；单类YOLOX行由核心零阈值decoder解码后映回原图。业务层检查有限性、裁四边至[0,1]并舍入像素端点，剔除零面积和零像素框。

| 集合 | 当前规则 |
| --- | --- |
| snow_detections | 仅正分合法像素框；保留模型顺序、低正分及重复，不按业务阈值或NMS筛减；零分不输出 |
| selected | 类0、正分且达到confidence后执行IoU>nms_threshold的NMS；不限制两个，不按x/y重排 |
| 有效计量对象 | 每个NMS保留框独立通过工作面提取、质量检查和计量；框相交不再直接失效；valid／ratio仅保存在内部 |

无业务对象时保留影子候选，提前成功返回NO_RESULT，不准备HSV。候选是卷扬定位框，不是独立雪块；MATCH仅表示业务对象存在，全部计量无效时仍可能MATCH。

<a id="sub-5-7-3"></a>

#### 5.7.3 自动工作面、面积与三帧告警

新增私有 `work_surface.h/.cpp`：从框及周围背景生成小图（最长边192），两种上下文假设、两套种子运行GrabCut，检查主体、彩色支架／遮挡、候选一致性与边界证据，输出框局部工作面掩码。原框短边<8、缩放后不足6、边界不足或提取不稳定时未知，不读取外部轮廓文件，不回退整框面积。

HSV及纹理阈值仍为内部固定规则；12858fe曾开放S/V，6b90a20已收回，现行DetectConfig仅三个业务阈值。每帧一次准备颜色／纹理候选：S≤30、明亮分支V≥180；阴影分支V≥140且低纹理，并要求平滑核支持以抑制绳纹。逐对象将候选限制在工作面内，3×3开闭、再裁工作面，保留每个面积≥max(16,ceil(工作面面积×0.001))的连通块。分母为完整工作面掩码像素数，包含覆雪及裸露部分；不是雪候选面积、检测矩形面积或不可见的整个物理卷筒面积。

质量检查也只统计工作面：均值<12、均值≥250且标准差<3、灰度≥250占比≥10%、灰度≤8占比≥25%均不可计量；暗歧义占比≥10%且清理后的雪证据<5%也未知。像素与提取算法仍为启发式，现场反光、白漆、遮挡与暗雪效果未验收。

`snow_ratio`为所有有效业务对象比例的最大值；一个有效其它无效也有值，无对象或全部无效为-1。任一有效对象比例≥阈值推进计数，连续3个推理帧才WARN；计数按画面，不要求同一对象，无跨帧平均。动作、检测错误、无有效超标对象、释放或阈值实际变化会清计数；非法更新及相同配置不清。部分对象无效时，最大比例不能证明全画面正常。

冰雪调用树、计量限制和库关系均在四 API 报告。旧 Qt 宿主证据按对应板端版本阅读。[四 API 报告 5.10～5.12](卷扬冰雪四个对外API调用链分析_0836b37.md#section-5-10)、[架构与迁移](卷扬冰雪四个对外API调用链分析_0836b37.md#section-3-4)、[旧 UI 实现与验证](evs_ice_ui/evs_ice_ui_核验与优化.md)、[构建验证 8.3](#sub-8-3)

<a id="sub-5-8"></a>

### 5.8 哪些配置可以动态修改

冰雪 input_bgr 只在初始化读取。三组初始化只接受C++ Config，不解析YAML；五份业务模板由宿主或C++示例转换成结构。人员camera.video_channel已有对应结构，image_width/image_height及canary仍由宿主负责；限位六示例读取三个角度及两个穿孔阈值；其中五个读取input_bgr，count_demo漏读，仍用RGB，与YAML true不一致，不读取min_frames／still_timeout_ms。人员和限位的相对路径按工作目录解释。冰雪暂存 YAML 与外部 YAML 的相对模型解析规则见 6.2。

| 更新项 | 人员 | 高度限位 | 冰雪 |
| --- | --- | --- | --- |
| confidence | 赋值使用，但不校验 | 赋值使用，但不校验 | 有限／0～1校验后使用 |
| nms | 已参与逐路业务NMS，影响影子与展示；使用处钳值 | 仅保存，未接业务NMS | 参与业务NMS |
| detect_period_ms | 更新后用于抽帧，不校验 | 更新后用于抽帧，不校验 | 无 |
| snow_ratio_threshold | 无 | 无 | 校验后用于报警 |
| 人员npu_core_mask | update虽保存但已加载上下文不切核；需重建 | 无 | 无 |
| 载荷模型／掩膜／足迹／自动／缓存参数 | 只在UnderLoad初始化读取，修改需释放重建 | 无 | 无 |
| 标定文件／倍率表／通道列表 | 需释放重建 | 无 | 相机号需释放重建 |
| 角度窗口／帧数／静止超时／穿孔阈值 | 无 | AlgorithmConfig仅初始化设置；YAML未开放帧数及超时 | 无 |
| 模型／输入尺寸 | 需释放重建 | 需释放重建 | 需释放重建 |
| 跨帧状态 | 更新不清连续计数 | 更新不清窗口或锁存 | 任一阈值实际变化清三帧计数；相同／非法更新保持 |

人员新增NMS使用处钳值不等于拒绝非法更新。客户头写有“自动校验、非法不更新”，但人员／限位 `updateConfig()` 只有直接赋值，NaN、负值、>1可返回成功，不能将头注释当成已经落实的契约。[人员更新](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1686)、[限位更新](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:694)

<a id="六工具与辅助能力详解"></a>
<a id="sec-06"></a>

## 6. 基础工具与资源管理

<a id="sub-6-1"></a>

### 6.1 ALOG：只有宿主回调，没有旧 Logger 桥

宿主使用客户集成套件的 `alg/alog.h`（本仓不再安装该头），在工作线程启动前调用 `alg_log_set_cb()`。级别为 Debug=0、Info=1、Notice=2、Warn=3、Error=4、Fatal=5。没有库内阈值、文件／ring／sink、默认 stderr 桥、TaskDebug 或取证策略；未注册时立即返回，过滤与持久化由宿主承担。Fatal 本身不会终止进程。[日志实现](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:38)

消息在栈上以1024字节 `vsnprintf` 格式化，过长截断。tag/file/msg 只在回调期间有效，异步写日志必须复制。回调为同步执行，会加入调用延迟；未注册只是不格式化／不回调，宏实参仍会求值，不能理解成绝对零开销。

`g_cb` 是无锁非 atomic 全局函数指针。并发注册／注销与 emit 有数据竞争，且检查与调用之间再次读取它。建议在启动阶段注册，工作线程全部停止后再注销；不要在回调里递归发相同日志，也不要抛异常。[回调状态](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:14)

日志固定为PIC静态归档，仅嵌入 `libevs_core.so`，业务库及独立构建fallback均从core解析日志符号。`EVS_ALOG_STATIC` 开关、`edgevision::alog` 导出目标和alog安装规则已删除；全量SDK与模块包均不含libalog或alog.h。宿主含自己的配套客户头并链接core，避免再嵌入第二份日志归档形成不同回调状态。19cfba8的nm及日志探针确认core导出alg_log_set_cb／alg_log_emit，注册后能收到业务日志；本轮实现未改。[固定静态归档](/home/tronlong/lyp/code/edgevision/third_party/alog/CMakeLists.txt:25)、[core链接](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:56)

载荷模块另有内部log.hpp包装：文本先经512字节缓冲格式化，再转发ALOG。current_log_level默认Info，log_debug在进入宿主回调前被抑制；log_info/warn/error直接转发，warn_once按进程内key集合去重，跨实例／release仍可能不重复显示同一警告。没有公共配置接口控制该内部级别。LoadAreaEngine直接使用的ALOG_DEBUG回退reason不经过这层log_debug过滤；两类诊断不要混为只有宿主过滤。内部日志（`7d47290:modules/person_detection/src/load_area/log.hpp:20`）。

<a id="sub-6-2"></a>

### 6.2 C++场景示例

| 目录 | 可执行程序 | 用途与范围 |
| --- | --- | --- |
| examples/height_limit | height_limit_basic、height_limit_batch | 单图重复调用；目录／单图批量标注，batch按每图指定次数结窗，覆盖周期与窗口计数参数 |
| 同上 | height_limit_angle、height_limit_interval、height_limit_count、height_limit_still | 用同一图片和模拟工况／时间戳检查角度门控、抽帧、累计推理次数及静止超时；不验证穿孔精度 |
| examples/person_detection | person_near_load、person_under_load、person_under_boom | 各路图、YAML、重复帧、工况、标注与JSON；under-load新增--boom-image、--actual-lifting，后者默认0吨不启用区域报警 |
| examples/person_detection/segment_batch_demo | person_segment_batch | 单图或目录的 MobileSAM 自动分割，输出叠加图、二值并集掩膜及 segmentation.json |
| examples/winch_snow | winch_snow_basic | 当前示例解析input_bgr，图片／序列回放；本次CTest通过，见8.3与四API报告第11章 |

**独立分割示例。** `person_segment_batch --input <图像或目录> --out <目录>` 读取 `person_under_load.yaml` 的模型路径和自动分割参数。未指定 `--config` 时从进程工作目录依次查找同名文件、`../../modules/person_detection/config/` 和 `modules/person_detection/config/`。相对模型路径也由工作目录解析，跨目录启动时可显式提供配置和模型绝对路径。示例直接编入 `mobilesam.cpp` 并调用 `segment_auto()`，跳过候选归属、地面映射和载荷告警。JSON 记录逐图耗时、区域包围框、面积、质量与稳定性。PNG 编码或写入失败只记警告，核查产物时应检查 PNG 和 JSON。目前的交叉构建脚本也生成该目标。[分割示例入口](/home/tronlong/lyp/code/edgevision/examples/person_detection/segment_batch_demo/main.cpp)、[示例文件 I/O](/home/tronlong/lyp/code/edgevision/examples/person_detection/segment_batch_demo/demo_common.h:155)

**并发统计。** `bench_concurrent.sh` 从部署包启动三个人员场景，支持 `solo`、`concurrent`、`both` 和 `split`。默认从 `results.json` 提取 `inference_time_ms`，`--no-out` 改取日志的 `infer_ms`。三场景以固定路数 3／2／2 折算每路均值，`split` 逐路单独运行，单路 `cams=1`。UnderLoad 的耗时只覆盖人员前台推理，后台 SAM 可与其争用资源。拆分模式不提交 SAM 帧，但若配置模型，初始化仍可能加载 SAM。抽帧可留下 0，`--wait-load-ms` 可多出样本，统计表为脚本筛出的记录数。脚本顶层退出 0 时子进程仍可能失败，复跑同一输出目录还可能读到旧 JSON，应使用空输出目录并检查各 job 的 `status`。

`--npu-core` 接受 1、2、3、4、7，并通过 `EVS_NPU_CORE_MASK` 向各进程传值。UnderLoad 示例解析 YAML 的人员和 SAM 核掩码，非负配置优先；NearLoad 和 UnderBoom 当前示例按默认值继承环境变量。后端会请求设置核掩码，但未处理 RKNN 的设置返回值，因此进程参数与脚本输出只证明掩码已传递。板端实际核分配需要独立核验。[并发脚本](/home/tronlong/lyp/code/edgevision/examples/person_detection/bench_concurrent.sh)、[后端核掩码实现](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:179)

统计按耗时排序后取样本。脚本的 p50 取第 `floor((n+1)/2)` 项，p95 取第 `max(1, floor(0.95×n))` 项。两条样本时两项都取较小值，解读小样本时应同时看 `n` 和 `max`。

UnderLoad示例新增--steel-rope-height（默认0）及--zoom-ratio（默认0未知），两者默认值均不足以形成有效载荷足迹；必须另给合理绳高／倍率、标定及分割来源。读取load_area及臂头标定配置，JSON输出load_polygon_px、zone_polygon_m、zone_polygon_px、load_area_source、zone_radius_m。臂头标注绿色为载荷轮廓、红色为地面垂直足迹投影；投影失败可只有米制多边形，不能以红线缺失判为未启用。verify_board.sh仅是待执行的板端辅助，存在清理输出目录操作，本次未运行。

示例的简易YAML适配不等于公共Config的严格输入校验。6139472历史轮次直接包含原demo_common.h的主机探针确认以下差异；本轮未重跑，表内行为按该提交解释，宿主实现独立解析器时不应照搬：

| 配置情形 | 示例实际行为 |
| --- | --- |
| `load_area.prompt_box: [0.1, bad, 0.9, 0.9]` | 数字列表解析失败后不赋值，新配置保留空框，从手动输入退成自动框；不会把非法框交给库报ConfigInvalid |
| `camera.video_channel: [10,11,bad]` | 整数列表失败后残留前两个值，适配器忽略失败；UnderLoad可能把它当合法[left,right]而接受，来源通道偏离原三项配置意图 |
| `load_area.margin: 1.5garbage` | std::stod未检查整串消费，接受前缀1.5 |
| 长焦标定键显式写空字符串 | set_path仍调用fs::absolute，当前主机抛异常；与直接省略键以关闭标定不同 |
| bool写false／no／off／0 | get_bool返回“未成功读取”，不赋值；全新ModelConfig默认warmup=false，因此最终仍false；复用已为true的配置时不能靠false关回去。full_image_fallback同样受此限制 |

该历史独立探针未入库，属于示例适配验证，不是算法公共Config解析行为。库不直接读YAML；对已构造且非空的非法prompt_box，LoadAreaEngine仍会拒绝。读取器（`6139472:examples/person_detection/under_load_demo/demo_common.h:52`）、配置映射（`6139472:examples/person_detection/under_load_demo/demo_common.h:304`）。

根 `EVS_BUILD_EXAMPLES=ON` 构建 6 个限位、4 个人员模块示例和 1 个冰雪示例，共 11 个；三类目录可独立find_package构建。示例链接业务target＋core，将图片转成紧凑RGB；--image可把同一图片送到多个角色，仅用于接入检查。自带简易YAML解析器支持所用键值／行内列表；人员和限位的相对模型／标定路径以工作目录为基准。冰雪若传入 YAML 与 `argv[0]` 同目录下 `winch_snow.yaml` 指向同一文件，则先把该 YAML 的父路径拼到相对模型路径前。其它冰雪 YAML 的相对模型路径按工作目录解析。[根示例入口](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:208)

上一轮b88b8bd的显示改动保留在宿主示例：限位angle／count／interval／still打印每次infer_ms，batch累计本图耗时并除以指定调用次数。该数值来自已整数毫秒化的backend计时，不是全链路延迟或FPS。限位batch及人员标注改为白底黑边黑字，尽量把文字移入图内；极小图或长文本仍可能裁切。

OpenCV优先显式指定含OpenCVConfig.cmake的 `OpenCV_DIR`；原两份build.sh依次使用环境OpenCV_DIR、EVS_OPENCV_DIR、EVS_OPENCV454_DIR安装前缀及sysroot，并将选定目录传给库与示例。独立构建已正确设置$ORIGIN；aarch64／arm64且OpenCV≥4.8时，共用一个compat目标并真正链接，fmod也加入GLIBC_2.38版本节点。示例和OpenCV测试增加--allow-shlib-undefined，把共享库传递依赖的解析延后至设备加载器；链接成功不证明板端依赖完整。

仍须区分以下部署事实：

| 项目 | 当前情况 |
| --- | --- |
| 限位／人员 compat 产物 | 6aaf99e 用 RK3576 SDK、OpenCV 4.9.0 交叉构建实测，两组脚本均退出 0，九个示例 ELF 均在 `DT_NEEDED` 声明 `libglibc238_compat.so`，对应交付目录均缺该文件。脚本先构建再删除，后续未恢复。冰雪脚本先清理后构建，产物目录保留该库。ELF 和文件核验（历史日志 `business-aarch64-elf.log`） |
| 版本化模型 | 限位脚本复制 `limit_switch_v1.rknn`，人员脚本复制通用人员、独立臂头、两份 MobileSAM。冰雪资源任务按模型原始文件名暂存 |
| 运行库复制 | 当前无需单独复制alog，脚本残留libalog匹配不再影响新产物；RKNN runtime由目标板提供或另行交付，OpenCV传递依赖仍需配套 |
| 自定义构建目录 | 三份脚本均将 `BUILD_DIR/cmake` 显式传给示例的 `edgevision_DIR`。默认工具链与环境路径仍来自原开发环境 |
| 人员演示标定 | 样例将同一份局部标定复制给多路及倍率。实车接入需使用各相机和倍率的标定文件 |
| compat函数 | 负数fmod语义仍与标准不同；主机无优化独立链接还暴露缺libm的trunc引用，Release优化探针可通过，详见8.3.6 |

冰雪使用独立资源任务，替换模型时更新产物目录中的 YAML。测试覆盖自定义构建目录、跨工作目录读取暂存资源及带特殊字符的文件名。详见[四 API 调用链第 11 章](卷扬冰雪四个对外API调用链分析_0836b37.md#section-11)。

6aaf99e 的三套业务示例曾以 RK3576 Buildroot SDK 实际运行 `build.sh`，使用同一自定义 `BUILD_DIR` 和三个独立 `EXAMPLE_BUILD_DIR`。10 个可执行文件均为 aarch64，`RPATH` 均为 `$ORIGIN`。检查三个缓存中的 `edgevision_DIR` 均指向自定义构建目录。限位、冰雪及人员四份模型都按发布名复制，SHA-256 与快照一致。core 链接 SDK 随附的 `librknnrt.so`，ELF 依赖项记录其 SONAME，未写入 RPATH／RUNPATH。目标板加载、推理与兼容函数语义仍待执行验证。冰雪（历史日志 `winch_snow-aarch64.log`）、限位（历史日志 `height_limit-aarch64.log`）、人员（历史日志 `person_detection-aarch64.log`）

人员 NearLoad 读取可选的臂头模型路径。UnderLoad 示例的工况步进调节吊重和绳高。`--wait-load-ms` 用相同图像继续调用 detect，遇到非 EMPTY／INFERRING 状态时附加一帧记录；调用非零则停止轮询。JSON 导出轮廓、候选、面积、缓存状态及掩膜宽高，有臂头图且指定 `--out` 时用掩膜像素绘制 JPG。[输出实现](/home/tronlong/lyp/code/edgevision/examples/person_detection/under_load_demo/main.cpp:215)、[轮询实现](/home/tronlong/lyp/code/edgevision/examples/person_detection/under_load_demo/main.cpp:412)限位 angle 用两轮展示锁存／复位，batch 逐图先送有效 0° 武装重开，start≤0 时该办法无法重开。count 示例未读取 input_bgr，使用默认 RGB，其余五例读取 YAML。

<a id="sub-6-3"></a>

### 6.3 Python 人员 RKNN 探针

`examples/person_detection_py/person_detect.py` 通过脚本自己的 RKNNLite 封装直接调用 runtime，不调用 C++ `person_detection`。固定640、BGR、左上letterbox、填114；单类YOLOX按8400网格解码，objectness×class，默认类0，也可all-classes。先逆映射、裁剪到原图并去除退化框，再按类NMS，最后取整输出像素框；脚点取底边中心。[预处理](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:56)、[解码](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:682)

当前C++人员已改为单类YOLOX、内部BGR和左上letterbox，与该脚本在模型类别／颜色方向／锚点上对齐；但定点插值、边缘处理以及裁框和NMS顺序仍不同。Python先按配置confidence筛分、exp前裁到[-20,20]、逆映射裁剪并去退化后再NMS；C++使用固定0.05下限，当前同样将exp输入钳到[-20,20]，先在模型坐标做NMS再映回及像素转换。默认confidence也分别为0.45和0.5，不能把脚本跑通等同于C++已验收。入库模型已由 `person_v3.rknn` 原样改名为默认的 `person.rknn`，默认缺文件问题已修复。README的80类 `[1,8400,85]` 描述与已记录的单类模型元数据 `[1,8400,6]` 不符。[默认模型名](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:749)

JSON 默认写当前工作目录，标注图可指定 `--save-dir`。批量运行应从临时输出目录启动，避免误写源码。推理计时只覆盖 runtime inference 调用，不含脚本预后处理和地面测量，不能与 C++ backend 计时直接比较。

<a id="sub-6-4"></a>

### 6.4 Python 标定、地面测量与相机工具

`code/` 使用 Tkinter、OpenCV、NumPy、Pillow。requirements 为 OpenCV≥4.8且<5、NumPy≥1.26且<3、Pillow≥10且<13；它是独立桌面工具集合，不是核心库依赖。[依赖声明](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/requirements.txt:1)

| 工具 | 实现要点 | 边界 |
| --- | --- | --- |
| `camera_app.py` | 手动开相机；后台线程读帧；Windows后端回退；镜像预览／拍照一致；JPEG独占创建 | 8aabec8测试使用假摄像头，本轮无实机采集 |
| `calibration.py/app` | 棋盘格内角点、内容去重、尺寸分组、亚像素、`calibrateCameraExtended` | 至少3帧可解；质量提示不等于现场精度 |
| `ground_geometry.py/app` | raw／calibrated／compare；四点单应、姿态、真值误差统计 | 要求分辨率一致，外推和地平线附近要拒绝或提示 |
| `desktop_app.py` | 标定与地面工具统一窗口 | 不包含手动拍照入口 |
| `launch.py` | 查找可用解释器；必要时建立本地.venv并安装requirements，再启动白名单工具 | 入口限于相机、标定和地面工具，不初始化C++算法库 |
| `app_runtime.py` | 源码运行以code目录保存数据；冻结程序优先使用程序旁data，失败回退LOCALAPPDATA下应用目录 | 实际写权限和移机行为仍需目标环境验证 |

棋盘内角点行列3～100，方格长有限且为正，支持mm/cm/m；先经典检测再SB，图片过大缩放后恢复原像素角点。以内容SHA去重，选有效角点最多的尺寸组；仅当整组角点相对首张都近乎完全相同时拒绝求解，并未逐对剔除相似视角。RMS为角点重投影像素误差，内参K仍以像素计；改变方格单位主要影响外参尺度。支持JSON/YAML/NPZ，NPZ禁止pickle。[标定求解](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/calibration.py:153)

独立启动四点工具默认raw，不自动读内参文件；从已有棋盘标定结果进入时携带内参并默认camera校正模式；校正模式先去畸变，再IPPE估姿。退化对应点、地平线、背向平面被拒绝，位于四点区域外标外推；姿态RMS>5px时禁用到相机距离。compare共用对应点与真值，分别报告两方法误差及方法间差值，无效值保持None，不当作0计入RMSE。[地面模型](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/ground_geometry.py:142)

GUI要求参考图、测量图和内参尺寸一致；`person_detect.py` 的加载器允许宽高比在1%容差内缩放回标定尺寸，二者不能混作同一契约。脚本显式 `--ground` 加载失败报错；自动寻找 `data/*地面标定*.json` 失败则可告警并关闭定位。

入库 `相机1地面标定_20261028_141506.json` 为1920×1080、约0.803×1.604m四点区域；`world_points_m` 已是米，不因原输入单位cm再乘0.01。文件中的历史相机姿态／RMS不是本次独立标定结果。C++现可经CalibrationConfig加载同格式JSON，但现场必须重新确认四点世界坐标已统一到车体参考系，不能直接把该局部样例用于区域告警。[数据文件](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/data/相机1地面标定_20261028_141506.json:1)

**横屏 C++ Qt 标定工具**：`tools/distance_calibration_demo`不链接算法库或RKNN，根CMake不装配它；需独立CMake、Qt5≥5.12(Core/Gui/Widgets)、OpenCV4(core/imgproc/imgcodecs/calib3d)、GStreamer≥1.16和Threads。三页为相机采集、内参、四点标定；v4l2src mmap→videoconvert→RGB appsink，复制帧交付Qt，没有RGA／NPU。数据目录依次尝试--data-dir、程序旁data、Qt AppData、临时目录；配置为JSON，日志application.log。

内参按文件SHA去重，经典棋盘失败回退SB，可缩图检测后还原角点；取有效图最多的同分辨率组、至少3张，拒绝整组近乎同视角而非逐对剔除。保存K、D、外参、总体／逐图重投影误差，支持JSON/YAML；少图、高RMS及可疑视角等给提示。离线--calibrate-dir仍构造QApplication，需可用Qt平台。

四点标定生成raw及可选去畸变单应、地面米制坐标；带内参用IPPE多候选正深度与RMS选姿态，RMS≤5px才启用相机中心／距离。四点凸包外标记外推；方法间差值不等于真值误差。可采独立真值导出CSV／JSON统计。保存four_point_ground v1，可勾选成对boom_length_m／boom_angle_deg；工具自身不按当前臂况修正。重载依据四点／内参重建，不直接信任保存矩阵／相机中心。

四点页新增触屏数字键盘和本地图片选择，图像分辨率／镜像／相机倍率仍须匹配现场；这不是检测精度验收。源码阅读入口为`tools/distance_calibration_demo/src/calibrate/{calibration,ground_model}.cpp`、`src/ui/four_point_tab.cpp`和`src/ui/touch_number_dialog.cpp`。本机配置因缺Qt5失败，未编译或运行其测试；源码中默认DC_BUILD_TESTS=ON注册1个dc_tests，内部16个测试函数，不能写成CTest16/16通过。

**竖屏 Qt 标定工具。** `tools/distance_calibration_demo_portrait` 是独立 CMake 工程。竖屏工程沿用横屏的标定、地面几何和相机采集实现。两者在 UI、入口和部署上有差异，竖屏现在还有专门的缩放冒烟测试。四点页改用垂直分隔与可滚动控件区，保留本地图片、数字键盘和四点世界坐标；入口增加 `--fullscreen`。构建脚本默认加载 RK3576 Buildroot SDK，`NATIVE=1` 切换为本机编译。部署脚本先执行构建，再经 SSH/SCP 上传程序、README 和启动脚本。若 `lib/` 中有任意非 README* 的普通文件，就上传该目录下通配符匹配的内容。本次执行交叉编译并通过 `file` 检查主程序和 `dc_tests` 为 aarch64 ELF，设备侧测试未运行。[竖屏工程](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/CMakeLists.txt:1)、[构建脚本](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/build.sh)、[部署脚本](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/deploy.sh)

**竖屏启动的进程条件。** `6aaf99e` 的 `run.sh` 在 `set -euo pipefail`、程序存在性检查及 Wayland 环境配置之前调用 `killall daemons`、`killall vms133`、`killall wpa_supplicant`。脚本按进程名执行，未核对进程所持视频节点，也未在启动前确认节点已释放。单条命令失败时仍继续，找不到可执行文件也会先尝试终止进程。最后默认添加 `--fullscreen`，`FULLSCREEN=0` 仅取消这个参数。替身命令验证了上述执行顺序、终止命令返回失败后继续执行，以及 `FULLSCREEN=0` 的参数行为。目标板启动尚未运行。替身命令日志（历史日志 `path-and-launch.log`）[启动脚本](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/run.sh:1)

**竖屏四点标定交互。** 冻结画面或载入本地图片后，可以双指捏合缩放、单指拖动或双击适应窗口，也可以用画面上的 ＋／－。十字中心留空，当前标定点为橙色。冻结画面且处于非测量模式时，点击已有十字附近可重新选中该点，坐标保持原值；像素坐标可用表格下方的方向按钮微调。源码新增 `testGroundViewZoom()`，覆盖适应窗口与按钮缩放，执行范围见 [8.3](#sub-8-3)。[竖屏使用说明](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/README.md)、[界面测试](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/tests/test_ui_smoke.cpp)

<a id="sub-6-5"></a>

### 6.5 Windows 包装与文档生成

打包脚本限定 Windows x64，PyInstaller onedir/windowed，排除camera入口、测试及不相关大依赖；冻结后数据优先EXE旁data，不可写回退LOCALAPPDATA。验证脚本解压到新中文目录，清理Python／Conda环境，运行EXE `--self-test`，覆盖合成棋盘／投影、文件读写及Tk窗口，不开相机。[构建脚本](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/build_windows.py:67)、[包装验证](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/verify_windows_package.py:15)

本次没有生成或执行 Windows EXE/ZIP，74项Linux测试不能替代Windows移机验证。Doxyfile已改为当前alog和modules目录，并新增 `docs/groups.dox`；旧共享客户头已删除，生成版本头仍不在源码扫描目录。[Doxyfile](/home/tronlong/lyp/code/edgevision/Doxyfile:10)

<a id="sub-6-6"></a>

### 6.6 模型资产与元数据

下表为 aa67258 的模型资产，模型与 6aaf99e 的 Git blob 一致。SHA-256 用于复核文件身份。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `models/limit_switch_v1.rknn` | 10,665,756 | `b6ef5f28ef733fb05ea7e5db159a9cb4b7371d8c5a072f46d3085c5d9cbe8701` |
| `models/winch_model_v1.rknn` | 10,665,756 | `aa328d06f185bdf126a10b0357a28caa1249246e89e14474eb7669b9237550b7` |
| `models/person_detection_v1.rknn` | 10,665,756 | `4ee804d1b9c1c99571b7bf436795705833ca1809bf707717eb0a74196c5778c9` |
| `models/person_near_load_boom_v1.rknn` | 10,665,756 | `2694e000894c4b058695d2e8a2e73cb07f6a7ea97ffda46613d2290db6eb9fea` |
| `examples/person_detection_py/person.rknn` | 10,665,756 | `1276daa08004ff2d37ec84ffdb83a968647038bcdac14e2e86f109e91aa7ced5` |
| `models/mobilesam_encoder_rk3588_fp16_v1.rknn` | 38,577,408 | `006a17500567ed956fd52e116031b62c8c16e6e94fa2db5c6f857b0c4f8c7e1b` |
| `models/mobilesam_decoder_rk3588_fp16_v1.rknn` | 11,308,302 | `0c73903bbf5e4e5283903022537e8a6eaac878e11e8cdff78f82ef0e9b33dc49` |
| `models/yolov5s_v1.onnx` | 28,932,988 | `1adc5b06dfe402427af2657ce5cdd9098ef3c5b1e718c9ad1362247f6eb0102e` |

相对 7d47290，根 models/ 中的七份模型仅改名。新旧路径在 Git 树中指向相同的 blob，SHA-256 对照一致。旧 `person_near_load.rknn`、`person_under_load.rknn`、`person_under_boom.rknn` 三个符号链接已删除。三份人员 YAML 均直接引用 `person_detection_v1.rknn`，NearLoad 的独立臂头模型在模板中以注释给出，启用时填 `model.boom_path`。UnderLoad 模板引用两份 MobileSAM。Python 目录 `person.rknn` 的 SHA 与根人员模型不同。根 install 不复制模型。

模型可打印元数据中，4个根检测模型声明RK3588、编译器2.1.0+708089d1、输入[1,3,640,640]／输出[1,8400,6]，原始属性含rgb2bgr=true；网络张量还声明int8。新MobileSAM的encoder为[1,3,448,448]→[1,256,28,28]，decoder五输入依次为embedding、coords[1,2,2]、labels[1,2]、mask[1,1,112,112]、has_mask[1]，输出IoU[1,4]及masks[1,4,112,112]。这些静态张量声明不能替代SDK实际查询和数值验收。

可打印元数据仅是静态声明。RK3588目标、编译器版本、640检测输入／单类8400×6及448版MobileSAM张量等信息，不能证明真实runtime布局、RGB/BGR、RK3576兼容、训练数据、现场精度或性能。当前代码支持的张量契约见5.3与5.5.5，必须用真实SDK查询和独立标注验证。文件大小／形状相同也不证明权重相同。旧模型板测保留原SHA，不转用于上述新文件。

<a id="七关键数据流分析"></a>
<a id="sec-07"></a>

## 7. 关键数据流与典型场景

<a id="sub-7-1"></a>

### 7.1 一个人员框怎样变成区域告警

以下是依据当前公式的**数值演算，不是真实模型实测**。以near-load为例，假定合并关闭，某路置信度0.9的人员框已正确映回原图，标定把其取点映射到车体地面坐标(11m,1m)；工况有效、处于作业状态，hoist_radius=10m。

| 步骤 | 输入到输出 |
| --- | --- |
| 检测框分流 | 框先达到固定0.05下限并经逐路NMS保留；0.9再达到默认0.5阈值，进入影子与展示分流 |
| 地面定位 | 长焦取框底边中点，臂头取中心；这里假设对应标定输出(11,1)m |
| 换任务参考点 | 吊钩假设坐标为(10,0)m，得到相对位置(1,1)m |
| 换距离与角度 | distance=sqrt(1²+1²)≈1.414m，angle=atan2(-1,1)归一化为315° |
| 执行区域规则 | 1.414m在near-load的10m圆内；连续3次实际检测均满足条件，第3次输出ALERT_WARN |
| 交付给宿主 | 展示框携带距离／角度及对应来源数组；shadow_input仍保持位置未知，宿主据alert_level执行报警 |

抽帧跳过不计一次检测；静止会清连续计数；标定缺失或投影失败时保留框但不把未知位置当作0m。告警取决于这些条件同时满足，不能由“检测到人”直接推断。实际函数和完整分流见5.5及7.4。

<a id="71-客户初始化与配置装配"></a>
<a id="sub-7-2"></a>

### 7.2 客户初始化与配置装配

```mermaid
flowchart TD
    CFG["主控读取配置，填业务Config"] --> INIT["检测器 initialize()"]
    INIT --> READY{"已经初始化？"}
    READY -- 是 --> KEEP["返回0，保留原配置"]
    READY -- 否 --> CHECK["执行本模块的配置／能力检查"]
    CHECK --> CAL["人员：加载适用相机／倍率标定；限位：校验窗口参数"]
    CAL --> LOAD["新建后端、读模型、rknn_init、查询输入输出"]
    LOAD --> SIZE["确定输入尺寸，配置预处理和所需decoder"]
    SIZE --> WARM{"配置warmup？"}
    WARM -- 否 --> OK["保存后端与配置，标记initialized"]
    WARM -- 是 --> RUN["用空白张量执行对应推理通路"]
    RUN -- 成功 --> OK
    CAL -- 失败 --> ERR
    CHECK -- 失败 --> ERR["返回模块错误码，回滚未提交资源"]
    LOAD -- 失败 --> ERR
    SIZE -- 失败 --> ERR
    RUN -- 失败 --> ERR
```

配置检查程度因模块而异：冰雪校验阈值、相机号并要求OpenCV；UnderLoad先校验载荷配置、标定和可选双模型，再建立人员引擎，SAM没有初始化预热；人员还校验通道长度和标定；限位新增窗口／周期校验，confidence与NMS仍缺校验。客户库不解析YAML，也不监听配置文件。人员／限位输出格式验证取决于warmup与后端通路，详见5.2～5.3；冰雪初始化无条件校验静态模型契约。

<a id="72-cpu-单帧检测主链"></a>
<a id="sub-7-3"></a>

### 7.3 CPU 单帧检测主链

```mermaid
flowchart TD
    I["主控调用detect：ImageData＋所需工况"] --> V{"通过本模块的前置检查？"}
    V -- 否 --> ERR["返回模块错误码；人员／限位可能保留旧值；冰雪清结果和连续计数"]
    V -- 是 --> GATE{"角度／周期／冰雪工况允许推理？"}
    GATE -- 否 --> SKIP["返回0；人员为空结果，限位可跳过或结窗<br/>冰雪作业跳帧清结果、保留相机号"]
    GATE -- 是 --> RGB["按模块检查执行路并组帧"]
    RGB --> PRE["evs_core：缩放、letterbox，保存逆映射参数"]
    PRE --> ROWS["三组业务：inferDetectionRows，严格单类YOLOX收行"]
    ROWS --> DEC["YoloXDecoder：行转Target；人员取≥0.05并逐路NMS"]
    DEC --> MAP["map_target_to_original：回到原图坐标"]
    MAP --> RULE{"执行本模块规则"}
    RULE -- 人员 --> P["人员地面定位、可选跨路合并、区域策略"]
    RULE -- 限位 --> H["选框、安装观察、更新窗口并按条件裁决"]
    RULE -- 冰雪 --> S["候选／NMS、自动工作面计量、三帧确认"]
    P --> OUT["填业务Result，返回0"]
    H --> OUT
    S --> OUT
    PRE -. "失败" .-> ERR
    ROWS -. "失败" .-> ERR
    S -. "推理／计量错误" .-> ERR
```

图为共性流程；人员先检查初始化、路数和至少一路非空数据，再取低 32 位时间戳做周期门控，执行路的图像格式及尺寸校验在门控之后。UnderLoad 的异步 on_frame 在人员引擎调用之前。限位先校验图像再执行角度／周期门控，冰雪不做周期门控，但图像校验后以is_working==1跳过。人员的空data路会跳过，所有路均空才拒绝；非空路非法或推理失败时整次返回错误。6139472历史三组业务错误均可能残留公开结果；6aaf99e 的冰雪 detect 返回非零时清结果及三帧计数，并要求连续3个有效超标推理帧才报警。人员／限位当前错误状态见4.4。客户框为原图像素左上点＋宽高，内部 `Target` 为归一化中心＋宽高。

<a id="73-人员多路与告警链路"></a>
<a id="sub-7-4"></a>

### 7.4 人员多路与告警链路

```mermaid
flowchart TD
    INPUT["2或3路图像＋同步工况＋zoom_ratio"] --> ASYNC["UnderLoad异步模式先on_frame：提交任务或读取缓存"]
    ASYNC --> PERIOD{"到人员检测周期？"}
    PERIOD -- 否 --> EMPTY["人员空结果、连续计数保持；异步仍可发布载荷缓存"]
    PERIOD -- 是 --> LOADZONE["UnderLoad同步模式计算足迹；异步模式读取缓存"]
    LOADZONE --> NEXT["下一非空人员路：RGB转BGR、左上letterbox、单类YOLOX"]
    NEXT --> BOX["分数≥0.05 → 按业务阈值逐路NMS → 原图像素框"]
    BOX --> SHADOW["shadow_input＋来源；位置保持未知"]
    BOX --> CONF{"达到业务置信度？"}
    CONF -- 是 --> CAL["按角色／最近倍率取标定：中心或脚点 → 地面米制坐标；NearLoad臂头可修正臂况"]
    CONF -- 否 --> MORE{"还有非空路？"}
    CAL --> CAND["保存候选；失败定位保持未知"]
    CAND --> MORE
    MORE -- 是 --> NEXT
    MORE -- 否 --> MERGE["默认逐路输出；编译开关可启用地面点合并"]
    MERGE --> POLAR["减任务参考点 → distance_m／angle_deg"]
    POLAR --> POLICY["未知只记录；作业区内命中累计达3次 → WARN"]
    POLICY --> OUT["展示／影子列表、平行相机数组、结果与告警"]
```

UnderLoad异步on_frame早于人员节流，跳过人员推理也可触发后台并返回载荷缓存；同步模式仍先受人员节流控制。载荷标定／模型先于人员引擎初始化；其分割模型不受人员warmup开关控制，也不在initialize做完整分割契约预热。JSON在initialize加载；图像分辨率、镜像、倍率及世界参考系必须与实际相机一致。未配置标定仍能出框；影子列表保持未知位置；没有跨帧跟踪。

<a id="74-限位窗口与最终裁决"></a>
<a id="sub-7-5"></a>

### 7.5 限位窗口与最终裁决

```mermaid
flowchart TD
    F[初始化与图像校验] --> L{已有锁存？}
    L -- 是 --> RESET{曾有效跌破start且现重入区间？}
    RESET -- 否 --> HOLD[回传锁存状态，decided真，不推理]
    RESET -- 是 --> CLEAR[清锁存，开始新轮]
    L -- 否 --> VALID{工况有效且角度至少start？}
    CLEAR --> VALID
    VALID -- 否 --> EMPTY[清窗口，空结果]
    VALID -- 是 --> HIGH{角度超过finish？}
    HIGH -- 是 --> EVIDENCE{有窗口观察？}
    EVIDENCE -- 否 --> UNKNOWN[Unknown加decided，不建立锁存]
    EVIDENCE -- 是 --> FINISH[依据缓存或末次观察结窗并锁存]
    HIGH -- 否 --> PERIOD{到周期？}
    PERIOD -- 否 --> SKIP[保持窗口，不推理]
    PERIOD -- 是 --> INFER[推理与安装观察，累计帧数和静止时间]
    INFER --> END{帧数或静止超时满足？}
    END -- 是 --> FINISH
    END -- 否 --> CURRENT[返回本帧观察，decided假]
```

最高置信度明确结果缓存与结窗锁存是两件事。缓存开关只影响结窗取证；锁存后需真实有效角度低于start再回到[start,finish]才能重开，详情及start=0边界见5.6.2。

<a id="75-冰雪候选与计量分流"></a>
<a id="sub-7-6"></a>

### 7.6 冰雪候选与计量分流

```mermaid
flowchart TD
    INPUT[初始化及图像校验] --> WORK{is_working等于1}
    WORK -- 是 --> SKIP[成功跳过并清计数，保留相机号]
    WORK -- 否 --> ROW[按RGB或BGR预处理／YOLOX／坐标还原裁剪]
    ROW --> SHADOW[正分合法候选供影子输出]
    ROW --> FILTER[类0正分且达到置信度后NMS]
    FILTER --> SURFACE[逐个NMS保留框独立提取稳定工作面]
    SURFACE --> HSV[工作面内颜色纹理／质量检查／面积计量]
    HSV --> OUT[返回有效对象最大比例，连续三帧超标才WARN]
```

无业务对象提前返回NO_RESULT；有业务对象但计量全部无效为MATCH、比例-1。错误清结果与计数，成功推理帧的比例-1不会同时WARN。普通runtime不执行真实模型，脚本runtime提供合成正分及异常路径。

<a id="76-日志与时间"></a>
<a id="sub-7-7"></a>

### 7.7 日志与时间

```text
ALOG宏 → alg_log_emit（1024字节同步格式化） → 宿主回调
backend计时：run前 → run → 获取SDK输出 → 解析 → 结束
detect总时间：图像检查＋预处理＋backend计时＋业务判定＋日志等
```

没有内建总链路P50/P95、FPS、超时或取证；性能验收应由宿主另计墙钟时间，并说明是单路还是一次多路合并调用。

<a id="十一典型接入与验证场景"></a>
<a id="sub-7-8"></a>

### 7.8 典型接入与验证场景

<a id="111-场景一主机stub最小人员调用"></a>
<a id="sub-7-8-1"></a>

#### 7.8.1 场景一：主机stub最小人员调用

把以下程序保存为宿主工程的 `main.cpp`。模型路径从命令行传入，库由8.8的CMake链接。该调用已用本版构建树包、安装 SDK 与 stub 验证，输出成功空结果；真实人员模型适配见7.8.2。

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
    evs::person::PersonNearLoadDetector detector;
    const auto init_status = detector.initialize(config);
    if (init_status != 0) {
        std::cerr << "initialize=0x" << std::hex << init_status << '\n';
        return 2;
    }

    std::vector<uint8_t> pixels(64 * 64 * 3, 128);
    evs::person::ImageData image;
    image.data = pixels.data();
    image.width = 64;
    image.height = 64;
    image.channels = 3;
    image.timestamp_ms = 1000;
    evs::person::ImageData absent;
    evs::person::WorkingCondition condition;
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

无图像的路传空 `ImageData`；实际图像缓冲保持到 `detect()` 返回。告警读取 `alert_level`，返回值只表示调用是否成功。完整编译、运行命令见8.8。

<a id="112-场景二接入真实人员模型"></a>
<a id="sub-7-8-2"></a>

#### 7.8.2 场景二：接入真实人员模型

先用真实SDK配置构建，确认没有落到stub；准备单类YOLOX模型，核对输入尺寸、BGR模型输入及左上letterbox，输出需匹配[R,6]或[1,R,6]且网格行数正确。宿主仍提供RGB24／灰度，由库转BGR。旧80类／多头模型不能再按旧接口行为使用；入库person.rknn的单类元数据虽与当前方向一致，仍需板端数值与精度验收。

构建时开启EVS_WITH_OPENCV，并在7.8.1的initialize前填入相机号和各自的标定路径，例如：

```cpp
config.camera_config.video_channel = {0, 1, 2};
config.calibration_config.telephoto_left = "calibration/left.json";
config.calibration_config.telephoto_right = "calibration/right.json";
config.calibration_config.boom_zoom_calibrations = {
    {1.f, "calibration/boom_1x.json"},
    {5.f, "calibration/boom_5x.json"},
    {30.f, "calibration/boom_30x.json"}
};
```

每次detect前再设置 `condition.zoom_ratio` 为实际倍率，0表示未知。配置必须使用实际存在的文件。三种任务都须把标定世界坐标统一到车体参考系，并按5.5验证距离、方向、区域内／外及连续三次触发。未使用的角色可不提供图像；左右标定路径仍须配对。

默认保留各路目标，按平行来源数组显示；若启用跨路合并，先处理5.5.4已复现缺陷。Python探针用于单独模型／标定联调，不能替代C++真实模型正例验证。

<a id="113-场景三限位窗口接入"></a>
<a id="sub-7-8-3"></a>

#### 7.8.3 场景三：限位窗口接入

使用`evs::height_limit::LimitStatusConfig`与`evs::height_limit::WorkingCondition`，输入紧凑RGB／灰度，提供合理递增图像时间戳。返回0后分别处理inferred、本帧detections、decided、switch_state与alert_level；抽帧跳过不等于未安装，角度超窗可不推理而结窗。最终Unknown不按Wrong／NotInstalled自动报警。

有框分类需OpenCV且需独立带标签ROI测试；正确／错误安装、低对比、模糊、方向偏转和孔位置偏差应分别验收。窗外不推理，窗内按detect_period_ms限频；初始化AlgorithmConfig决定角度、次数及超时。默认缓存明确观察，但最终状态可不对应本帧框，宿主需按锁存的decided处理；仅真实有效角度跌破start再入窗重开，不是每次decided真都代表新一轮；基本臂和失败帧处置仍须确认。

<a id="114-场景四冰雪接入"></a>
<a id="sub-7-8-4"></a>

#### 7.8.4 场景四：冰雪接入

开启OpenCV并验证真实runtime；以 `WinchSnowConfig` 绑定一个0～254相机号，一实例一路，主副卷扬各建实例。改用 `detect(image,condition,result)`；图像合法且is_working恰为1时成功跳帧，0时检测。宿主负责可靠工况、重试及告警锁存；成功无告警也可能只是跳帧，不能当作已完成冰雪检查。

公开比例是有效对象最大值，前两帧达到阈值仍未确认告警；配置模型input_bgr时仍给API传RGB24。`snow_detections` 用于观察卷扬候选。若现场必须逐卷扬显示比例／有效性，目前公开接口信息不足，需要补充契约后实现。

<a id="115-场景五现场标定和离线误差对照"></a>
<a id="sub-7-8-5"></a>

#### 7.8.5 场景五：现场标定和离线误差对照

最小操作顺序：启动 `code/ground_app.py`，导入固定机位照片，标记4个不共线地面点并填写实测坐标／单位，计算单应后导入同分辨率人员图，手工点击脚底接地点并填写独立真值。GUI不自动检测人员；自动框脚点由顶层RKNN探针提供。

C++可通过CalibrationConfig显式加载导出的four_point_ground JSON；各相机及臂头倍率要分别采集标定，不能复制同一JSON代替。使用Python `code/` 完成内参、raw／calibrated四点和独立真值统计。记录分辨率、是否镜像、畸变参数、世界单位与参考点，外推点与地平线附近单独标记。可比较方法差值，但方法差值不是对真实距离的精度。

当前库没有旧OfflineEvaluator或mAP CLI；检测模型现场精度需独立人工标注数据与另外的评测流程。文件中的历史RMS、模型自产标注或合成测试都不能替代现场真值。

<a id="116-场景六新增业务与模型格式"></a>
<a id="sub-7-8-6"></a>

#### 7.8.6 场景六：新增业务与模型格式

复用业务目录的客户头／PIMPL／版本／Config／CMake组织，新增模块号、模型验证和实际边界测试。无需恢复旧插件登记，直接链接core；但若功能需要新的输出形式，先明确是扩展显式单张量收行还是通用80类兼容解码，避免误把一个通路的能力套到另一个。

增加参数时保证它确实参与计算，并让非法更新不改变旧状态。公开结果应区分检测存在性、计量有效性和报警，提前决定多路来源标记与未知值。构建验证应覆盖有／无OpenCV、日志单份状态、安装消费者及模块包，以及真实模型至少一种正例。

<a id="八编译构建体系"></a>
<a id="sec-08"></a>

## 8. 编译构建与部署

<a id="sub-8-1"></a>

### 8.1 目标、版本与链接

`evs_core` 包含RKNN后端、预处理、decoder和静态嵌入的ALOG，不再生成 `libevs_tool` 或交付独立libalog。默认主机stub全量安装含五类运行库：core、三组业务及rknnrt；真实SDK配置不安装RKNN运行库。构建树仍生成内部libalog.a，但不安装、不导出。

根CMake在project()加载工具链后设置C++17；b88b8bd曾用指定C++11的工具链验证最终仍生成C++17命令，本轮相关逻辑保留，未重复该探针。

版本和 SONAME 对应为 core 1.0.0.0（1）、person 2.0.0.0（2）、height 4.0.0.0（4）、snow 3.0.0.0（3）。四份版本头由 `cmake/version.h.in` 生成并安装。业务 ABI 变化见 9.1。

完整安装SDK和构建树均支持 `find_package(edgevision CONFIG REQUIRED)`，导出core与三个业务目标，stub配置另导出rknnrt；`edgevision::alog` 已删除。按模块tar包刻意不包含全仓CMake包，应手工指定include／lib，或使用完整SDK。导出头路径仍硬写include，自定义 `CMAKE_INSTALL_INCLUDEDIR` 可能失配；构建树包有源码／build绝对路径，不能按安装SDK迁移。[安装与导出](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:271)

| 配置 | 依赖和搜索路径 |
| --- | --- |
| 主机stub | 业务→core；core内嵌ALOG并依赖rknnrt；core安装RUNPATH为 `$ORIGIN` |
| 真实SDK | SDK头和runtime为core私有依赖，不导出编译机SDK路径；core不写SDK RPATH，宿主负责运行库搜索路径 |
| OpenCV | height 穿孔及 snow 计量需要 core/imgproc，person 要求 core/calib3d/imgproc/imgcodecs。主机 OpenCV 加打包的验证结果见 8.3 |

core与业务默认隐藏内部ELF符号，公共类和函数用 `types.h` 中的EVS_API导出；原export.h已删除。`decode_flat6` 没有旧decode_person别名。Windows自动导出变量仍设置在函数作用域，未构建Windows，不能保证生效。

<a id="sub-8-2"></a>

### 8.2 现行选项与依赖

| 选项／变量 | 现行语义 |
| --- | --- |
| `BUILD_TESTING` | 默认 ON，注册无 OpenCV 的 5 个或 OpenCV 的 6 个 C++ 测试。冰雪 CLI 另需启用冰雪示例、非交叉编译、存在 `rknnrt` 桩 target 且找到 Python3 解释器。启用交付打包且找到 Python3 时再注册 `test_delivery_packaging`。OFF 跳过测试注册 |
| `EVS_WITH_OPENCV` | 默认OFF；ON启用冰雪计量、限位穿孔、人员地面标定及载荷足迹轮廓／几何链路 |
| `EVS_EXPORT_LOAD_AREA_MASK` | 默认ON；控制将载荷分割掩膜复制到公开结果，不改变结果类型定义 |
| 日志构建 | 固定PIC静态归档内嵌core；EVS_ALOG_STATIC已删除，旧-D参数不再控制配置 |
| `RKNN_API_LIB` | 真实runtime文件；可用同名环境变量 |
| `RKNN_API_LIB_DIR` | 不给完整库路径时搜索rknnrt/rknn_api |
| `RKNN_API_INCLUDE_DIR` | 真实SDK头目录 |
| `OpenCV_DIR` | 含OpenCVConfig.cmake的配置目录；显式-D优先于同名环境变量，库与示例应选同一套 |
| `EVS_OPENCV_DIR`／`EVS_OPENCV454_DIR` | 前者为build.sh的配置目录别名；后者由脚本／示例尝试展开安装前缀，直接配置业务模块时不保证相同展开行为 |
| `EVS_OPENCV_INCLUDE/CORE/IMGPROC` | 限位或冰雪业务库启用 OpenCV 时，三个环境变量同时定义可代替该库的 `find_package`。人员库和示例按各自 CMake 查找 OpenCV |
| `EVS_BUILD_EXAMPLES` | 默认 OFF。ON 时纳入 6 个限位、4 个人员及 1 个冰雪示例，需 OpenCV 图像读写依赖 |
| `EVS_ENABLE_DELIVERY_PACKAGING` | 默认 OFF。ON 时纳入限位和冰雪示例并注册交付 ZIP 目标。要求 `EVS_WITH_OPENCV=ON`、OpenCV ≥ 4.5.4、主机 `patchelf` 与 `readelf` 或 `llvm-readelf` |
| `EVS_DELIVERY_OUTPUT_DIR` | ZIP 输出目录默认是构建目录下的 `deliverables/`。可指定绝对路径，相对值以 `-B` 指定的目录为基准。输出目录须位于 `delivery-build/`、`delivery-stage/` 和 `delivery-inputs/` 之外 |
| `EVS_PERSON_MERGE_MULTI_CAMERA` | 默认OFF；开启人员跨路地面点分组融合 |
| `EVS_HEIGHT_LIMIT_RESULT_BUFFER` | 默认ON；缓存明确安装判定，关闭则用末次观察 |
| `CLANG_FORMAT` | 指定检查程序；没有可执行程序就不创建check-format |

人员OpenCV分支单独find_package要求core/calib3d/imgproc/imgcodecs，因此仅指定旧EVS_OPENCV_*三个环境变量不足以保证全仓依赖配置完整。

任一 RKNN_API_* 有值即进入真实SDK分支；未找到库变量或缺头目录时配置失败。直接给不存在的完整库路径可能到链接阶段才报错，配置通过不证明SDK路径有效。三个值全部未设置时自动用stub，并打印 `No RKNN SDK given`。stub只保证SDK接口存在，会扫描模型字节marker区分普通检测与SAM，但不验证／执行真实模型；后端仍要求路径存在且文件非空。[SDK选择](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:144)

真实SDK分支也会默认创建同一批使用占位模型的测试；它们不是硬件模型测试，板端构建应设 `BUILD_TESTING=OFF`。

旧 `EVS_BACKEND=mock/x86/onnx` 不会切换运行时；旧 `EVS_BUILD_SHARED=OFF` 也不会产生core／业务静态归档。继续使用旧命令即使配置结束，也可能只是带未使用变量的默认stub构建。

<a id="sub-8-3"></a>

### 8.3 固定提交的构建验证

**cb5fd06（2026-11-29）。** 从固定提交导出独立快照。主机使用 GNU C++ 13.3.0、CMake 3.28.3、OpenCV 4.6.0 与仓库 RKNN stub。交叉构建使用本机 RK3576 Buildroot SDK 的 AArch64 GNU 工具链、OpenCV 4.9.0 和 SDK 中的 RKNN 头及运行库。

| 执行项 | 实测 |
| --- | --- |
| Release，无 OpenCV | 全量构建成功，CTest **5/5**。原 `package-modules` 目标生成三份模块 tar.gz |
| Release，OpenCV、全部示例与交付打包 | 全量构建成功，11 个普通示例可执行文件，CTest **7/8**。唯一失败为 `test_load_area` 的第 305、307、312、341、358、359 行，与 `aa67258` 一致 |
| `test_delivery_packaging` | 通过。覆盖打包开关、两个单独目标和合并目标、ZIP 内容、解包重编、stub 运行、输出目录覆盖及替换模型。验证配置后移除替换模型或故意引入编译错误时，冰雪打包目标会清理同日旧包 |
| 冰雪示例完整回归 | 启用 `--build-checks` 和 `--temporal-runtime`，**11/11**，无跳过 |
| 安装 SDK 与外部宿主 | 按 8.8 安装本次 OpenCV 构建，编译并运行 7.8.1 的最小人员宿主，返回 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff` |
| AArch64 交付 | 生成两份 ZIP，解压后分别按包内 CMake 重编，6 个限位示例和 1 个冰雪示例均生成 AArch64 ELF |
| ZIP 与 ELF 复核 | x86-64 和 AArch64 共 4 份 ZIP 均通过完整性检查。每种架构的限位包为 31 个文件、11 个 ELF，冰雪包为 16 个文件、6 个 ELF。归档成员与暂存 ELF 内容一致，均为对应架构的 ELF64，搜索路径采用 `$ORIGIN`。包内无 RKNN runtime 和 glibc shim，外部依赖清单均列出 `librknnrt.so` |

测试日志和生成物位于本机临时目录 `/tmp/edgevision_cb5fd06_audit.VhxehY`。主机日志为 `default-ctest.log`、`delivery-ctest.log` 和 `snow-full.log`。交叉构建、解包重编和 ELF 检查分别见 `rk3576-package.log`、`cross-rebuild/` 和 `package-elf.log`。外部宿主复核见 `/tmp/edgevision_doc_host.edi5c1e7/host.log`。交叉验证止于打包、ELF 与重编，板端装载、默认 RK3588 模型在 RK3576 的兼容性和真实推理仍待设备验证。

```bash
EVS_AUDIT_ROOT="$(mktemp -d /tmp/edgevision-cb5fd06.XXXXXX)"
EVS_SRC="$EVS_AUDIT_ROOT/source"
mkdir -p "$EVS_SRC"
git -C /home/tronlong/lyp/code/edgevision archive cb5fd0627919617c0ea66d53c28faa02eca8dfd4 |
  tar -x -C "$EVS_SRC"

cmake -S "$EVS_SRC" -B "$EVS_AUDIT_ROOT/default" -DCMAKE_BUILD_TYPE=Release
cmake --build "$EVS_AUDIT_ROOT/default" -j4
ctest --test-dir "$EVS_AUDIT_ROOT/default" --output-on-failure
cmake --build "$EVS_AUDIT_ROOT/default" --target package-modules -j4

EVS_BUILD="$EVS_AUDIT_ROOT/delivery"
cmake -S "$EVS_SRC" -B "$EVS_BUILD" -DCMAKE_BUILD_TYPE=Release \
  -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON -DEVS_ENABLE_DELIVERY_PACKAGING=ON
cmake --build "$EVS_BUILD" -j4
CMAKE_BUILD_PARALLEL_LEVEL=4 ctest --test-dir "$EVS_BUILD" --output-on-failure
python3 "$EVS_SRC/examples/winch_snow/tests/test_demo.py" \
  --demo "$EVS_BUILD/examples/winch_snow/winch_snow_basic" \
  --source "$EVS_SRC" --package-dir "$EVS_BUILD/cmake" \
  --temporal-runtime "$EVS_BUILD/tests/winch_runtime/Release" --build-checks -v
```

**历史验证（aa67258，2026-11-24）。** 从固定提交导出独立快照，主机使用 GNU C++ 13.3.0、CMake 3.28.3、OpenCV 4.6.0 和仓库 RKNN stub。

| 执行项 | 实测 |
| --- | --- |
| Release，无 OpenCV | 全量构建，CTest **5/5** |
| Release，OpenCV 及全部示例 | 全量构建，11 个示例可执行文件。CTest **6/7**，唯一失败为 `test_load_area`，仍是第 305、307、312、341、358、359 行的六条断言 |
| 冰雪示例完整回归 | 带 `--build-checks` 和 `--temporal-runtime`，**11/11**，无跳过 |
| 冰雪库链接 | OpenCV 主机产物的 ELF 确认 `libwinch_snow.so.3` 依赖 `libevs_core.so.1` 及 OpenCV core、imgproc；符号表包含四个现行 API |
| MobileSAM 分割示例 | 合成图与标记模型跑通，输出叠加图、并集掩膜和 JSON。确认读到 YAML 的 0.88，另用 CLI 覆盖为 0.80。两次均返回空区域，只覆盖参数与输出路径 |
| 并发统计脚本 | `bash -n`、帮助和非法核掩码拒绝均通过。用替身进程验证 `both` 的 6 次调用、`split --no-out` 的 7 次调用均收到核掩码 3，且从 JSON／日志得到预设均值 |
| 并发脚本与真实示例程序 | 用 aa67258 的主机 stub 构建和合成输入运行 `both`、`split`、`both --no-out`，子任务分别为 6/6、7/7、6/6。设置两帧时，UnderLoad 等待缓存路径记录了第三帧。复用目录再送入坏图，三个子进程均退出 2，脚本退出 0 并仍显示旧 JSON 数据。对照日志（本机临时路径 `/tmp/evs-bench-actual-host.ucgpoT`） |
| 人员示例交叉构建 | RK3576 Buildroot SDK 生成 4 个 aarch64 示例，包括 `person_segment_batch`。四个 ELF 都声明 `libglibc238_compat.so`，脚本完成后的产物目录均缺这份库。交叉构建日志（本机临时路径 `/tmp/edgevision-aa67258.0tqG28/person-cross.log`） |
| 外部最小人员宿主 | 7.8.1 的宿主源码与 8.8 的 `find_package` 示例使用默认构建树、OpenCV 安装 SDK 分别编译运行，两次均返回 `status=0`。宿主复核日志（本机临时路径 `/tmp/edgevision-sdk-doc-recheck.aAq1lN`） |
| 竖屏 Qt 工具 | 本机配置缺 Qt5；使用 RK3576 Buildroot SDK 交叉构建成功，`file` 确认主程序和 `dc_tests` 为 aarch64 ELF。未执行板端触摸或测试程序 |

本次测试日志位于 aa67258 验证目录（本机临时路径 `/tmp/edgevision-aa67258.0tqG28`）。真实模型、NPU 核绑定效果、现场触摸和相机未执行。固定提交的主机复现命令如下，SDK 配置沿用本节的竖屏构建方式。

```bash
EVS_AUDIT_ROOT="$(mktemp -d /tmp/edgevision-aa67258.XXXXXX)"
EVS_SRC="$EVS_AUDIT_ROOT/src"
mkdir -p "$EVS_SRC"
git -C /home/tronlong/lyp/code/edgevision archive aa672582e118c0ccb2e5aa839d24f62590ef848e | tar -x -C "$EVS_SRC"

cmake -S "$EVS_SRC" -B "$EVS_AUDIT_ROOT/default" -DCMAKE_BUILD_TYPE=Release
cmake --build "$EVS_AUDIT_ROOT/default" -j4
ctest --test-dir "$EVS_AUDIT_ROOT/default" --output-on-failure

cmake -S "$EVS_SRC" -B "$EVS_AUDIT_ROOT/opencv" -DCMAKE_BUILD_TYPE=Release \
  -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "$EVS_AUDIT_ROOT/opencv" -j4
ctest --test-dir "$EVS_AUDIT_ROOT/opencv" --output-on-failure
# 上一条含 test_load_area 失败，可继续运行冰雪完整回归。
python3 "$EVS_SRC/examples/winch_snow/tests/test_demo.py" \
  --demo "$EVS_AUDIT_ROOT/opencv/examples/winch_snow/winch_snow_basic" \
  --source "$EVS_SRC" --package-dir "$EVS_AUDIT_ROOT/opencv/cmake" \
  --temporal-runtime "$EVS_AUDIT_ROOT/opencv/tests/winch_runtime/Release" --build-checks -v
```

**历史验证（6aaf99e，2026-11-19 至 20）。** 以下安装、打包、独立 SDK、交叉构建和载荷诊断记录按原提交解释。当时的 `/tmp/edgevision_6aaf99e_audit.LLQHtU` 已不在本机，历史日志以文件名标识。

| 执行项 | 实测 |
| --- | --- |
| 默认 Release，无 OpenCV | 全量构建成功，CTest **5/5** |
| Release，OpenCV 及全部示例 | 全量构建成功，共 10 个示例。CTest **6/7**，唯一失败为 `test_load_area` |
| 冰雪完整示例回归 | **11/11**，无跳过。7 项运行检查和 4 项构建／资源检查 |
| 安装和 ABI | 完整 SDK 安装、3 个 x86_64 模块 tar 包生成成功。检查 ELF SONAME 和五个现行检测类的导出签名。各模块包只含对应业务头／库和核心组件，包名沿用根版本 1.0.0.0 |
| 外部最小人员宿主 | 抽取 7.8.1 与 8.8 的代码，仅链接业务目标。构建树包、已安装 SDK 及搬迁到含空格路径的 SDK 均编译运行，输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff` |
| 业务交叉构建 | RK3576 SDK 配套真实 RKNN 开发头和运行库，三个脚本编译 10 个 aarch64 示例。ELF 和暂存目录核对确认限位、人员缺 compat 文件。产物与模型身份见 6.2 |
| 业务模块独立重建 | 三组独立 CMake 仅使用已装 SDK 时均因缺少 `alg/alog.h` 编译失败。冰雪追加源码树的日志头路径后成功，详见 8.8 |
| 竖屏标定 | 主机原生配置缺 Qt5。用本地 RK3576 Buildroot SDK（Qt 5.15.11、OpenCV 4.9.0、GStreamer 1.22.9）执行脚本交叉编译，产出两个 aarch64 ELF（主程序与 `dc_tests`）。未运行这两个目标程序 |

组合配置设置 `EVS_WITH_OPENCV=ON`、`EVS_PERSON_MERGE_MULTI_CAMERA=ON`、`EVS_EXPORT_LOAD_AREA_MASK=OFF`、`EVS_HEIGHT_LIMIT_RESULT_BUFFER=OFF`、`EVS_BUILD_EXAMPLES=OFF`。全量构建成功，CTest **5/6**，同一 `test_load_area` 的六条断言仍失败。这是组合配置结果，真实人员融合、载荷或限位性能未实测。组合配置 CTest（历史日志 `variant-ctest.log`）

原 `test_load_area` 的失败行是 305、307、312、341、358、359。独立测试副本重用本版编译对象，打印出臂况用例 base、raised、luffed 均为 `area_too_small`，面积约 0.01404 m²，配置默认下限为 0.2 m²。仅将该测试副本的面积下限设为 0，结果为 `ok`、退出 0。6aaf99e 原版 CTest 结果为 6/7。默认 CTest（历史日志 `default-ctest.log`）、OpenCV CTest（历史日志 `opencv-ctest.log`）、载荷诊断（历史日志 `load-area-probe/diagnostic.log`）、单变量结果（历史日志 `load-area-probe/min-zero.log`）

主机库和示例使用 vendored 或隔离脚本 RKNN stub。测试覆盖相交框分别计量、三帧时序、配置覆盖和重新构建时的资源更新。有真实模型内容的文件也未在真实 SDK 上执行。示例完整回归（历史日志 `demo-full.log`）、外部宿主（历史日志 `document-host.log`）、交叉构建（历史日志 `portrait-aarch64.log`）

```bash
EVS_AUDIT_ROOT="$(mktemp -d /tmp/edgevision-audit.XXXXXX)"
EVS_SRC="$EVS_AUDIT_ROOT/src"
EVS_WORK="$EVS_AUDIT_ROOT/build"
mkdir -p "$EVS_SRC"
git -C /home/tronlong/lyp/code/edgevision archive 6aaf99e2e323e825e7f949d93e2a8d4a40d5080d | tar -x -C "$EVS_SRC"

cmake -S "$EVS_SRC" -B "${EVS_WORK}_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_WORK}_default" -j4
ctest --test-dir "${EVS_WORK}_default" --output-on-failure

cmake -S "$EVS_SRC" -B "${EVS_WORK}_opencv" -DCMAKE_BUILD_TYPE=Release \
  -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_WORK}_opencv" -j4
ctest --test-dir "${EVS_WORK}_opencv" --output-on-failure
# 上一条含 test_load_area 失败，在 shell 中继续执行以下命令。
python3 "$EVS_SRC/examples/winch_snow/tests/test_demo.py" \
  --demo "${EVS_WORK}_opencv/examples/winch_snow/winch_snow_basic" \
  --source "$EVS_SRC" --package-dir "${EVS_WORK}_opencv/cmake" \
  --temporal-runtime "${EVS_WORK}_opencv/tests/winch_runtime/Release" --build-checks -v
cmake --install "${EVS_WORK}_opencv" --prefix "${EVS_WORK}_sdk"
cmake --build "${EVS_WORK}_opencv" --target package-modules -j4
```

竖屏工具用本地 SDK 复现时，将 `TOOLCHAIN_ENV` 指向 SDK 的 `environment-setup`，设置独立 `BUILD_DIR` 后执行 `bash "$EVS_SRC/tools/distance_calibration_demo_portrait/build.sh"`。SDK 自带工具链文件按脚本规则从 `SDK_PATH` 解析。

**历史主机验证（7d47290，2026-11-17）**：GNU C++13.3.0、CMake3.28.3、OpenCV4.6.0；固定Git对象导出至`/tmp/edgevision_audit_7d47290`，采用vendored／隔离脚本runtime。默认Release全量构建及CTest **5/5**；OpenCV＋10示例全量构建成功，CTest **6/7**。唯一失败`test_load_area`的305、307、312、341、358、359行，共六断言；其余types、snow、height、person、person_calibration、snow_example通过。不得记成当前全绿，也不将此失败自动解释为真实模型故障。

```bash
mkdir -p /tmp/edgevision_audit_7d47290
git -C /home/tronlong/lyp/code/edgevision archive 7d472900f790e1bf7abe0ada2ce82108b533b3c8 | tar -x -C /tmp/edgevision_audit_7d47290
cmake -S /tmp/edgevision_audit_7d47290 -B /tmp/edgevision_7d47290_default -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/edgevision_7d47290_default -j4
ctest --test-dir /tmp/edgevision_7d47290_default --output-on-failure
cmake -S /tmp/edgevision_audit_7d47290 -B /tmp/edgevision_7d47290_opencv -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build /tmp/edgevision_7d47290_opencv -j4
ctest --test-dir /tmp/edgevision_7d47290_opencv --output-on-failure
python3 /tmp/edgevision_audit_7d47290/examples/winch_snow/tests/test_demo.py --demo /tmp/edgevision_7d47290_opencv/examples/winch_snow/winch_snow_basic --source /tmp/edgevision_audit_7d47290 --package-dir /tmp/edgevision_7d47290_opencv/cmake --temporal-runtime /tmp/edgevision_7d47290_opencv/tests/winch_runtime/Release --build-checks -v
```

冰雪示例完整补充回归 **9/9、无跳过**，覆盖资源更新、自定义构建目录／模型替换、YAML颜色和15帧序列等；build.sh以主机工具链及stub SDK模拟。后端独立数值探针通过：有限越界概率钳值、tw/th=±1000钳到[-20,20]、非有限拒绝、flat6分数钳值及显式80类形状接受；不是实际RKNN执行。Qt标定工具独立配置在find_package(Qt5)失败，缺Qt5Config.cmake，未编译或运行dc_tests。clang-format未找到，未执行格式检查；真实SDK、NPU、相机、现场精度、持续性能、交叉部署及ABI混用未验证。

**7d47290 载荷失败定向诊断**：复用 7d47290 的生产对象，单独编译/tmp测试副本打印reason／area；原fixture的base、raised、luffed均为area_too_small，面积0.0140422500m²，原六断言失败。仅在该fixture设置min_area_m2=0后全部ok、退出0。80×80掩膜外轮廓跨度79、单应.01m/px，基础面积.6241m²，再按h17m／Cz20m缩放得到.01404225m²，小于默认.2。证实fixture与面积下限冲突，不证明生产修复或真实几何精度。原源码、快照与生产对象均未改；临时脚本`/tmp/ev_fixture_probe.py`，日志`/tmp/ev_person_fixture_probe/{diagnostic,fixture_min0}.log`。

**7d47290 安装与外部宿主**：OpenCV完整SDK安装及package-modules三个tar包生成成功；包名采用根版本1.0.0.0，内部业务SONAME按各模块版本。抽取当时 7.8.1 的代码，用安装SDK的find_package编译／运行，输出`status=0 display=0 shadow=0 alert=0 camera=0xffffffff`；只证明stub接入链路。未重跑SDK搬迁或真实SDK打包。

**仓库测试覆盖缺口**：tests中未直接覆盖segment_auto、异步刷新／取消／过期或独立臂头模型。本次第二轮补充独立主机探针，范围见下；这些探针未加入仓库CTest，不把其它CTest通过项当作这些新增路径的证据。

**第二轮补查（同一7d47290，2026-11-17）**：针对第一轮主要靠源码判断的人员路径，另执行以下探针。原产品源码／测试未改，CTest结果仍为5/5及6/7，以下不计入CTest数量。

| 补充执行 | 实际结果 | 仍不能推出的结论 |
| --- | --- | --- |
| 公开UnderLoadDetector，固定调试掩膜及主机零分runtime | 首次INFERRING后建立VALID；context_valid=false保留旧区域；仅换zoom仍复用；无效高度重推失败保留旧区域并标STALE；is_working=0清缓存；恢复重建；超龄且禁止新任务时EMPTY＋2m回退；release／重新初始化通过 | 未验证真实SAM延迟、竞争压力、在SDK阻塞期间取消、资源耗尽或长期并发 |
| segment_auto＋隔离合成正分runtime，点阵2×2 | token1正分掩膜经重复框NMS后保留1个并恢复640×480；质量分恰等于阈值被拒；auto_max_masks=0为空；预置取消返回cancelled；release后sam_not_ready | fixture仅给固定掩膜与分数，未验证真实模型、非有限logit、任意多目标、默认16×16持续性能或推理中途取消 |
| LoadAreaEngine白盒初始化失败 | 第一份标定成功、第二份文件缺失时返回0x4002但仍留1份models_；调试掩膜缺失也留已加载标定；显式release后清空 | 不证明永久泄漏；没有覆盖所有异常分配点 |
| NearLoad独立臂头模型 | 主模型可读而臂头模型文件缺失，返回0x00046001；改为有效stub后重试初始化成功、释放成功 | 只覆盖装配／文件失败及重试，不证明两模型真实输出、不同尺寸和NPU切核正确 |

探针源码为`/tmp/ev_person_runtime_probe.cpp`、`/tmp/ev_auto_probe.cpp`、`/tmp/ev_rollback_probe.cpp`，结果分别为同名前缀`.log`。自动分割fixture在`/tmp/ev_auto_runtime/`：复制vendored stub，仅把token1质量设为.95、正方形掩膜移到token1，以LD_LIBRARY_PATH隔离加载。原vendored stub只有token0含正方形，而auto只取1～3，不能用原stub的旧框提示测试替代自动模式正例。探针通过仍不表示新增业务已做现场验收。

以下各段为注明提交的历史记录，不能替代上述本轮结果。

**2026-11-15历史冰雪分支5d1766e实测**：GNU13.3、CMake3.28.3、OpenCV4.6，使用vendored／隔离脚本RKNN runtime。两组Release全量构建成功，无OpenCV CTest **4/4**，OpenCV＋10个示例 CTest **6/6**。覆盖颜色顺序字节、零分过滤、多对象最大有效比例、工作面边界和分母、暗歧义、质量门、连通块、三帧与生命周期；部分为直接编入私有实现的合成图测试，非真实模型或板端验收。当时5d1766e分支无test_load_area，6/6不表示当前或人员历史分支的失败已修复。

下列命令以自选验证根目录保存固定提交快照及独立构建。目录位置不属于接口契约；提交号、选项和测试范围才决定复现对象。历史独立探针未全部入库，其运行记录按原日期保留，不以目录存在与否作为正确性证明。

```bash
EVS_AUDIT_ROOT="${EVS_AUDIT_ROOT:-$HOME/edgevision-validation}"
mkdir -p "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e"
git -C /home/tronlong/lyp/code/edgevision archive 5d1766e222dec08c49f57352f00a5c881c3a5302 | tar -x -C "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e"
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e" -B "${EVS_AUDIT_ROOT}/edgevision_5d1766e_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_AUDIT_ROOT}/edgevision_5d1766e_default" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_5d1766e_default" --output-on-failure
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e" -B "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv" -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv" --output-on-failure
```

**补充示例回归（5d1766e）**：直接启用--build-checks及--temporal-runtime，完整 **9/9通过、无跳过**；包含7项运行检查（新增RGB/BGR YAML映射、15帧时序等）和2项构建检查（资源更新不重链、自定义目录／替换模型）。build.sh检查以主机工具链和stub SDK模拟，不能称为真实交叉构建通过。

```bash
python3 "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e/examples/winch_snow/tests/test_demo.py" \
  --demo "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv/examples/winch_snow/winch_snow_basic" \
  --source "${EVS_AUDIT_ROOT}/edgevision_audit_5d1766e" \
  --package-dir "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv/cmake" \
  --temporal-runtime "${EVS_AUDIT_ROOT}/edgevision_5d1766e_opencv/tests/winch_runtime/Release" \
  --build-checks -v
```

该5d1766e历史轮次未验证真实SDK／NPU、交叉部署、精度、持续性能、相机、UI或跨工具链ABI，未做clang-format。以下仍为历史记录。

**6139472历史实测（2026-11-06）**：GNU13.3、CMake3.28.3、OpenCV4.6，使用vendored stub。两组Release全量编译成功，无OpenCV CTest **5/5通过**，OpenCV＋9示例 CTest **5/6通过**。失败项test_load_area有6个断言（252、254、259、288、305、306行），不能记成6/6。

```bash
# 从固定Git对象取快照，避免把当前工作树当作历史人员分支
mkdir -p "${EVS_AUDIT_ROOT}/edgevision_audit_6139472"
git -C /home/tronlong/lyp/code/edgevision archive 61394725f7920ad8f74698ab831227e77caad7eb | tar -x -C "${EVS_AUDIT_ROOT}/edgevision_audit_6139472"
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_6139472" -B "${EVS_AUDIT_ROOT}/edgevision_6139472_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_AUDIT_ROOT}/edgevision_6139472_default" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_6139472_default" --output-on-failure
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_6139472" -B "${EVS_AUDIT_ROOT}/edgevision_6139472_opencv" -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_AUDIT_ROOT}/edgevision_6139472_opencv" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_6139472_opencv" --output-on-failure
cmake --build "${EVS_AUDIT_ROOT}/edgevision_6139472_default" --target package-modules
```

**失败根因与独立验证**：新增臂况用例的80×80掩膜外轮廓跨度79像素，0.01m/像素单应下z=0面积0.6241m²；Cz=20m、h=1.5+20−4.5=17m，垂直足迹面积0.6241×(1−17/20)²=**0.01404225m²**，低于默认min_area_m2=0.2。因此base／raised／luffed均返回area_too_small，后续空多边形比较继续失败。在独立测试副本只为boom_mask_config设置min_area_m2=0.0、复用原生产对象，测试退出0；这确认fixture与面积规则冲突，不能据此判闭式公式失效。原版未修，仍为5/6。历史诊断与对照日志分别名为diagnostic.log和fixture_min0.log，独立探针未入库；CTest日志可在复现构建目录的Testing/Temporary/LastTest.log查看。

**冰雪定向探针实测**：预置MATCH／WARN、1个候选、ratio=.75、camera=99、time=42；未初始化0x00081007、就绪空图0x00081002、首次模型契约失败0x00082003均原样保留。普通stub模型640输入而配置32：warmup=false初始化成功、首次检测才ModelInvalidFormat；warmup=true初始化报0x00082002。此为独立于CTest的历史探针，探针源码与日志未入库，本轮未重新执行。

**第二轮补充探针**：合法encoder marker搭配普通YOLOX stub作decoder，MobileSamSegmenter.initialize仍返回0；首次segment才因5输入不匹配返回false、reason=sam_decoder_failed。证明SAM初始化未完整校验双模型契约（不是推断真实入库模型有错）。该历史独立脚本未入库，本轮未重新执行。示例YAML的非法提示框、数值尾随文本和空标定路径结果见6.2；独立探针没有修改产品源码。

**测试与包的边界**：当前test_load_area使用MobileSAM marker短文本和合成输出，普通检测仍零分；没有以真实模型检出人员并验证多边形内外告警。旧隔离冰雪runtime与示例CLI测试不在本分支。默认配置package-modules成功生成三个x86_64模块包；只验证stub交付路径，包内无MobileSAM模型，不能转作真实板端验收。以下各小节为标明提交的历史记录。

**前轮6367d2c实测（2026-11-03，历史记录）**：在独立的无OpenCV与OpenCV构建目录完成Release全量构建；无OpenCV CTest **4/4**，OpenCV＋全部10个示例CTest **6/6**。环境为GNU13.3、CMake3.28.3、OpenCV4.6，未提供真实RKNN SDK。新增测试runtime隔离于 `tests/winch_runtime/Release/librknnrt.so`，仅由冰雪测试选择，不会替换产品stub或进入交付库。`test_winch_snow`覆盖三帧确认／中断／重新确认、双对象且公开比例未知、阈值变化／不变／非法更新、异常清结果，以及关闭预热时的模型契约校验；`test_winch_snow_example`覆盖CLI配置与序列回放。

```bash
mkdir -p "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c"
git -C /home/tronlong/lyp/code/edgevision archive 6367d2c | tar -x -C "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c"
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c" -B "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_default" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_default" --output-on-failure
cmake -S "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c" -B "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_opencv" -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_opencv" -j4
ctest --test-dir "${EVS_AUDIT_ROOT}/edgevision_audit_6367d2c_opencv" --output-on-failure
```

正分输出来自脚本runtime，不是模型推理；它能验证业务链路与时序，不能证明模型精度。配置仍有GNUInstallDirs开发警告；本机缺clang-format，未跑格式检查。安装、宿主、模块打包、旧探针及人员Python工具测试本轮未重跑；冰雪示例Python回归已执行，见下方补充记录。

**2026-11-03补充核验（6367d2c历史）**：逐文件阅读examples/winch_snow的全部6个跟踪文件，直接运行test_demo.py并同时传--build-checks与--temporal-runtime，8项全部通过、无跳过；另补9项解析／入口定向检查，全部符合正文描述。相较CTest，额外覆盖资源改变不重链时的复制更新、build.sh自定义目录及替换模型；build.sh使用主机工具链／stub SDK模拟，不能称为真实交叉构建通过。完整命令、15帧期望输出与未覆盖项见[四 API 报告 11.9 的历史验证](卷扬冰雪四个对外API调用链分析_0836b37.md#section-11-9)。

**以下8.3.1～8.3.6保留0836b37历史实测**，其数量、路径及缺陷结论按该提交解释；其中关于冰雪错误残留的修复／新增测试只属于6367d2c分支，6139472仍存在错误残留。环境为Linux x86_64、GNU C/C++13.3.0、CMake3.28.3、OpenCV4.6.0，使用vendored RKNN stub，源码未修改。本机缺clang-format，未跑风格检查。

```bash
EVS_SRC=/home/tronlong/lyp/code/edgevision
EVS_WORK="${EVS_AUDIT_ROOT}/edgevision_audit_0836b37"
git -C "$EVS_SRC" rev-parse HEAD
```

实际目录为 `${EVS_WORK}_default`、`${EVS_WORK}_opencv` 与 `${EVS_WORK}_sdk`；请换新目录复现，避免旧头和库残留。

| 验证项 | 结果与边界 |
| --- | --- |
| 无OpenCV | Release全量构建成功，CTest 4/4 |
| OpenCV及全部示例 | Release全量构建成功，CTest 5/5，6个限位＋3个人员入口均编译通过 |
| 安装与宿主 | 完整SDK安装、find_package编译及运行最小人员宿主成功 |
| 模块打包 | package-modules成功生成3个x86_64包，核对库、头、配置及不交付项 |
| 定向契约 | 实测人员预处理颜色／锚点、0.05下限及NMS，复现时间戳截断并检查ImageData布局 |
| 未重复的旧验证 | b88b8bd的9示例运行、独立示例、合并ON／限位缓存OFF配置及compat探针，均只保留历史身份 |

<a id="sub-8-3-1"></a>

#### 8.3.1 历史：默认配置：构建与CTest 4/4

```bash
cmake -S "$EVS_SRC" -B "${EVS_WORK}_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_WORK}_default" -j4
ctest --test-dir "${EVS_WORK}_default" --output-on-failure
```

test_types、test_winch_snow、test_height_limit、test_person_detection全部通过。无OpenCV的snow只验证NotSupported及错误路径；没有可用的纯框检测降级。

stub固定640×640×3 NHWC UINT8，输出[1,8400,6]全零float分数，不执行模型。这些测试不证明真实目标正例、HSV／穿孔精度、NCHW、量化或NPU性能。stub实现（`0836b37:third_party/rknn_stub/stub.c`）

<a id="sub-8-3-2"></a>

#### 8.3.2 历史：日志内嵌与符号验证

当前日志只有固定静态嵌入一种配置，不再单独运行EVS_ALOG_STATIC矩阵。默认构建中的libalog.a仅为内部中间产物，产品仍为共享库。

19cfba8的readelf／nm确认安装core依赖rknnrt、不依赖libalog，RUNPATH为$ORIGIN，且导出alg_log_set_cb和alg_log_emit；日志探针注册后收到4条。相关日志实现及构建规则本轮未改，未重复符号探针，也未验证外部客户套件版本。

b88b8bd默认／静态日志各4/4为旧配置历史结果，不再作为当前存在两种日志模式的依据。

<a id="833-opencv产品可构建测试未全通过"></a>
<a id="sub-8-3-3"></a>

#### 8.3.3 历史：OpenCV：全量构建与CTest 5/5

```bash
cmake -S "$EVS_SRC" -B "${EVS_WORK}_opencv" \
  -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_WORK}_opencv" -j4
ctest --test-dir "${EVS_WORK}_opencv" --output-on-failure
```

全量构建及5项CTest全部通过，含人员标定测试。冰雪断言已改为要求合法零分候选非空且各confidence为0；新覆盖作业跳帧清结果、图像校验先于工况及恢复检测。测试断言（`0836b37:tests/test_winch_snow.cpp`）

这修复了b88b8bd的4/5失败，不证明真实有对象的HSV计量已经验收。测试先用成功跳帧把结果清空，再检查非法图像，未覆盖“旧WARN→错误调用”；独立探针已复现该缺口。本轮未重跑人员合并ON／限位缓存OFF配置，也未执行aarch64／OpenCV≥4.8完整兼容部署分支。

<a id="sub-8-3-4"></a>

#### 8.3.4 历史：安装、动态依赖与外部调用

```bash
cmake --install "${EVS_WORK}_default" --prefix "${EVS_WORK}_sdk"
cmake --build "${EVS_WORK}_default" --target package-modules -j4
```

完整SDK安装成功，包含core、三组业务、stub runtime、四份版本头、客户／核心头、配置、文档及CMake包；不含libalog、alog.h、export.h和模型。最小人员宿主通过find_package编译并运行，输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff`。

打包生成 `edgevision_person_detection_1.0.0.0_x86_64.tar.gz`、height_limit和winch_snow对应包。每个包只含本模块业务库及其头／配置，另带core、共享客户头、核心头、文档和stub runtime；本次检查均不含其它业务库、alog、模型或CMake包，三个包均已包含int64_t时间戳的新公共头。包名版本统一取根project的1.0.0.0，**不是**person的1.2.0.0或height的2.0.0.0；架构来自CMAKE_SYSTEM_PROCESSOR。打包目标（`0836b37:CMakeLists.txt`）、打包脚本（`0836b37:cmake/PackageModules.cmake`）

按模块包使用include／lib手工接入；find_package用于完整SDK或构建树。真实SDK模式不安装RKNN runtime；OpenCV及其传递依赖、客户alog.h和真实模型仍需配套准备。主机stub包不能直接用作板端交付。

<a id="sub-8-3-5"></a>

#### 8.3.5 历史：示例编译与独立构建历史

0836b37根工程启用EVS_BUILD_EXAMPLES后，6个限位与3个人员入口均编译通过；6367d2c额外构建winch_snow_basic，该提交共10个，新增CLI测试通过；6139472仅9个且无该CLI测试；补充BuildTests已执行冰雪独立构建，两类旧示例在该历史轮次未重跑独立构建。两份 build.sh 删除 EVS_ALOG_STATIC 传参的语法验证属于 19cfba8 记录。6aaf99e 的独立示例交叉构建见 6.2。

**b88b8bd历史记录**：根工程9个stub入口运行均返回0，两类独立示例构建通过，代表入口RUNPATH为$ORIGIN；限位角度／周期／计数／静止打印PASS，batch及人员生成标注结果。该记录不替代当前板端部署，已知脚本缺口见6.2。

独立构建仍可使用构建树包，例如：

```bash
cmake -S "$EVS_SRC/examples/height_limit" \
  -B "${EVS_WORK}_height_examples" \
  -Dedgevision_DIR="${EVS_WORK}_opencv/cmake"
cmake --build "${EVS_WORK}_height_examples" -j4
```

此命令保留为历史主机复现入口。6aaf99e 实际运行的 SDK 交叉脚本见 6.2。

<a id="sub-8-3-6"></a>

#### 8.3.6 历史：定向探针与历史边界

| 提交／检查 | 结果与适用范围 |
| --- | --- |
| 0836b37人员预处理 | 直接检查实际PersonEngine配置，64×32 RGB(201,31,7)→640×640；内部采样为BGR(7,31,201)、pad=(0,0)，下部及首像素为114；预热Rows成功。未验证真实模型输出 |
| 0836b37固定下限／NMS | 合成5列归一化行：0.049丢弃、0.05保留；二进制可精确表示的重复框在NMS=0.5时共保留2框，NMS=1时3框，NaN按0时2框；实际源码内部阶段探针，不是正分模型端到端 |
| 0836b37 IoU浮点边界 | 中心(0.5,0.5)、宽高0.2的相同框得到IoU=1.000000238，阈值1仍可能抑制；阈值1不能作为绝对关闭NMS的保证 |
| 0836b37时间戳截断 | 初帧1000ms、周期500ms，次帧2^32+1100ms：人员跳帧，故width=0仍返回0；改为2^32+1600ms才报0x00043003。限位相同首／次时间的inferred=false，证实两路计时仍截到32位 |
| 0836b37结构布局 | Linux x86_64/GNU13：旧ImageData大小24、timestamp偏移20；当前大小32、偏移24。仅此主机ABI实测，目标板布局须另查 |
| 19cfba8前置错误 | 预置WARN=1，未初始化person／height／snow分别返回0x00041007／0x00071007／0x00081007，WARN均仍为1；就绪snow空图返回0x00081002也保留WARN |
| 19cfba8冰雪工况 | context_valid=false且is_working=1：成功、空候选、耗时0、相机7；is_working=2：正常执行stub推理，返回6096个合法零分候选。仅证明当前比较条件及stub输出 |
| 19cfba8日志／decoder | 仅从core解析日志注册符号，收到业务日志；create_decoder(yolox)的format为yolox |
| b88b8bd人员策略／合并 | 内部策略连续3次作业为LogOnly、LogOnly、Alarm；Boom、Left、Left、Right曾合成4成员同组。本轮相关算法未修复，未重复该探针 |
| b88b8bd C++17／compat | 工具链11被根配置17覆盖；compat无优化不链libm时trunc未定义，-O3或-lm可链接；fmod(-5,2)=+1、fmod(5,-2)=-1，与标准符号相反 |
| e60d3be越界框 | 100×100图，中心(0,0)、宽高(0.4,0.4)时人员／限位曾输出40×40，正确交集20×20；当前公式未修复 |
| e60d3be限位零阈值 | stub、0.5阈值最终Missing/WARN，0阈值8400框、Unknown/NONE；Missing现名NotInstalled，零分保留问题仍在 |
| e60d3be NV12 | 2×2输入[100,100,100,100,255,128]首像素evs=255,0,255，OpenCV=98,48,255；当前转色公式未修复 |

表中历史探针保留原提交；所有定向探针均不计入当前CTest。本次未修改仓库测试或业务源码，该历史轮次未进行真实模型、板端有对象 HSV 或性能测试。现版合成正分及 HSV 测试见 8.3。

<a id="sub-8-4"></a>

### 8.4 Python工具测试与可复现环境

**原测试提交为 `8aabec8`**；此后Python代码、依赖清单和测试未变；`e60d3be` 全文复核时因依赖缺失未完成动态复验。原环境为Python3.12.3、OpenCV4.10.0、NumPy2.1.3、Pillow10.4.0、Tk8.6，在Linux虚拟显示下完成 **74/74**。

复现时准备Python虚拟环境，按源码 `requirements.txt` 安装依赖；Tk、Xvfb由系统提供。确认 `import cv2, numpy, PIL, tkinter` 成功后，在源码目录执行：

```bash
cd "$EVS_SRC/examples/person_detection_py/code"
PYTHONDONTWRITEBYTECODE=1 xvfb-run -a python3 -m unittest -v \
  test_desktop test_ground test_calibration test_camera
```

覆盖几何、读写、隐藏Tk窗口和模拟相机生命周期；不包含顶层 `person_detect.py` 自己复制的CPU解码／定位代码。

`e60d3be` 复核时重新尝试因环境缺Tk，四个模块导入失败，未进入74项测试；该依赖错误不作为业务回归失败。本次以 6aaf99e 提交快照重新执行 16 个 Python 文件的 AST 解析，全部通过。本机标准 Python 缺 cv2、NumPy 和 Tk，未进入动态测试。真实相机／RKNN、Windows 包和现场精度未执行验证。快照校验与 AST 命令（历史日志 `verify-snapshot.py`）

<a id="sub-8-5"></a>

### 8.5 交叉编译与板端部署

仓库工具链首次配置时从 `EVS_CC/EVS_CXX` 取编译器，默认使用 PATH 上的 aarch64 GNU 编译器。`EVS_SYSROOT` 提供 `CMAKE_FIND_ROOT_PATH` 默认值。编译器和搜索根进入缓存，交付子构建复用这些配置，试编译会继承搜索根。编译链接使用的 sysroot 由编译器配置或显式 `CMAKE_SYSROOT` 决定。[工具链](/home/tronlong/lyp/code/edgevision/cmake/aarch64-linux-gnu.toolchain.cmake:14)

下面是仓库的交叉工具链配置入口。`cb5fd06` 使用 RK3576 Buildroot SDK 生成限位与冰雪示例 ZIP 并解包重编，交付复现命令见 [8.9](#sub-8-9)。竖屏工具及人员示例的历史验证按提交见 [8.3](#sub-8-3)。

```bash
export EVS_CC=/path/to/aarch64-linux-gnu-gcc
export EVS_CXX=/path/to/aarch64-linux-gnu-g++
export EVS_SYSROOT=/path/to/target/sysroot
cmake -S "$EVS_SRC" \
  -B "$EVS_AUDIT_ROOT/aarch64" \
  -DCMAKE_TOOLCHAIN_FILE="$EVS_SRC/cmake/aarch64-linux-gnu.toolchain.cmake" \
  -DBUILD_TESTING=OFF \
  -DRKNN_API_LIB=/path/to/aarch64/librknnrt.so \
  -DRKNN_API_INCLUDE_DIR=/path/to/rknn/include
cmake --build "$EVS_AUDIT_ROOT/aarch64" \
  --target person_detection height_limit winch_snow -j4
```

上述命令未开OpenCV，snow不能成功初始化，人员也不能加载标定。正式计量／定位需开启OpenCV并提供含calib3d的目标库；主机构建及测试范围见 8.3。每次换工具链使用新build目录；检查产物架构、runtime／SDK版本、glibc与OpenCV ABI、模型适配、库搜索路径及宿主重编。不能复制x86 stub到板端代替真实runtime。

<a id="sub-8-6"></a>

### 8.6 CI与风格检查的覆盖范围

CI约定使用带 `edgevision` 标签的shell runner。机器须预装cmake、C++17编译器、make、clang-format，以及打包所需的tar、curl、支持 `grep -P` 的grep等工具。[CI配置](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:1)

| 阶段／job | 执行内容 | 产物 |
| --- | --- | --- |
| check／`check-format` | Debug配置→格式检查；缺clang-format时目标不存在，job失败 | 无 |
| build／`build-and-test` | Debug配置→编译→CTest→安装→package-modules | 完整安装树＋3个模块tar包，artifact声明保留1周 |
| release／`package-release` | 版本检查→上传3个模块包→创建Release及链接 | `edgevision_<模块>_<根版本>_<架构>.tar.gz` |

默认产物是 **Debug＋主机RKNN桩**，未启用OpenCV或示例。runner中的 `RKNN_API_*` 环境变量可改用真实SDK，脚本没有强制隔离；当前也没有板端交叉构建步骤。[构建参数](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:39)

**触发条件与风险：**

- workflow声明允许MR、分支和任意tag，并抑制已有MR的分支流水线；两个检查／构建job未显式设置rules。历史审计据平台默认行为提出过MR漏跑疑问，本轮没有服务器CI Lint或流水线证据，因此不将“MR实际漏跑”列为已确认结论。[本仓规则](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:7)、[GitLab规则说明](https://docs.gitlab.com/ci/jobs/job_rules/)
- 发布job只匹配v前缀tag，并要求去v后的字符串等于根project版本。当前 `v1.0.0.0` 通过，`v1.0.0`、`v1.0.0.1` 被拒绝；非v标签仅检查／构建。脚本不比对CHANGELOG或各业务版本。[版本检查](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:65)
- release通过artifact取得前序模块包；打包架构来自CMAKE_SYSTEM_PROCESSOR，上传阶段按uname -m找包，异构runner或交叉配置可能不一致。[GitLab产物传递规则](https://docs.gitlab.com/ci/jobs/job_artifacts/)
- 包上传用 `CI_JOB_TOKEN`，创建Release用 `GITLAB_RELEASE_TOKEN`。HTTP错误使curl失败；若第二步失败，包可能已上传，脚本不回滚。[发布请求](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:81)

**6aaf99e 离线复核。** 从当前 YAML 提取三个 job 的 Shell 脚本，`bash -n` 全部通过。替换 curl 为本地记录程序，用当前构建的三个 x86_64 模块包对照。v1.0.0.1 在上传前被拒绝，v1.0.0.0 生成三次上传参数和一次 Release POST，三个文件名与 Release 下载 URL 一致。服务器 runner 调度、权限与实际发布未执行。离线复核日志（历史日志 `ci-offline-audit.log`）

**历史验证范围（807fd77）：** 本地YAML解析和三个job的Shell语法检查通过；以替代curl模拟发布，正确tag能生成压缩包及合法Release JSON，错误tag被拒绝。实际runner、服务端lint、权限、上传和Release均未验收。

根 `check-format` 按文件模式扫描 `modules`、`examples`、`include`、`src`、`tests` 及部分第三方 C/C++ 文件。模式不含 `tools/`、`*.hpp`、Python、示例 `compat.c` 和 RKNN stub 头。CI 默认配置未启用 OpenCV、示例及交付 ZIP 目标。CI 的归档产物来自 `package-modules`，交付 ZIP 的实测见 8.3。本机未找到 clang-format，未执行格式检查。[扫描范围](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:350)

<a id="sub-8-7"></a>

### 8.7 历史测试与板端记录的使用限制

旧基线 `e3e86d9` 的mock共享6/6、纯静态4/4，`d6b63ba` 的OpenCV／CLI／模型回归，以及更早设备帧率和UI取证，均属于旧架构。当前测试、输入、库名、模型路径、日志和业务接口已变化，这些结果适用于各自的源码提交及设备配置。

d24c481的OpenCV全量构建曾在CalibrationSet测试链接处失败，原4项子集3通过、冰雪失败；随后a0aa869已修复测试装配并将标定纳入CTest；b88b8bd时仍有的冰雪候选断言现也已修复。该旧失败不再作为现存构建阻断。

2026-11-17 的交付归档声明旧 `evs::winch_snow::Detector`，其示例内含 `libwinch_snow.so.2.0.0.0` 和 `models/winch_model.rknn`。本版 SDK 和示例使用新类、SONAME 3 与 `winch_model_v1.rknn`。旧交付件可在资料提交 `7c03819` 下查阅，路径为 `edgevision/releases/edgevision-winch_snow-20261117.zip`。

本报告保留历史基线和变更对照以解释迁移；旧截图、Base64架构图、过时命令及逐次历史结果不再置于现行实现正文。旧 SDK、快照和核验证据可从资料提交 `7c03819` 追溯。若需重用旧结论，必须同时复核提交、模型SHA、设备、runtime、预处理与宿主版本。

<a id="117-业务共享库的链接与部署"></a>
<a id="sub-8-8"></a>

### 8.8 业务共享库的链接与部署

旧版的“插件库”现为三个直接链接的业务共享库。宿主包含客户头、链接所需业务库、创建检测器并调用接口；当前无注册入口、插件目录扫描或 `dlopen` 加载流程。

| 接入功能 | 包含的客户头 | 业务链接目标／库 | 创建的对象 |
| --- | --- | --- | --- |
| 人员三功能 | `alg/person_detection.h` | `person_detection` / `libperson_detection.so` | `evs::person::PersonNearLoadDetector`、`PersonUnderLoadDetector`、`PersonUnderBoomDetector` |
| 高度限位 | `alg/height_limit.h` | `height_limit` / `libheight_limit.so` | `evs::height_limit::HeightLimitDetector` |
| 卷扬冰雪 | `alg/winch_snow.h` | `winch_snow` / `libwinch_snow.so` | `evs::winch_snow::WinchSnowDetector` |

各检测器使用自己的Config和Result；下面类型名沿用上表对应命名空间，`condition`为相应模块的`WorkingCondition`：

| 检测器 | 初始化配置 | 结果类型 | 检测调用 |
| --- | --- | --- | --- |
| `PersonNearLoadDetector` | `PersonNearLoadConfig` | `PersonNearLoadResult` | `detect(boom, left, right, condition, result)` |
| `PersonUnderLoadDetector` | `PersonUnderLoadConfig` | `PersonUnderLoadResult` | `detect(boom, left, right, condition, result)` |
| `PersonUnderBoomDetector` | `PersonUnderBoomConfig` | `PersonUnderBoomResult` | `detect(left, right, condition, result)` |
| `HeightLimitDetector` | `LimitStatusConfig` | `LimitStatusResult` | `detect(image, condition, result)` |
| `WinchSnowDetector` | `WinchSnowConfig` | `WinchSnowResult` | `detect(image, condition, result)` |

公共依赖为core（内嵌日志），真实推理另需同架构 `librknnrt.so`。冰雪计量、限位穿孔及人员标定均需启用OpenCV；人员另需calib3d、imgcodecs。本次产品库编译成功，OpenCV 七项测试六项通过，载荷测试失败原因见 8.3。

**方式一：宿主与源码一起构建。** 宿主目录放置7.8.1的 `main.cpp` 和下面的 `CMakeLists.txt`，配置时传 `-DEDGEVISION_SOURCE_DIR="$EVS_SRC"`；OpenCV选项按第八章设置。

```cmake
cmake_minimum_required(VERSION 3.16)
project(evs_host LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(EDGEVISION_SOURCE_DIR "" CACHE PATH "EdgeVision source directory")
add_subdirectory("${EDGEVISION_SOURCE_DIR}" "${CMAKE_BINARY_DIR}/edgevision")
add_executable(evs_host main.cpp)
target_link_libraries(evs_host PRIVATE
    edgevision::person_detection)
```

**方式二：使用已安装SDK或构建树的CMake包。** 同一 `main.cpp` 对应的完整CMake如下：

```cmake
cmake_minimum_required(VERSION 3.16)
project(evs_host LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
find_package(edgevision CONFIG REQUIRED)
add_executable(evs_host main.cpp)
target_link_libraries(evs_host PRIVATE
    edgevision::person_detection)
```

先按 8.3 的 `cb5fd06` 配置完成主机 OpenCV 构建，将两个宿主文件放入 `$EVS_AUDIT_ROOT/host`，然后安装 SDK 并构建宿主。

```bash
cmake --install "$EVS_BUILD" --prefix "$EVS_AUDIT_ROOT/sdk"
cmake -S "$EVS_AUDIT_ROOT/host" -B "$EVS_AUDIT_ROOT/host-build" \
  -DCMAKE_PREFIX_PATH="$EVS_AUDIT_ROOT/sdk"
cmake --build "$EVS_AUDIT_ROOT/host-build" -j4
# 仅用于主机stub；板端传入真实模型。
printf 'stub' > "$EVS_AUDIT_ROOT/example.stub.rknn"
env LD_LIBRARY_PATH="$EVS_AUDIT_ROOT/sdk/lib" \
  "$EVS_AUDIT_ROOT/host-build/evs_host" "$EVS_AUDIT_ROOT/example.stub.rknn"
```

使用构建树时，在独立的宿主构建目录传 `-Dedgevision_DIR="$EVS_AUDIT_ROOT/default/cmake"`，运行时设 `LD_LIBRARY_PATH="$EVS_AUDIT_ROOT/default"`。根工程装配和根工程导出的业务目标以 PUBLIC 方式传递 `edgevision::evs_core`，上述 CMake 仅链接业务目标即可得到核心公共头及链接依赖。业务模块单独配置时走 find_path/find_library 分支，核心包含路径提供给构建目标，已定位的库作 PRIVATE 链接。按模块 tar 包使用 include/lib 手工接入。

补查三组模块**从各自源码目录独立配置和编译**的 fallback。以已安装的完整 SDK 作 `CMAKE_PREFIX_PATH`，三个配置都找到 core，随后编译在 `#include "alg/alog.h"` 处失败。根工程的 build-interface 会传递该头路径，SDK 安装内容没有该客户日志头。给冰雪模块独立构建追加快照中的 `third_party/alog/include` 路径后，`libwinch_snow.so` 编译链接成功。外部宿主链接预编译模块的测试见 8.3。冰雪 SDK-only（历史日志 `winch_snow-standalone.log`）、限位 SDK-only（历史日志 `height_limit-standalone.log`）、人员 SDK-only（历史日志 `person_detection-standalone.log`）、冰雪补日志头（历史日志 `winch-standalone-with-alog.log`）

`e60d3be` 核验时验证了两种接入方式、默认／静态日志SDK，并将默认SDK复制到新前缀重新查找包、编译和运行；均输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff`。不再需要手工查找tool或额外指定stub构建目录；生成版本头也经安装包编译检查。

6aaf99e 验证时将安装 SDK 复制到含空格的新前缀，用文档中的宿主重新查找和构建。给出该 SDK 的 `LD_LIBRARY_PATH` 后运行成功。去掉该变量后，宿主报 `libevs_core.so.1` 加载失败并退出 127。该宿主的 RUNPATH 指向新前缀，但直接依赖仅有业务库，业务库自身没有 RUNPATH，故其 core 间接依赖需要运行环境提供搜索路径。搬迁测试（历史日志 `relocated-sdk.log`）、未配置库搜索路径（历史日志 `relocated-without-ld-path.log`）

**板端部署。** 保持下列目录关系，将实际so文件及对应SONAME符号链接一同交付（height 为 .so.4、snow 为 .so.3、person 为 .so.2、core 为 .so.1）；真实SDK配置不自动安装RKNN运行库，模型也需单独交付。

```text
deploy/
├── bin/evs_host
├── lib/                    所需业务库、core（内嵌ALOG）
│                           配套librknnrt及所需OpenCV运行库（或使用板端系统库）
└── models/                 经验证的真实RKNN模型
```

在 `deploy/` 下启动人员示例：

```bash
env LD_LIBRARY_PATH="$PWD/lib" bin/evs_host "$PWD/models/person_detection_v1.rknn"
```

宿主负责模型路径和YAML到Config的转换，库不自动读取模板。日志注册使用客户集成套件提供的alog.h并链接core，不再链接edgevision::alog或私有libalog.a。按模块tar包不含CMake包，手工链接人员库可使用 `-I<包>/include -L<包>/lib -lperson_detection -levs_core`，并配置运行库搜索路径；完整安装SDK可用前述find_package。设备上的库、头、模型与工具链须配套，主机stub不可部署为板端runtime。

<a id="sub-8-9"></a>

### 8.9 高度限位与卷扬冰雪示例交付 ZIP

`cb5fd06` 新增两个客户示例 ZIP。模块 SDK 仍由 `package-modules` 生成，见 [8.8](#sub-8-8)。打包支持 Linux ELF64 的 x86-64 和 AArch64。根工程需要 C++17 工具链，源码声明最低 CMake 3.14，本轮使用 3.28.3。打包需要主机 `patchelf` 及 `readelf` 或 `llvm-readelf`，本轮使用 GNU `readelf`。目标 OpenCV ≥ 4.5.4，core、imgproc、imgcodecs 必须是带 SONAME 的共享库。根工程同时配置人员库，所以也需要 calib3d。主机复现可用仓库 RKNN stub。打包测试脚本需要 Python ≥ 3.9。

```bash
cmake -S "$EVS_SRC" -B "$EVS_BUILD" -DCMAKE_BUILD_TYPE=Release \
  -DEVS_WITH_OPENCV=ON -DEVS_ENABLE_DELIVERY_PACKAGING=ON \
  -DOpenCV_DIR=/path/to/opencv4/cmake
cmake --build "$EVS_BUILD" --target package_delivery_examples
```

分别打包用 `package_height_limit_example` 或 `package_winch_snow_example`。需要交叉编译时加入 [8.5](#sub-8-5) 的工具链和 RKNN 参数，板端交付配置使用 `BUILD_TESTING=OFF`。独立目标环境各用自己的构建目录和输出目录。ZIP 命名为 `height_limit_example_YYYYMMDD.zip` 与 `winch_snow_example_YYYYMMDD.zip`，默认写到构建目录下的 `deliverables/`。可通过 `EVS_DELIVERY_OUTPUT_DIR` 调整位置。已有的 `EVS_OPENCV_INCLUDE/CORE/IMGPROC` 环境变量如果设置，须与 `OpenCV_DIR` 选定的同一套安装匹配。[源码构建说明](/home/tronlong/lyp/code/edgevision/cmake/delivery/README.md)

| ZIP | 可执行程序 | 模型与配置 |
| --- | --- | --- |
| 高度限位 | `height_limit_basic`、`height_limit_batch`、`height_limit_angle`、`height_limit_interval`、`height_limit_count`、`height_limit_still` | `limit_switch_v1.rknn` 与 `config/height_limit.yaml` |
| 卷扬冰雪 | `winch_snow_basic` | `winch_model_v1.rknn` 与 `config/winch_snow.yaml`。可用 `-DWINCH_SNOW_MODEL=/path/to/model.rknn` 替换 |

每份 ZIP 收录示例源码、客户头（含 `alg/alog.h`）、业务库与 core、三份 OpenCV 共享库、模型、配置和重编入口 `cmake/CMakeLists.txt`。配置的 `model.path` 指向包内 `model/`，`images/`、`videos/` 和 `output/` 为空。示例与库按文件相对位置设置 `$ORIGIN` 搜索路径。目标系统须提供 RKNN runtime 与驱动，以及 `readme/runtime-dependencies.txt` 中列出的外部共享库。交叉构建产物和模型各有平台要求，两份默认模型按包内说明适用于 RK3588。[限位清单](/home/tronlong/lyp/code/edgevision/cmake/delivery/height_limit.cmake) · [冰雪清单](/home/tronlong/lyp/code/edgevision/cmake/delivery/winch_snow.cmake)

打包在 `delivery-build/` 复用配置并构建产物，按本构建目录加锁。开始时清除请求目标对应的同日旧 ZIP，随后检查输入、构建并逐包暂存。暂存会按 SONAME 放置共享库，检查 ELF64 目标架构、RUNPATH 和包内依赖，并拒绝 `libglibc238_compat` 和含斜杠的 `DT_NEEDED` 值。单个 ZIP 先写临时文件，再重命名到最终路径。合并目标依次发布两个 ZIP，第二份暂存失败时第一份可能已生成。运行库清单来自包内 ELF 的直接 `DT_NEEDED` 项，实际加载还取决于板端运行库版本和完整传递依赖。[打包入口](/home/tronlong/lyp/code/edgevision/cmake/BuildDeliveryPackage.cmake) · [暂存与检查](/home/tronlong/lyp/code/edgevision/cmake/StageDeliveryPackage.cmake)

解压后可从包根目录使用 `--config config/<业务>.yaml` 和自备图片运行。需要单独重编时，先用 `cmake -S cmake -B rebuild -DOpenCV_DIR=/path/to/opencv4/cmake` 配置，再运行 `cmake --build rebuild --parallel`。重编需要与包内 OpenCV 运行库 ABI 匹配的开发文件，链接包内算法和 OpenCV 共享库，并将库、配置与模型复制到重编目录。主机测试、交叉构建与验收范围见 [8.3](#sub-8-3)。

使用 [8.3](#sub-8-3) 的固定快照与本机 RK3576 SDK，可复现交叉打包和包内源码重编。

```bash
EVS_SDK=/home/tronlong/RK3576/rk3576_linux6.1_release/buildroot/output/rockchip_rk3576/host
EVS_TARGET_ROOT="$EVS_SDK/aarch64-buildroot-linux-gnu/sysroot"
EVS_TOOLCHAIN="$EVS_SRC/cmake/aarch64-linux-gnu.toolchain.cmake"
EVS_CV_CONFIG="$EVS_TARGET_ROOT/usr/lib/cmake/opencv4"
EVS_CROSS_BUILD="$EVS_AUDIT_ROOT/rk3576"
export EVS_CC="$EVS_SDK/bin/aarch64-buildroot-linux-gnu-gcc"
export EVS_CXX="$EVS_SDK/bin/aarch64-buildroot-linux-gnu-g++"
export EVS_SYSROOT="$EVS_TARGET_ROOT"

cmake -S "$EVS_SRC" -B "$EVS_CROSS_BUILD" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_TOOLCHAIN_FILE="$EVS_TOOLCHAIN" -DOpenCV_DIR="$EVS_CV_CONFIG" \
  -DRKNN_API_LIB="$EVS_TARGET_ROOT/usr/lib/librknnrt.so" \
  -DRKNN_API_INCLUDE_DIR="$EVS_TARGET_ROOT/usr/include/rknn" \
  -DBUILD_TESTING=OFF -DEVS_WITH_OPENCV=ON -DEVS_ENABLE_DELIVERY_PACKAGING=ON
CMAKE_BUILD_PARALLEL_LEVEL=3 cmake --build "$EVS_CROSS_BUILD" --target package_delivery_examples

EVS_UNPACK="$EVS_AUDIT_ROOT/cross-rebuild"
mkdir -p "$EVS_UNPACK"
for example in height_limit winch_snow; do
  # 使用本次生成的日期替换 YYYYMMDD。
  archive="$EVS_CROSS_BUILD/deliverables/${example}_example_YYYYMMDD.zip"
  (cd "$EVS_UNPACK" && cmake -E tar xf "$archive") || break
  cmake -S "$EVS_UNPACK/${example}_example/cmake" -B "$EVS_UNPACK/$example" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_TOOLCHAIN_FILE="$EVS_TOOLCHAIN" \
    -DOpenCV_DIR="$EVS_CV_CONFIG" || break
  cmake --build "$EVS_UNPACK/$example" -j3 || break
  file "$EVS_UNPACK/$example"/build/*
done
```

<a id="九接口设计与数据契约"></a>
<a id="sec-09"></a>

## 9. 接口契约与配置映射

<a id="sub-9-1"></a>

### 9.1 客户头、类型与ABI迁移

三个业务公共头各自包含 `evs/types.h`。`783fed6` 删除 `alg/alg_common.h` 及其 core 安装条目。以 7d47290 为迁移起点，类名变化如下，原业务命名空间继续使用。

| 业务 | 旧类 → 当前类 | 模块公共类型和常量 | 新 SONAME |
| --- | --- | --- | --- |
| 人员 | NearLoadDetector → PersonNearLoadDetector；UnderLoadDetector → PersonUnderLoadDetector；UnderBoomDetector → PersonUnderBoomDetector | `evs::person` 下的 `ImageData`、`DetectedObject`、`WorkingCondition`、`kAngleUnknown` 和三个人员模块号 | `libperson_detection.so.2` |
| 限位 | Detector → HeightLimitDetector | `evs::height_limit` 下的 `ImageData`、`Detection`、`WorkingCondition`、`kModuleHeightLimit` | `libheight_limit.so.4` |
| 冰雪 | Detector → WinchSnowDetector | `evs::winch_snow` 下的 `ImageData`、`Detection`、`WorkingCondition`、`kModuleWinchSnow` | `libwinch_snow.so.3` |

三种图像类型字段一致，各自是独立的 C++ 类型。新类名和 `detect()` 参数类型均进入 C++ 符号，现行头未提供旧类或 `evs::ImageData` 的别名。宿主可共用像素缓冲，按各模块填写图像描述并重新编译链接。PIMPL 封装内部状态，公开的 `std::vector`、`std::string` 和对象布局仍要求相容的工具链与标准库。[人员头](/home/tronlong/lyp/code/edgevision/modules/person_detection/include/alg/person_detection.h:44)、[限位头](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:40)、[冰雪头](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:30)

工况拆分在 84a301d 生效，冰雪 HSV 字段在 6b90a20 收回，限位穿孔阈值在 50137d3 开放。core 的 `RknnBackend::load(..., int core_mask=-1)` 相对更早的双参版本已有符号变化。本次与直接上一版 7d47290 对比，core 的代码差异是 `types.h` 业务归属注释，库仍为 1.0.0.0（SONAME 1）。跨版本二进制混用和跨工具链布局未实测。

<a id="sub-9-2"></a>

### 9.2 图像、框与缓冲

| 类型 | 坐标／格式 | 宿主应注意 |
| --- | --- | --- |
| `ImageData` | 紧凑RGB24或8位灰度；uint32尺寸；int64_t timestamp_ms（毫秒） | 无 stride、缓冲长度、相机号或颜色枚举。类型按模块独立 |
| 底层 `Frame` | RGB/BGR/NV12，字节stride，timestamp_us，camera_id | CPU必须有data；dma_fd不能替代它 |
| 内部 `Target` | 归一化中心x/y与w/h | decoder阶段相对模型；逆映射后才相对原图 |
| `Detection`／`DetectedObject` | 原图像素左上x/y＋width/height，uint32 | 不能再套中心坐标公式；不要重复乘图宽 |
| 人员位置 | 展示目标可为米制距离与顺时针角度；未知为-1 | 影子目标仍未知；有框不保证定位成功，不把-1当0米 |

客户make_frame会拒绝空指针、非正尺寸、不支持通道以及可能溢出的尺寸；人员允许部分空路，限位／冰雪单路空输入报错。RGB借用至返回，灰度局部扩展；人员内部再转BGR，库不负责释放原始像素。没有缓冲长度可校验实际可读内存，也不应把BGR字节标成RGB送入。

`map_target_to_original`不裁剪归一化框。人员／限位的像素转换先钳制左上点，再以原宽高限制右下边界，左／上越界时没有扣掉被裁去部分，可能把框向图内画大。例如100×100图、中心(0,0)、归一化宽高(0.4,0.4)，正确图内交集为20×20，e60d3be实测两个转换函数均输出(0,0,40,40)。冰雪按四边先裁剪再舍入，此例为20×20；差异不只是1像素舍入。当前人员定位取该输出框的中心／底边中心，因此该缺陷还会改变地面位置与区域判断；限位内部安装ROI另用原始Target裁剪，展示框与ROI也可能不一致。[人员转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:791)、[限位转换](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:170)

<a id="sub-9-3"></a>

### 9.3 工况、单位与同步

三组工况类型现独立，见9.1。person::WorkingCondition默认context_valid=true、zoom_ratio=0、steel_rope_height=0、actual_lifting=0；臂长／幅度／绳高用米、角度用度、吊重用吨，is_working及起升／伸缩标志决定作业。UnderLoad只有有限吊重≥1吨才启用区域；绳高有限且>0用于载荷高度。zoom_ratio选最近倍率，不是焦距。旧focal_length及工况timestamp_us已删除。

height_limit只消费可信度与臂长／角；snow工况只有is_working，恰为1时跳过。图像／工况时间同步由宿主保证，库不检查时间差。公开ImageData.timestamp_ms为int64_t毫秒，但人员与限位内部周期仍截uint32_t；负时戳未拒绝，毫秒转微秒的乘法未检查溢出。用现行公开接口和默认 stub 验证周期 1 ms，三次时间戳依次为 UINT32_MAX、UINT32_MAX+1、UINT32_MAX+2。人员后两次送入非空但宽为 0 的图像，返回 0、0x00043003，说明首次回绕被周期门控跳过。限位的三帧 inferred 依次为 1、0、1。两个周期分支用 `(UINT32_MAX-base)+now` 少算 1 ms。限位静止超时同公式，经源码核对。[人员周期](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1428)、[限位周期及静止](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:433)、现行回绕实测（历史日志 `timestamp-wrap-contract.log`）

异步UnderLoad还须区分当前输入与历史缓存：复制的臂头图像及工况由任务持有，公开load_area_cache_age_ms／load_area_cache_state说明状态；缓存不是当前帧重新分割结果。可用性条件及过期行为见5.5.5。

<a id="sub-9-4"></a>

### 9.4 相机号：三种现行行为

通用 helper 定义低字节先放第一路、空字节0xFF。例如 `pack_camera_channel(7)==0xFFFFFF07`，相机0为合法值。但客户实现没有统一遵守这个形式：

| 模块／入口 | 本提交实际值 | 影响 |
| --- | --- | --- |
| 三个人员标量结果 | 成功也保持默认`0xFFFFFFFF` | 不用此标量识别来源 |
| 人员目标来源数组 | 非空video_channel按角色映射到display／shadow平行数组；未配置则为空 | 合并展示只保留代表框来源，其融合位置可来自多路；不是完整贡献相机列表 |
| 高度限位结果 | 成功也保持`0xFFFFFFFF` | 不能靠返回字段判断实际通道 |
| 卷扬冰雪结果 | 直接写配置单号，如`7==0x00000007` | 高字节不是0xFF；不可按通用打包解释 |
| 冰雪错误调用（5d1766e） | 统一清为0xFFFFFFFF | 普通错误及捕获标准异常清结果；6139472历史可能残留，失败结果均不消费 |

冰雪当前测试也断言camera==7，说明这不是报告中的进制显示问题。宿主应明确按模块处理并在外部保存路由信息；公共头引用pack的注释与实现不一致，应作为接口整改项。[冰雪赋值](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:273)、[人员结果发布](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1660)

<a id="sub-9-5"></a>

### 9.5 返回值、结果与错误码

先区分三个不同的问题：

| 读取顺序 | 看哪个值 | 它回答什么 |
| --- | --- | --- |
| 1 | `detect()`返回的 `ErrorCode` | 这次调用是否成功执行？0为成功，非0先处理错误 |
| 2 | 结果中的 `result_code`，以及功能专有字段 | 得到了什么业务结果？例如限位还要看是否已结束一轮 |
| 3 | `alert_level` | 本次业务判断是否要求报警？不要由“有框”或“调用成功”替代它 |

`ErrorCode`非0时按`0xMMMMEEEE`解释。`ResultCode` 和 `AlertLevel` 都是int32枚举0／1，`AlarmState`则是内部0／1／2，不按数字互换。

`make_error(module,code)` 对成功0、module0或已带模块码原样返回，否则补高16位；`make_module_error()`在低16位0xC000～0xFFFF生成模块自有码。错误表枚举已由EvsStatus改为EvsErrorCode，uint32_t底层及数值保持；旧EvsStatus、with_module／make_status均无兼容别名。局部名与日志标签status也改为code，宿主日志解析需同步。[错误工具](/home/tronlong/lyp/code/edgevision/include/evs/types.h:117)

| 例码 | 当前典型触发 |
| --- | --- |
| `0x00041007` | 人员near-load未初始化／释放后调用 |
| `0x00043002` | near-load全部路为空或非1/3通道 |
| `0x00046001` | near-load模型文件不可读（StorageRead） |
| `0x00044001` | near-load通道长度、标定配对／文件／几何非法 |
| `0x00044002` | near-load标定JSON／格式解析失败 |
| `0x00041009` | 无OpenCV却配置需加载的near-load标定 |
| `0x00054001` | UnderLoad载荷参数非法、标定不合法或缺少有效相机中心等初始化错误 |
| `0x00056001` | UnderLoad启用SAM但分割模型文件不可读；普通运行时SAM失败通常回退圆而非返回此码 |
| `0x00074001` | 限位窗口参数／初始化周期非法 |
| `0x00071002` | 限位单路data为空 |
| `0x00073003` | 限位图像尺寸非法 |
| `0x00081009` | 冰雪合法配置但构建无OpenCV |
| `0x00081003` | 冰雪非法热更新；6139472历史还用于超过两个对象，5d1766e已无此上限 |
| `0x00084001` | 冰雪初始化配置非法 |
| `0x00082003` | 5d1766e初始化无条件模型契约校验或逐帧输出格式不符；6139472历史可能延后发现 |
| `0x00083001` | 5d1766e逐帧或预热推理失败；仅6139472历史预热折叠为0x00082002 |

不要把头文件常见错误码清单当成每条失败路径的穷举。特别是文件打不开返回StorageRead；成功初始化也不等于所有输出验证已经执行，底层通用infer仍可成功空结果，但当前业务均走严格Rows，不再由该通用分支解释人员空输出。

<a id="sub-9-6"></a>

### 9.6 冰雪专用接口的数据契约

先检查返回码，再消费当前帧结果；普通错误及捕获标准异常清空结果与计数。公开结果无逐对象valid／ratio或掩码。

| 情形 | result_code／返回 | snow_ratio | alert |
| --- | --- | --- | --- |
| 合法图像且is_working==1 | 成功NO_RESULT、候选空、耗时0、保留相机号 | -1 | NONE，清计数 |
| 只有低正分合法候选 | 成功NO_RESULT，保留候选，不准备像素 | -1 | NONE，清计数 |
| 有一个或多个有效计量对象 | 成功MATCH | 有效对象最大值0～1 | 本帧超标推进计数，连续3帧才WARN |
| 有业务对象但全部计量无效 | 成功MATCH | -1 | NONE，清计数 |
| 部分有效、部分无效 | 成功MATCH | 有效对象最大值 | 同上；不代表所有对象可观测 |
| NMS后超过两个对象 | 不再仅因数量报错 | 按有效对象汇总 | 同三帧规则 |
| 未初始化、非法图像、推理／后处理失败及标准异常 | 非零；默认结果，相机0xFFFFFFFF、耗时0 | -1 | NONE，清计数 |
| 无 OpenCV 初始化 | 非法配置先返回 ConfigInvalid，配置合法则返回 NotSupported | 不适用 | 不适用 |

阈值整体更新：任一实际变化清三帧计数，相同配置或非法更新保留；模型颜色、模型路径、尺寸、相机及私有像素规则不在updateConfig范围。工作面提取不稳定时对象无效，不回退整框比例。6139472历史契约差异见11.8，不能与本表混用。

<a id="sub-9-7"></a>

### 9.7 宿主接入ALOG回调

```cpp
#include <cstdio>
#include "alg/alog.h"  // 来自客户集成套件；EdgeVision安装包不交付此头

static void host_log(int level, const char* tag, const char* file,
                     int line, const char* message) {
    if (level < ALG_LOG_WARN) return;
    std::fprintf(stderr, "[%s] %s:%d %s\n", tag, file, line, message);
}

// 在任何算法工作线程启动之前调用：
// alg_log_set_cb(host_log);
// 停止全部日志调用后再执行 alg_log_set_cb(nullptr)。
```

回调参数在函数返回前使用；若投递到宿主队列，应复制文本。当前日志函数固定由core导出，宿主链接core，不再另外链接一份私有日志状态。日志级别过滤在宿主回调中执行。

<a id="十输入诊断与功能安全边界"></a>
<a id="sec-10"></a>

## 10. 输入与数据可信边界

<a id="sub-10-1"></a>

### 10.1 源码与模型的可审查性

旧x86受保护源已删除，当前参与构建的C/C++实现可按明文检查；RKNN／ONNX模型仍为二进制，本文不从metadata推测网络实际语义、训练数据或识别精度。没有检查SDK内部内存管理、驱动隔离或芯片兼容性。

<a id="sub-10-2"></a>

### 10.2 输入与内存边界

公开图像指针没有长度字段，尺寸检查不能证明缓冲足够。底层Frame还缺充分stride／奇数NV12检查，SDK通用输出的尺寸防御也弱于专用通路。宿主必须提供可信布局，模型与runtime也应配套；不能把模型张量或本地输入当成已经经过完整恶意输入防护。

日志可能包含模型路径、源码文件路径和现场诊断信息；宿主决定保存范围与访问控制。当前没有旧共享内存输入，因此上一版 `/picshare`／`/detection_boxes` 并发协议、安全边界和性能参数不再描述现行库。

<a id="sub-10-3"></a>

### 10.3 告警可用性与未知值

算法库输出的是观测与判断，不负责执行联锁、保持报警、恢复策略或传感器故障处置。`ALERT_NONE` 可表示无对象、未知距离、未知姿态、计量无效、窗口未结束或冰雪作业跳帧，不能一律解释为确认安全。6139472历史三组业务错误均可能留旧结果；6aaf99e 的冰雪已统一清结果并连续三帧确认，见9.6。必须先检查返回码。人员已接入地面定位；缺标定、倍率未知、投影失败或参考工况无效仍可使有框目标保持未知，正式接入必须验证这些降级状态。

头文件中的≤1秒、≤15秒、≥1fps是需求／说明，当前没有相应强制执行与本次硬件验收。此前五处初始化注释已由“约60秒返回Timeout”改为“超时控制预留，当前实现未启用”，属于说明纠正，没有增加超时机制。SDK卡死、低帧率、时戳倒退、相机离线后的主控行为须由产品定义并验证。[初始化说明](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:178)

<a id="十二问题清单后续重点与验证边界"></a>
<a id="sec-11"></a>

## 11. 源码问题与验证结论

<a id="121-已确认问题与影响"></a>
<a id="sub-11-1"></a>

### 11.1 已确认问题与影响

实现问题沿用 `6aaf99e` 等固定提交的证据，`cb5fd06` 重跑仍复现同一载荷用例失败。各轮增量见 11.7～11.12。

| 当前问题或边界 | 证据与影响 |
| --- | --- |
| OpenCV 载荷测试失败 | `cb5fd06` 启用交付测试时为 7/8，失败的六条断言与 `aa67258` 一致。`6aaf99e` 单变量诊断显示测试面积约 0.01404 m²，低于默认下限 0.2 m²，见 8.3 |
| UnderLoad缓存门控与旧几何 | 原始is_working门控与人员sanitize／作业条件不同；倍率、图像内容／尺寸不独立触发刷新，输出不是逐帧新足迹，见5.5.5 |
| 后台异常及输入防御 | worker没有catch；入队未复用1/3通道／尺寸限制，非法2通道可能后台越界读；前台catch不能保护线程入口 |
| 缓存状态与输出注释不精确 | STALE可表示重推失败保留未超龄旧区域；超龄清除不一定STALE；面积校验失败也可非零，见5.5.5 |
| UnderLoad初始化部分状态暂存 | 后续坏标定／掩膜失败可保留先前标定到下次初始化或释放；已白盒复现，不笼统称所有失败完整回滚，见4.3／8.3 |
| 人员／限位错误结果残留 | 未初始化、坏图／早期失败未统一清结果；冰雪已清结果，不能再称三组均残留 |
| 人员／限位非法热更新 | 仍直接保存；人员NMS使用处钳值，限位NMS仍未使用；npu_core_mask热更新不切核 |
| 人员固定下限、NMS与可选融合 | .05以下不能恢复，无Top-K、IoU浮点可能>1；可选跨路合并仍可能同角色冲突，默认关闭 |
| 左上越界像素框转换 | 人员／限位先裁左上但保留原宽高，可画大框并影响人员脚点／定位，见9.2 |
| near-load无工况立即告警不可达 | 参考点转换先将位置置未知，策略无法获得区内定位，见5.5.3 |
| 底层NV12与通用NCHW路径 | NV12查表贡献错误；通用infer标记模型格式但未重排NHWC，业务Rows固定NHWC避开后者 |
| 内部计时仍32位 | 公开int64时间戳不代表完整64位节流；负值／乘法溢出未统一处理，见9.3 |
| 载荷两模式和标定差异 | 框提示重试仍重复encoder，auto复用单次embedding；world_scale及运动门控在人员／载荷路径不同，见5.5.5 |
| 限位复位及颜色适配 | 已锁存，start=0无法靠合法角度武装重开；count示例漏读input_bgr；基本臂基准仍缺 |
| 业务 ABI 迁移 | 三组业务类名与图像类型已变，SONAME 分别为 2、4、3。core 早期的 load 签名变化仍须纳入配套库核对，见 9.1 |
| 限位和人员兼容库清理 | 6aaf99e 的限位和人员脚本产物缺少所需 compat 库。aa67258 的 4 个人员示例复现，包含新分割程序，见 8.3 |
| 单业务源码独立编译 | 完整 SDK 能提供 core 公共头与库。重编各业务源码还依赖客户日志头 `alg/alog.h`，仅提供当前 SDK 时三组均复现编译失败，见 8.8 |
| 竖屏启动的进程影响 | `run.sh` 先按名称结束三个进程，含 `wpa_supplicant`。没有检查进程是否占用相机，若设备的无线连接依赖该进程，终止它会影响连接，见 6.4 |
| 交付／其它限制 | 真实SDK/runtime、持续性能、现场精度未验收；ALOG注册竞争、底层重复load状态、Windows导出与Doxygen范围见对应章节 |

已失效的旧缺陷：通用infer未知头现在报ModelInvalidFormat；Release文件名与URL已统一；冰雪无两对象上限、支持三帧并清错误，相交框不再直接失效；限位结窗后已锁存。它们不证明其它边界已解决。

<a id="122-如何判断是否具备交付条件"></a>
<a id="sub-11-2"></a>

### 11.2 如何判断是否具备交付条件

`cb5fd06` 默认 CTest 5/5，启用 OpenCV 与交付打包后为 7/8，冰雪完整回归 11/11。两份 AArch64 ZIP 已构建并解包重编，载荷用例失败和未执行的设备验证见 [8.3](#sub-8-3)。

交付前需在实际设备固定头库／模型SHA／runtime，验证正分检测、颜色与坐标、人员真实标定和足迹、后台刷新／取消／释放、限位锁存／复位及穿孔边界、冰雪反光／白漆／遮挡与暗雪；采独立标注统计误报漏报，并测总墙钟延迟、峰值内存与长期稳定性。竖屏工具已交叉编译，设备上的相机／触屏与 Weston/Wayland 尚待验收；ABI变更须同步重编宿主。源码头中的响应时间是需求，不是本次硬件结果。

<a id="123-建议实施顺序"></a>
<a id="sub-11-3"></a>

### 11.3 建议实施顺序

1. 对齐三组业务错误结果契约并覆盖“旧告警→失败”，检查 OpenCV 及 11 个示例的 CI 覆盖，修复 `test_load_area`，核对部署脚本的 compat、运行库与模型来源。
2. 完成时间戳内部64位化及ABI迁移；验证人员新YOLOX／BGR／NMS正例与性能，修正越界框、NV12转色及底层通用输入布局。
3. 完成每路／倍率车体标定及C++正例验收；可选跨路合并先修角色冲突再启用。
4. 验证限位明确缓存与末次回退，明确基本臂、失败帧、时间戳和重开策略。
5. 对齐更新参数、相机、影子和逐对象结果契约，完善部署与板端持续验证。

<a id="124-本报告的验证边界"></a>
<a id="sub-11-4"></a>

### 11.4 本报告的验证边界

本轮从固定提交 `cb5fd06` 导出源码，复跑两套主机配置、交付测试、冰雪完整回归，并以 RK3576 SDK 构建和重编交付 ZIP。冰雪符号、分割示例、统计脚本、竖屏交叉构建及更早的安装、ABI、数值探针和板端记录按各自提交引用。

固定快照的分割和人员并发 CLI 用主机 stub 验证，NPU 掩码传递另用替身进程检查。aa67258 的 0.88、核绑定效果、板端 Qt 触控、相机、现场精度及持续性能仍待验收。

<a id="125-核验依据与复现入口"></a>
<a id="sub-11-5"></a>

### 11.5 核验依据与复现入口

| 对象 | 复核方式 |
| --- | --- |
| 固定源码 | `git -C /home/tronlong/lyp/code/edgevision show cb5fd06:路径` |
| 直接版本差异 | `git diff --find-renames aa67258 cb5fd06` |
| 公共契约／现行实现 | 三组业务头及.cpp、core后端／Rows、载荷自动／异步、限位锁存、冰雪工作面 |
| 主机构建与失败诊断 | 8.3 两套配置、冰雪 11 项示例回归，载荷诊断按 6aaf99e 历史探针解释 |
| 部署与版本 | 8.1、8.8、8.9、各模块 CMake 和生成版本头。已用真实 SDK 交叉编译，设备运行仍待验收 |
| 历史人员分支 | 11.8固定6139472；历史分叉未合入的描述只适用于当时，当前已合入 |

`cb5fd06` 日志与固定快照见 [8.3](#sub-8-3)，AArch64 打包和解包重编命令见 [8.9](#sub-8-9)。历史日志按提交记录。

<a id="127-相对旧基线的变化"></a>
<a id="sub-11-6"></a>

### 11.6 相对旧基线的变化

`e3e86d9 → 8aabec8` 的架构重构共 **30个提交、233个变更文件、14,839行增加、26,747行删除**，主要变化如下。后续更新见11.7。

| 旧版设施 | 本提交状态／替代 |
| --- | --- |
| `VisionTask`、`TaskConfig`、`MachineContext` | 已删除；客户 Detector、各模块 Config、`WorkingCondition` |
| `ModelRegistry` 跨任务共享 | 已删除；每个 Detector 新建自己的 RKNN 上下文 |
| `IFunctionPlugin`、hooks、静态登记、整库保留 | 已删除；三个业务共享库直接链接 core |
| `mock/x86/onnx/rknn` 后端工厂 | 只保留 RKNN；主机使用 `third_party/rknn_stub` |
| `include/evs/status.h`、`with_module()` | `types.h`、`make_error()` |
| `frame.h/preprocess.h/detection_decoder.h` | 合并为 `infer_prepost.h` |
| 旧homography、crane_pose、ground metrics | 旧设施已删除；现有person_calibration.cpp提供四点单应／去畸变，人员策略另算参考点距离与角度 |
| `evs::winch_ice`、`objects/valid` | `evs::winch_snow`；公开结果已无逐对象有效性 |
| `Logger` 默认桥、ring/sink、TaskDebug、取证与评测 | 已删除；保留 ALOG 回调与示例自有输出 |
| `tools/v4l2_detect`、共享内存、RGA、Qt 冰雪 demo | 当前跟踪树已删除 |
| 根 `configs/` 与通用配置解析 | 各 `modules/<库>/config/` 模板，由宿主读取 |

关键演进节点：`54ad8ec/4ad827b` 收敛 RKNN，`7d13ada/e1335eb/b1da4cf` 落地独立业务库并删除插件层，`290cc0e` 引入穿孔与示例，`b04c061` 增加版本化／安装／冒烟／CI，`31a2287/f760209` 清理旧基础设施，`d5fa9b8` 移动日志目录，`84762a3` 确定现行预后处理头名称，`8aabec8` 更新 README。

<a id="128-本轮增量核验"></a>
<a id="sub-11-7"></a>

### 11.7 前轮增量核验（历史：6367d2c）

`0836b37 → 6367d2c`：**7个提交、31个变更文件、2,400行增加、164行删除**。源码分支refactor，完整HEAD为6367d2cff3de6b19141aa007ba1ef59ba74aa27e，核验时工作区干净。

| 提交 | 当前实现变化 | 宿主与验证影响 |
| --- | --- | --- |
| eae4603 | WorkingCondition新增actual_lifting；UnderLoadDetector新增臂头输入；有限且≥1吨才启用载荷区域 | ABI与签名改变；面积计算占位返回2m；不足1吨仍返回人员，但不作区域报警 |
| eac3db4 | 限位及人员示例统一使用根models/；删除旧zch并新增person_detection.rknn | 避免同名限位模型部署来源不同；新人员文件与Python模型同SHA |
| c9d1bb7 | 冰雪失败清结果；取消2对象上限及x/y重排；无对象跳过HSV；预处理直接run | 旧OutOfRange数量分支与错误残留结论失效 |
| e839418 | 新增winch_snow_basic、单图／序列、YAML与逐帧输出、CLI测试 | 全部示例从9增至10，OpenCV主机测试从5增至6 |
| f8828ff | 固定连续3个有效超标推理帧才WARN；中断／错误／阈值变化清计数 | 不锁存、不按对象跟踪；加入隔离脚本RKNN runtime测试 |
| f2eccbc | 初始化始终校验模型契约，预热保留具体错误类别，补阶段日志 | warmup=false也拒绝错误尺寸／通道／输出；推理预热失败0x00083001 |
| 6367d2c | 格式调整、Release三个资源名及URL统一下划线 | 源码确认包名偏差已修复，未执行实际发布 |

该次6367d2c核验无OpenCV CTest 4/4、OpenCV＋10示例全量构建及CTest 6/6通过；真实模型／板端未验证。0836b37的人员单类YOLOX、BGR左上预处理、逐路NMS及64位公开时间戳仍保留；内部32位计时截断与其它未改缺陷继续按正文记录。

<a id="sub-11-8"></a>

### 11.8 五个指定提交与分支差异核验（6139472历史）

以下保留2026-11-06历史分叉核验；当前已合入该分支，不能将当时“未包含”用于现状。该轮五个完整SHA均能在本地Git解析，顺序和父链如下；没有把当前工作树40d812e当作6139472运行。共同祖先是eac3db4，目标五提交自身没有改冰雪／CI／冰雪示例；这些差异来自分叉未合入。

| 指定提交 | 最终核验结果 | 报告改动落点 |
| --- | --- | --- |
| `8890f01ef3ad553309fd0fc8f3c0534f5222a9ed` | 载荷区域从仅2m圆转为可选像素多边形映射；该提交识别仍占位，最终实现被后续足迹链替代；加臂头标定及倍率参数 | 5.5、6.2、9.1 |
| `6027f565706147e8acaba1682a4b8a2401197ae1` | load_area移植标定／掩膜／候选／几何／足迹校验，vendor JSON；通道兼容3项，新增test_load_area | 1.3、5.5.5、8.2～8.3 |
| `9cae6b4278ab46cf44be8752d4aa102335bfdb36` | 接入MobileSAM与inferRaw，新增来源／多边形显示结果、stub测试和手动板端脚本；“编码每帧一次”与源码重试重复编码不符 | 5.2、5.5.5、6.2、9.1 |
| `44dec8b9e9f9cfe5e5ce812da3efd962fb421094` | 两份模型实际入库；静态元数据和SHA已核对，README/YAML“不入库”滞后；无真实推理验收 | 6.6 |
| `61394725f7920ad8f74698ab831227e77caad7eb` | 新增臂况锚和闭式映射修正；NearLoad与载荷链运动跳过条件不同；新增足迹fixture与面积默认值不相容 | 5.5.5、8.3、11.1 |

本次复查把五提交的45个变更路径建立下表，按Git输出机械检查：**45/45归属，每个文件恰好一次**。这证明文件清单覆盖，不等同于每条分支都有测试或代码无缺陷；模型和第三方依赖的审查深度已单列。源码导出快照的153个文件逐一按Git blob SHA校验一致，诊断用例改在独立副本，原快照没有被探针修改。

| 文件组 | 文件数 | 核验内容与深度 | 报告位置 |
| --- | ---: | --- | --- |
| 仓库元数据 | 2 | ctags忽略项及变更说明；不改变推理契约 | 11.8 |
| 配套说明 | 4 | 逐项对照实现；模型不入库、运动跳过及编码次数等声明以源码为准 | 5.5.5、6.2、6.6 |
| 示例入口与适配 | 3 | CLI、全部load_area键值适配、JSON／标注及板端脚本；只编译，未上板 | 6.2、7.4 |
| 底层原始推理 | 2 | 借用输入、布局／类型、字节数、输出guard／shape及错误码 | 5.2、11.8 |
| 模型二进制 | 2 | 大小、SHA与嵌入元数据；没有真实推理或权重语义验收 | 6.6 |
| 公共业务类型 | 2 | 实际吊重注释、LoadArea参数、三组轮廓与来源／半径、ABI布局 | 5.5.5、9.1～9.3 |
| 人员构建 | 1 | 新增7个编译单元、私有JSON头路径、imgcodecs依赖；版本／SONAME未变 | 8.1～8.3、9.1 |
| 配置与样例 | 2 | 默认未启用SAM、臂头标定配对、全部载荷参数、标定臂况锚 | 5.5.5、5.8、9.3 |
| 臂况数学 | 1 | 中心外推、点／sigma缩放和A×H复合；固定朝向假设 | 5.5.5 |
| 人员标定 | 2 | 新增可选锚解析与map参数；NearLoad运动条件差异 | 5.5.2、5.5.5 |
| 人员主链 | 1 | UnderLoad装配、跳帧、足迹选择／回退、人员判区和结果发布 | 4.4、5.5、7.4 |
| 载荷实现与内部接口 | 16 | calibration／candidate／geometry／engine／mobilesam／polygon／segmentation各cpp和hpp，另config.hpp／log.hpp；日志过滤及去重也核查 | 5.5.5、6.1 |
| 内置第三方JSON | 1 | 核对依赖身份、作用域与解析调用；没有逐行审计24,765行第三方实现 | 1.3、5.5.5 |
| 测试装配与用例 | 4 | 条件编译／目标、SAM合成测试、臂况fixture失败及真实人员正例缺口 | 8.3、11.4 |
| 主机SDK桩 | 2 | 新增格式枚举及marker分流；忽略输入、固定embedding／mask的验证限制 | 5.2、8.3、11.8 |

与旧报告相比额外出现的16个差异路径属于分叉未合入，已归入冰雪／构建／发布核验：

| 路径（相对源码根） | 对应说明 |
| --- | --- |
| `.gitlab-ci.yml` | 8.6 |
| `CMakeLists.txt` | 6.2、8.3 |
| `docs/winch_snow.md` | 5.7、9.6 |
| `examples/README.md` | 6.2、8.3 |
| `examples/winch_snow/CMakeLists.txt` | 6.2、8.3 |
| `examples/winch_snow/README.md` | 6.2、8.3 |
| `examples/winch_snow/basic_demo/demo_common.h` | 6.2、8.3 |
| `examples/winch_snow/basic_demo/main.cpp` | 6.2、8.3 |
| `examples/winch_snow/build.sh` | 6.2、8.3 |
| `examples/winch_snow/tests/test_demo.py` | 6.2、8.3 |
| `modules/README.md` | 5.7、9.6 |
| `modules/winch_snow/config/winch_snow.yaml` | 5.7、9.6 |
| `modules/winch_snow/include/alg/winch_snow.h` | 5.7、9.6 |
| `modules/winch_snow/src/snow_measurement.cpp` | 5.7、9.6 |
| `modules/winch_snow/src/winch_snow.cpp` | 5.7、9.6 |
| `tests/test_winch_snow.cpp` | 5.7、9.6 |

覆盖范围由 `git diff --name-status eac3db4 6139472` 与 `git diff --name-status 6367d2c 6139472` 交叉核对；包括公共头／算法／配置／示例／测试／stub／构建／文档／模型身份。第三方JSON仅核对依赖归属和使用位置，模型权重只核对静态身份，均不宣称逐行或数值正确性审计。原有人员检测、限位、预处理和Python工具未改部分沿用明确标注的历史核查边界。

本轮追加的实测证据：两组构建及CTest、载荷失败reason与单变量fixture对照、冰雪错误残留／预热契约探针、UnderLoad结构布局探针、stub模块打包；第二轮另加SAM错误decoder延迟失败及原示例YAML适配探针。尚缺真实多输入runtime／SAM数值、内参和畸变下的动态修正投影、载荷轮廓与人员正例告警集成、贴边／孔洞／多候选、最大3次SAM总延迟及板端长期运行。verify_board.sh只有运行和产物输出，没有精度／来源断言，文件存在不能作为板测通过证据。

新增原始张量通路的边界也须单列：inferRaw只接收uint8或float32借用输入，按n_elems截取所需字节；不做输入缩放、YOLO解码或输出有限性验证。guard负责释放成功取得的SDK输出；源码对异常runtime的输出维数上限／空buf防御弱于旧inferImpl，属于尚未注入验证的健壮性缺口。stub忽略所有输入数值、坐标和布局，encoder全0、decoder固定IoU和中心方块，主机通过不能证明真实张量转换或提示框正确。

<a id="sub-11-9"></a>

### 11.9 从 7d47290 到 6aaf99e 的变更

| 提交 | 核对结果 | 对应位置 |
| --- | --- | --- |
| `783fed6` | 三组业务类型与检测类拆分，SONAME 更新。根 models/ 七份文件改名，移除三个人员模型别名。三类脚本传递自定义 CMake 包目录，人员补拷两份 SAM 及独立臂头文件。冰雪资源及配置按模型覆盖规则暂存 | 6.2、6.6、8.1、9.1、四 API 专文 11 |
| `815d83d` | 新增独立竖屏标定工程，复用原有几何与标定实现，修改触屏布局与构建运行入口 | 6.4、8.3 |
| `658cd68` | 合并前两条开发线，现行树包含接口变更和竖屏工具 | 当前固定版本 |
| `6aaf99e` | 仅改竖屏 `run.sh`，在选取程序和设置 Wayland 环境之前发出三次按名称的进程终止请求 | 6.4 |

`git diff --find-renames 7d47290..6aaf99e` 列出 120 个净变更路径，其中竖屏工具 49、业务模块 23、示例 24、模型 11、测试 5、其余根构建／核心头／文档 8。模型改名按一条路径计算。导出的 260 个跟踪文件均逐项比对 Git blob 与执行位。文件清单及差异（历史日志 `snapshot-manifest.tsv`）上轮 7d47290 的范围见下文历史记录。

#### 7d47290 历史核验范围

相对5d1766e的140个净变更路径按下表归属；相对6139472另核132个路径，用于识别原人员分支没有的冰雪／构建改动。文件数只证明范围清单，不表示每个分支都实测或不存在缺陷。

| 文件组 | 净变更路径数 |
| --- | ---: |
| `examples/height_limit/` | 13 |
| `examples/person_detection/` | 7 |
| `examples/winch_snow/` | 1 |
| `include/` | 1 |
| `models/` | 9 |
| `modules/height_limit/` | 8 |
| `modules/person_detection/` | 27 |
| `modules/winch_snow/` | 6 |
| `src/` | 3 |
| `tests/` | 6 |
| `third_party/` | 2 |
| `tools/distance_calibration_demo/` | 48 |
| `其它公共头／构建／文档` | 9 |

7d47290 的业务更新包括：NearLoad独立臂头模型、自动SAM及异步缓存见5.5；限位锁存、颜色和穿孔阈值见5.6；独立工况／core三参load及版本见9.1；冰雪HSV收回和相交框独立计量见5.7及四API专文3.4；模型新身份见6.6；Qt工具见6.4。任意有限越界分数钳值不能被解释成仅容忍微小量化误差，后端未知通用头报错也不代表业务切换为80类。

源码仍有与实现不完全相符的注释，例如相机号打包、载荷缓存STALE／失败面积、限位score下边界、count示例颜色读取。报告按实现描述并标出差异，不把注释或提交标题当验收证据。

<a id="sub-11-10"></a>

### 11.10 6aaf99e 的审计覆盖和验证深度

| 范围 | 本轮证据 | 尚缺的证据 |
| --- | --- | --- |
| 公共接口、模型和部署 | 固定提交差异、模型 blob 与 SHA-256、安装及三模块打包、ELF 导出与宿主示例。三组业务交叉构建及依赖文件对照及 SDK 搬迁和动态加载对照 | 跨版本混用、不同工具链 ABI、板端运行依赖 |
| 人员和载荷 | 主机测试、载荷失败单变量对照、同步／异步告警正分探针、1 ms 时间戳回绕。其它载荷探针保留历史提交 | 真实 SAM 张量、并发压力及现场误报漏报 |
| 冰雪和限位 | 主机合成测试、冰雪示例 11 项和公共 API 32 条断言，形状、薄图、CLI、时间戳时序、旧缓存迁移及限位周期探针 | 真实相机、工作面反光与遮挡、安装 ROI、时延和精度 |
| 竖屏标定工具 | 布局和启动源码、aarch64 构建、ELF 架构 | 板端运行、触控、相机及 Wi-Fi 行为 |
| 后端、日志和 Python | 核心输出形状和薄图边界、回调异常、16 个 Python AST，另有本地 CI 脚本和替身发布 | SDK 内部、真实后端和未重跑的历史工具测试 |

<a id="sub-11-11"></a>

### 11.11 从 6aaf99e 到 aa67258 的变更

| 提交 | 变更 | 正文 |
| --- | --- | --- |
| `6c6f230` | 增加 `person_segment_batch`，根工程和人员示例的构建入口均可生成该目标 | [6.2](#sub-6-2) |
| `54d8858` | 竖屏四点标定增加平移缩放、十字与选点交互，并新增缩放冒烟测试 | [6.4](#sub-6-4) |
| `26f156b` | 增加三个人员场景的串行、并发和单通道耗时统计 | [6.2](#sub-6-2) |
| `cf7b66b` | UnderLoad YAML 将自动分割稳定性阈值改为 0.88，C++ 配置默认值仍为 0.95 | [5.5.5](#sub-5-5-5) |
| `aa67258` | 并发脚本增加 NPU 核掩码选项，并经环境变量传给后端 | [6.2](#sub-6-2) |

| 源码目录 | 核查的净变更路径（相对目录） |
| --- | --- |
| `examples/person_detection/` | `CMakeLists.txt`、`README.md`、`build.sh`、`bench_concurrent.sh`、`segment_batch_demo/demo_common.h`、`segment_batch_demo/main.cpp` |
| `modules/person_detection/config/` | `person_under_load.yaml` |
| `tools/distance_calibration_demo_portrait/` | `README.md`、`src/ui/four_point_tab.cpp`、`src/ui/ground_view.cpp`、`src/ui/ground_view.h`、`tests/test_ui_smoke.cpp` |

增量共 12 个路径，涉及人员示例 6 个、人员 YAML 1 个、竖屏标定工具 5 个。冰雪模块及示例、核心源文件、各业务公共头和入库模型均无差异。核对命令为 `git -C /home/tronlong/lyp/code/edgevision diff --name-status 6aaf99e aa67258`。实测范围见 [8.3](#sub-8-3)。

<a id="sub-11-12"></a>

### 11.12 从 aa67258 到 cb5fd06 的变更

按 `git diff --name-status aa67258 cb5fd06` 复核了一个提交的全部 19 个净变更路径。差异集中于 CMake、交付说明与测试，业务公共头、算法实现和入库模型的 Git 对象相同。

| 路径 | 变更 |
| --- | --- |
| `CMakeLists.txt` | 打包开关、输出路径与依赖检查；安装入口旁增加示例打包目标与测试注册 |
| `cmake/DeliveryPackaging.cmake`、`cmake/BuildDeliveryPackage.cmake`、`cmake/StageDeliveryPackage.cmake` | 读取清单、生成构建缓存、隔离构建、清理旧 ZIP、校验 ELF 和写包 |
| `cmake/DemoModelConfig.cmake`、`cmake/aarch64-linux-gnu.toolchain.cmake` | 共用 YAML 模型路径改写；缓存交叉编译器和 SDK 搜索根 |
| `cmake/delivery/README.md`、`cmake/delivery/height_limit.cmake`、`cmake/delivery/winch_snow.cmake` | 构建说明及两份包的内容清单 |
| `cmake/delivery/readme/height_limit.md`、`cmake/delivery/readme/winch_snow.md` | 包内运行、重编和目标系统依赖说明 |
| `cmake/delivery/standalone/height_limit/CMakeLists.txt`、`cmake/delivery/standalone/winch_snow/CMakeLists.txt` | 解压后分别编译六个限位示例和一个冰雪示例 |
| `examples/height_limit/CMakeLists.txt`、`examples/winch_snow/CMakeLists.txt`、`examples/winch_snow/stage_resources.cmake` | 示例最低 CMake 版本改为 3.14；交付子构建跳过旧 glibc shim；冰雪交付可执行文件使用相对配置路径，资源由打包脚本处理 |
| `modules/height_limit/CMakeLists.txt`、`modules/winch_snow/CMakeLists.txt` | 交付子构建链接统一选定的 OpenCV 导入目标 |
| `tests/test_delivery_packaging.py` | 构建目标、ZIP 内容和依赖、解包重编、主机运行、输出目录与错误清理回归 |

<a id="sec-12"></a>

## 12. 设备与宿主异常排查

按“加载→输入→推理／解码→映射→业务状态→宿主执行”逐段定位。下表是从已核查实现整理的排查顺序，不表示这些症状全部做过设备复现。

| 症状 | 按顺序检查 | 详细入口 |
| --- | --- | --- |
| 程序启动即找不到so／符号 | 核对ELF架构、实际加载库、SONAME和库搜索路径；现行 height、snow、person 的 SONAME 分别为 .so.4、.so.3、.so.2。按本版实际类型重编宿主 | 8.1、8.5、8.8、9.1 |
| 编译提示缺evs/export.h、EvsStatus或旧冰雪detect | 更新include为evs/types.h、枚举名为EvsErrorCode、冰雪调用补工况；同步头库重编。根工程导出的业务 target 已传递 core | 8.8、9.1 |
| 旧构建树仍报CalibrationSet链接失败 | 核对是否已到a0aa869之后并重配；现测试直接编入实现且已通过，区别旧产物／旧配置与当前源码 | 8.3.3、8.7 |
| 冰雪成功但没有推理 | 检查is_working是否为1；合法图像会成功跳帧，冰雪工况只有 is_working，跳过时耗时为 0 且保留相机号 | 5.7.1、9.6 |
| 错误调用后仍读到报警或旧框 | 人员／限位当前仍可残留结果；冰雪错误已清结果及计数。核对实际加载库与返回码，勿消费失败结果 | 4.4、9.5～9.6 |
| 模块包找不到CMake配置／alog.h | 模块tar不含全仓CMake包，手工指定include与lib或使用完整SDK；alog.h使用客户配套头 | 8.3.4、8.8、9.7 |
| 初始化失败或更换配置没有生效 | 先读完整模块错误码；核对模型、标定及工作目录、OpenCV开关；已初始化再次initialize会忽略新配置，更换模型／标定须释放重建 | 4.3、5.8、9.5 |
| 返回0但始终没有框 | 确认不是stub；人员当前需单类YOLOX、内部BGR／左上letterbox；检查固定0.05下限、NMS及周期。直接调用底层infer时区分未识别检测头返回 0x2003 与已识别但无目标返回 0 | 5.1～5.3、5.5.1 |
| 调低人员confidence仍没有更多影子框 | shadow已受0.05下限和业务NMS过滤；nms_threshold也会改变影子列表，不能仅调confidence | 5.5.1、5.8 |
| 换新版库后抽帧异常或宿主崩溃 | 同步新的int64_t时间戳公共头并重编全部调用方；内部计时仍取低32位，检查大时间差、负值和时戳回退 | 8.3.6、9.1、9.3 |
| 框在左上边缘被画大或位置不准 | 区分归一化中心框与客户像素左上框；不要重复逆映射；检查已知左上越界裁剪问题及末行列预处理边界 | 5.1、9.2 |
| 人员有框但距离／角度是-1 | 先区分shadow与display；核对适用JSON是否加载、宽高比／镜像／世界坐标、臂头zoom_ratio及投影有效性，吊钩参考还需有效工况 | 5.5.1～5.5.3 |
| 多倍率定位突变或地面坐标偏移 | 检查是否跨越最近倍率选择边界，当前不插值；确认各路／倍率各自标定，且世界点使用同一车体原点和方向 | 5.5.2、7.1 |
| 人员区内目标未报警或报警不连续 | 核对工况、任务区域与参考点、3次实际推理计数；节流和未知观察保持计数、静止清零，未知位置不触发区域报警；无效工况near-load分支有限制 | 5.5.3、7.4 |
| 人员目标数量或来源异常 | 默认跨路不去重；来源看两个平行数组，未配置video_channel时为空；合并ON存在重复角色同组缺陷，标量camera_channel不可代替来源数组 | 5.5.4、9.4 |
| 限位没有推理或一直Unknown | 检查图像合法性、工况、起止角度、detect_period_ms及图像时间戳；窗外／跳帧inferred=false，有框无OpenCV也只能判断未知姿态 | 5.6、7.5 |
| 限位最终状态与当前框不同 | 最终状态可来自窗口内最高检测分的明确观察；角度超窗不推理也可结窗。分开读inferred、decided、detections和switch_state | 5.6.2、7.8.3 |
| 限位未安装却不报警或过早结束 | 先看是否decided；排查confidence=0零分框、时间戳倒退、静止超时和窗口重开；Unknown不自动报警 | 5.6.1～5.6.2、9.3 |
| UnderLoad首帧回退／返回旧多边形 | 查cache state/age、模型路径、is_working与吊重；换倍率／图像不单独触发刷新，人员节流也不阻止异步提交 | 5.5.5、9.3 |
| 限位结窗后不再推理 | 查锁存；需真实有效角度<start后回区间，start=0须重建；坏图仍先报错 | 5.6.2、7.5 |
| 冰雪比例为-1但仍有候选 | 检查业务置信度、工作面边界与质量门；相交框已独立计量，不再仅因相交失效；无有效计量为-1，成功检测此时不会WARN；不要按0%解释 | 5.7、9.6 |
| 冰雪不报警或报警中断 | 须连续3个有效超标推理帧；检查动作跳过、工作面提取与质量、阈值实际变化及错误重置；已无两对象上限 | 5.7、9.5～9.6 |
| 没日志、日志丢失或耗时偏高 | 使用客户配套alog.h注册core导出的回调，避免再嵌入另一份日志归档；异步保存需复制消息，回调同步耗时计入调用 | 6.1、9.7 |
| 示例能编译但板端启动失败 | 交付 ZIP 从 `readme/runtime-dependencies.txt` 核对系统依赖；历史脚本产物另查 compat 文件是否被删除。核对 RKNN、OpenCV 传递依赖、工作目录、模型身份和目标 ABI | 6.2、8.5、8.9 |

现场保留固定提交、宿主及库哈希、实际加载路径、模型身份、各路图像尺寸／格式／时间戳、同步工况、实际配置与标定、返回码及完整结果。先确定哪一步开始偏离预期，再修改模型、配置或业务逻辑。

<a id="sec-13"></a>

## 13. 源码定位索引

源码链接打开工作树，当前固定对象可用 `git -C /home/tronlong/lyp/code/edgevision show cb5fd06:路径` 读取。历史探针按注明的提交查询。

| 当前源码入口 | 阅读内容 |
| --- | --- |
| [CMakeLists.txt:25](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:25) | core、选项、SDK／stub及安装 |
| [DeliveryPackaging.cmake](/home/tronlong/lyp/code/edgevision/cmake/DeliveryPackaging.cmake) · [StageDeliveryPackage.cmake](/home/tronlong/lyp/code/edgevision/cmake/StageDeliveryPackage.cmake) | 交付目标、包清单及 ELF 校验 |
| [modules/person_detection/include/alg/person_detection.h:44](/home/tronlong/lyp/code/edgevision/modules/person_detection/include/alg/person_detection.h:44) | 独立工况、双模型、自动／异步配置与结果 |
| [modules/person_detection/src/person_detection.cpp:449](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:449) | 后台刷新、缓存及门控 |
| [modules/person_detection/src/person_detection.cpp:1179](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1179) | 人员装配与多路推理 |
| [modules/person_detection/src/person_detection.cpp:1701](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1701) | UnderLoad生命周期与结果发布 |
| [modules/person_detection/src/person_calibration.cpp:734](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:734) | 人员臂头臂况修正 |
| [modules/person_detection/src/boom_condition.h:44](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/boom_condition.h:44) | 闭式平移／高度缩放 |
| [modules/person_detection/src/load_area/load_area_engine.cpp:239](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/load_area/load_area_engine.cpp:239) | 载荷几何／自动区域选择 |
| [modules/person_detection/src/load_area/mobilesam.cpp:525](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/load_area/mobilesam.cpp:525) | 自动SAM点阵与token筛选 |
| [modules/person_detection/src/load_area/calibration.cpp:195](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/load_area/calibration.cpp:195) | 载荷标定与单位 |
| [modules/person_detection/src/load_area/polygon.cpp:117](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/load_area/polygon.cpp:117) | 足迹有效性 |
| [modules/height_limit/include/alg/height_limit.h:71](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:71) | 独立工况、颜色及穿孔阈值 |
| [modules/height_limit/src/height_limit.cpp:302](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:302) | 结窗取证／锁存／重开 |
| [modules/height_limit/src/height_limit_threading.cpp:421](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.cpp:421) | score上下阈值比较 |
| [modules/winch_snow/include/alg/winch_snow.h:60](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:60) | 工况／三个阈值／结果 |
| [modules/winch_snow/src/winch_snow.cpp:304](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:304) | NMS保留框独立计量 |
| [modules/winch_snow/src/work_surface.cpp:245](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/work_surface.cpp:245) | 工作面一致性与边界 |
| [modules/winch_snow/src/snow_measurement.cpp:222](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:222) | 质量门与分母 |
| [modules/winch_snow/src/snow_measurement.h:28](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.h:28) | 私有HSV默认值 |
| [include/evs/rknn_backend.h:74](/home/tronlong/lyp/code/edgevision/include/evs/rknn_backend.h:74) | load三参及原始输入API |
| [src/backend/rknn/rknn_backend.cpp:613](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:613) | 通用头不识别报错 |
| [src/backend/rknn/detection_rows.h:107](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:107) | 分数及exp参数钳值 |
| [src/backend/rknn/yolo_decode.h:1001](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:1001) | 通用头分派 |
| [src/preprocess.cpp:177](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:177) | 缩放／letterbox／边缘 |
| [src/detection_decoder.cpp:325](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:325) | decoder闭集工厂 |
| [third_party/alog/src/alog.cpp:14](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:14) | 日志所有权／并发 |
| [third_party/rknn_stub/stub.c:51](/home/tronlong/lyp/code/edgevision/third_party/rknn_stub/stub.c:51) | 检测与SAM模拟模式 |
| [tests/test_load_area.cpp:305](/home/tronlong/lyp/code/edgevision/tests/test_load_area.cpp:305) | 失败的臂况fixture |
| [tests/test_winch_snow.cpp:652](/home/tronlong/lyp/code/edgevision/tests/test_winch_snow.cpp:652) | 相交框／三帧回归 |
| [tests/test_height_limit.cpp:249](/home/tronlong/lyp/code/edgevision/tests/test_height_limit.cpp:249) | 锁存／复位回归 |
| [tests/CMakeLists.txt:1](/home/tronlong/lyp/code/edgevision/tests/CMakeLists.txt:1) | 测试注册与隔离runtime |
| [examples/person_detection/under_load_demo/main.cpp:88](/home/tronlong/lyp/code/edgevision/examples/person_detection/under_load_demo/main.cpp:88) | 异步等待与工况CLI |
| [examples/height_limit/count_demo/demo_common.h:175](/home/tronlong/lyp/code/edgevision/examples/height_limit/count_demo/demo_common.h:175) | 漏读input_bgr |
| [examples/height_limit/batch_demo/main.cpp:193](/home/tronlong/lyp/code/edgevision/examples/height_limit/batch_demo/main.cpp:193) | 逐图复位及start=0限制 |
| [examples/winch_snow/tests/test_demo.py:1](/home/tronlong/lyp/code/edgevision/examples/winch_snow/tests/test_demo.py:1) | 完整示例回归 |
| [tools/distance_calibration_demo/CMakeLists.txt:1](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo/CMakeLists.txt:1) | 独立依赖／dc_tests |
| [tools/distance_calibration_demo/src/calibrate/ground_model.cpp:139](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo/src/calibrate/ground_model.cpp:139) | 单应／PnP／JSON |
| [tools/distance_calibration_demo/src/ui/four_point_tab.cpp:934](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo/src/ui/four_point_tab.cpp:934) | 四点交互与双映射 |
| [tools/distance_calibration_demo/src/ui/touch_number_dialog.cpp:1](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo/src/ui/touch_number_dialog.cpp:1) | 触屏数字输入 |
| [tools/distance_calibration_demo_portrait/run.sh:1](/home/tronlong/lyp/code/edgevision/tools/distance_calibration_demo_portrait/run.sh:1) | 竖屏启动顺序与进程影响 |
| [.gitlab-ci.yml:88](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:88) | 上传名与链接 |
| [cmake/PackageModules.cmake:20](/home/tronlong/lyp/code/edgevision/cmake/PackageModules.cmake:20) | 组件打包 |
