# EdgeVision 仓库深度分析报告

> **固定源码基线**：`6367d2cff3de6b19141aa007ba1ef59ba74aa27e`，核验日期：2026-11-03。
> 源码仓库：`/home/tronlong/lyp/code/edgevision`；核验分支：`refactor`，开始检查时 HEAD 等于目标提交，源码工作区干净。
> 核验方式：复核 `0836b37 → 6367d2c` 的7个提交、31个变更文件，重跑无OpenCV及OpenCV＋全部示例两组主机构建与CTest。安装宿主、打包及旧探针保留原提交，未转作本版实测。

**阅读提示**：本报告用于源码维护、宿主接入和技术交接。先看一个人员框如何变成告警，再查模块实现、接口与验证边界。

**项目定位**：EdgeVision接收图像和起重机工况，返回人员、限位开关或卷扬冰雪的检测结果。相机采集、界面显示和实际执行报警由主控程序负责。

**当前三个业务功能的状态：**

| 功能 | 代码现在做了什么 | 还缺什么／有什么限制 |
| --- | --- | --- |
| 人员检测 | 单类YOLOX、BGR左上letterbox、逐路NMS、四点标定、多倍率及区域告警 | 影子列表有0.05下限及NMS；真实模型／现场告警未验收，可选跨路合并仍有误合风险 |
| 高度限位 | 先按角度／周期筛帧，窗口内缓存最高置信度的明确安装判定 | 无明确判定才回退末次观察；基本臂条件未落实，穿孔效果未现场验收 |
| 卷扬冰雪 | 非作业时卷扬定位＋框内HSV面积粗估；is_working=1跳过检测 | 连续3个推理帧有效超标才报警，错误清结果；公开比例仍不含逐对象有效性，现场计量未验收 |

**覆盖范围**：公共接口、预处理、RKNN推理与解码、三组业务、日志、构建、测试和示例。本轮重点为冰雪错误清结果、取消两对象上限、连续三帧告警、初始化模型契约，以及载荷下方人员新增臂头图像和吊重门控。当前主机无OpenCV CTest 4/4，OpenCV＋10个示例全量编译及CTest 6/6；冰雪新增隔离脚本runtime测试覆盖正分、时序与错误场景。WorkingCondition新增actual_lifting且UnderLoadDetector签名变化，宿主须同步头库重编。真实NPU、精度和现场效果未验证。详见[第八章](#sec-08)与[11.7](#sub-11-7)。

| 你想了解什么 | 建议阅读顺序 |
| --- | --- |
| 先把项目看懂 | [7.1：人员框到告警](#sub-7-1) → [4.1：库之间的分工](#sub-4-1) → [1.4：术语](#sub-1-4) |
| 看三个功能的实现与缺口 | [5.5：人员](#sub-5-5)、[5.6：限位](#sub-5-6)、[5.7：冰雪](#sub-5-7) |
| 编写主控接入代码 | [8.8：业务库链接与部署](#sub-8-8) → [7.8.1：最小调用](#sub-7-8-1) → [第九章：输入输出约定](#sec-09) |
| 自己重跑验证 | [8.3：C++构建与测试](#sub-8-3)、[8.4：Python工具测试](#sub-8-4) |
| 排查接入或运行异常 | [第12章：按症状定位](#sec-12) → [11.1：已确认问题](#sub-11-1) |
| 判断目前能否交付、优先修哪里 | [11.1：问题及影响](#sub-11-1)、[11.3：建议顺序](#sub-11-3) |
| 查代码证据、旧版变化 | [1.3：文件覆盖](#sub-1-3)、[第13章：源码定位](#sec-13)；[11.6：架构迁移](#sub-11-6)、[11.7：本轮更新](#sub-11-7) |

阅读时区分五种结论：**本次实测**是实际执行所得；**源码确认**是读到实现；**推导风险**是从调用条件推出的影响；**历史记录**属于其它提交；**未验证**表示本次没有执行对应链路。源码相对路径均以仓库根为准，链接行号对应本报告固定提交，后续可用 `git show 6367d2c:<路径>` 复核。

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
  - [5.6 高度限位库](#sub-5-6)
    - [5.6.1 模型、观察结果与状态枚举](#sub-5-6-1)
    - [5.6.2 检测窗口](#sub-5-6-2)
    - [5.6.3 OpenCV 穿孔启发式](#sub-5-6-3)
  - [5.7 卷扬冰雪库](#sub-5-7)
    - [5.7.1 新接口与编译状态](#sub-5-7-1)
    - [5.7.2 候选、业务对象与像素裁剪](#sub-5-7-2)
    - [5.7.3 HSV 面积与有效性](#sub-5-7-3)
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
    - [8.3.1 默认配置：构建与CTest 4/4](#sub-8-3-1)
    - [8.3.2 日志内嵌与符号验证](#sub-8-3-2)
    - [8.3.3 OpenCV：全量构建与CTest 5/5](#sub-8-3-3)
    - [8.3.4 安装、动态依赖与外部调用](#sub-8-3-4)
    - [8.3.5 示例编译与独立构建历史](#sub-8-3-5)
    - [8.3.6 定向探针与历史边界](#sub-8-3-6)
  - [8.4 Python工具测试与可复现环境](#sub-8-4)
  - [8.5 交叉编译与板端部署](#sub-8-5)
  - [8.6 CI与风格检查的覆盖范围](#sub-8-6)
  - [8.7 历史测试与板端记录的使用限制](#sub-8-7)
  - [8.8 业务共享库的链接与部署](#sub-8-8)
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
  - [11.7 本轮增量核验](#sub-11-7)
- [12. 设备与宿主异常排查](#sec-12)
- [13. 源码定位索引](#sec-13)

<a id="一仓库概述"></a>
<a id="sec-01"></a>

## 1. 仓库概述与核验范围

<a id="11-产品定位与现行交付"></a>
<a id="sub-1-1"></a>

### 1.1 产品定位、固定版本与交付

源码根为 `/home/tronlong/lyp/code/edgevision`，本文固定分析 `refactor` 的 `6367d2cff3de6b19141aa007ba1ef59ba74aa27e`；资料目录与源码仓库分开管理。

EdgeVision 是面向起重机安全检测的 C++17 同步算法库。宿主负责采集图像、装配工况、读取 YAML、调度实例和执行报警联锁；业务库把输入图像变成客户结构中的检测结果。当前正式推理实现只有 RKNN，主机调试用同一后端链接桩运行时。[构建入口](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:25)

| 交付库／目标 | 功能号 | 公共入口 | 当前能力 |
| --- | --- | --- | --- |
| `person_detection` / `libperson_detection.so.1` | `0x0004/0x0005/0x0006` | `evs::person::{NearLoadDetector,UnderLoadDetector,UnderBoomDetector}` | 单类YOLOX、BGR左上预处理、逐路NMS、地面定位与区域告警；可选跨路合并 |
| `height_limit` / `libheight_limit.so.2` | `0x0007` | `evs::height_limit::Detector` | 单类 YOLOX、窗口状态机、可选 OpenCV 穿孔判定 |
| `winch_snow` / `libwinch_snow.so.1` | `0x0008` | `evs::winch_snow::Detector` | 单类卷扬定位＋HSV 面积粗估；OpenCV产品库编译通过 |
| `evs_core` / `libevs_core.so.1` | 底层无固定业务号 | `RknnBackend`、`Preprocessor`、`create_decoder()` | 模型加载、预处理、推理、检测头解析、坐标逆映射 |
| 内嵌ALOG（不单独交付） | 无 | core导出的 `alg_log_set_cb()` | PIC静态归档仅链接进core；宿主使用客户集成套件的alog.h |

三个业务库均为独立共享库，通过普通 C++ 符号直接调用，不再是旧登记插件。预处理和解码已合入core；core内部包含 `detection_rows.h` 与 `yolo_decode.h`，会做网格、DFL、筛选和 NMS，不能理解为只返回原始 SDK 张量。[核心实际编译单元](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:32)、[后端输出分流](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:433)

<a id="sub-1-2"></a>

### 1.2 核验层次

| 层次 | 核验内容 | 结论边界 |
| --- | --- | --- |
| 固定版本与增量 | 6367d2c完整提交；0836b37之后7个提交、31个变更文件 | 不把可移动分支名当作固定源码 |
| 静态源码 | 公共头、核心处理、三组业务、标定／倍率、配置、日志及示例 | 说明实际路径与触发条件，不保证所有缺陷均已发现 |
| 当前主机构建与测试 | 无OpenCV 4/4、OpenCV 6/6；10个示例编译；安装宿主及打包为0836b37历史记录 | 使用stub；人员预处理／NMS、时间戳和布局另用定向探针，详见8.3 |
| 独立源码探针 | 0836b37验证人员预处理、分数下限／NMS、时间戳及ImageData布局；本轮未重复这些探针 | 独立探针不计入CTest，不是板端验证 |
| 历史证据 | Python、旧数值探针和CI模拟均标明原提交 | 不转写为当前硬件或最新接口验收 |
| 目标设备与现场 | 本轮未执行真实NPU、模型、相机、精度及长期运行 | 缺失证据与交付条件见11.2、11.4 |

本轮重新核验7个提交并执行主机验证；历史结果不转写为新模型或硬件验收结论。

<a id="126-源码规模与核查覆盖"></a>
<a id="sub-1-3"></a>

### 1.3 源文件覆盖索引

下表按职责对应正文，通配符只匹配固定提交中的跟踪文件。原有源文件及新增冰雪示例的3个C++／头／Python文件均有归属；“覆盖”表示说明职责、活动入口或关键限制，不等于逐行审计，也不表示模型权重和SDK内部可审查。

| 文件或文件组（相对源码根） | 处理范围 | 正文位置 |
| --- | --- | --- |
| `include/evs/types.h`（已合并原export.h） | 错误／结果／内部Target与符号导出 | 9.1、9.5、8.1 |
| `include/evs/infer_prepost.h`、`src/preprocess.cpp` | 底层Frame、预处理和坐标逆映射 | 5.1、7.3、9.2 |
| `include/evs/rknn_backend.h`、`src/backend/rknn/rknn_backend.cpp` | SDK生命周期、输入布局、两条输出通路 | 5.2、5.3 |
| `src/backend/rknn/detection_rows.h`、`src/backend/rknn/yolo_decode.h` | 显式单类YOLOX及通用检测头／NMS | 5.3 |
| `src/detection_decoder.cpp` | 行矩阵转Target，闭集decoder工厂 | 5.4 |
| `modules/include/alg/alg_common.h` | 客户图像、工况、像素框与模块号 | 9.1～9.4 |
| `modules/person_detection/include/alg/person_detection.h`、`modules/person_detection/src/person_detection.cpp` | 三种任务入口、来源数组、节流、合并与告警 | 5.5、7.4、9.4 |
| `modules/person_detection/src/person_calibration.*` | JSON、单应、去畸变、镜像与最近倍率 | 5.5.2 |
| `modules/height_limit/include/alg/height_limit.h`、`modules/height_limit/src/height_limit.cpp` | 窗口、周期、观察缓存、枚举及结果 | 5.6、7.5 |
| `modules/height_limit/src/height_limit_mount.*`、`modules/height_limit/src/height_limit_threading.*` | 重锤ROI与穿孔启发式；threading不指线程 | 5.6.3 |
| `modules/winch_snow/include/alg/winch_snow.h`、`modules/winch_snow/src/*` | 卷扬候选、业务对象、HSV与公开比例 | 5.7、7.6、9.6 |
| `third_party/alog/include/alg/alog.h`、`third_party/alog/src/alog.cpp` | 同步日志回调、所有权与并发边界 | 6.1、9.7 |
| `third_party/rknn_stub/include/rknn_api.h`、`third_party/rknn_stub/stub.c` | 最小SDK与全零输出桩，不执行模型 | 8.3.1 |
| `tests/*.cpp`、`tests/test_util.h` | 五个C++测试程序及断言工具；冰雪同源另编隔离脚本runtime以验证时序、契约和异常 | 8.3、11.1 |
| `examples/height_limit/*_demo/main.cpp`、`examples/height_limit/*_demo/demo_common.h` | 六种限位场景、配置适配、批量标注；重复头按内容对照 | 6.2、8.3.5 |
| `examples/person_detection/*_demo/main.cpp`、`examples/person_detection/*_demo/demo_common.h` | 三种人员场景、输入路由、标定配置与JSON／图片输出 | 6.2、8.3.5 |
| `examples/winch_snow/basic_demo/main.cpp`、`examples/winch_snow/basic_demo/demo_common.h`、`examples/winch_snow/tests/test_demo.py` | 单图／序列、YAML模板适配与序列字段校验、RGB输入、逐帧JSON与标注、CLI回归 | 6.2、8.3.5 |
| `examples/*/build.sh`、`examples/*/compat/*` | 交叉构建／复制部署与glibc兼容代码的限制 | 6.2、8.5 |
| `examples/person_detection_py/person_detect.py` | 独立单类RKNN推理与可选地面测量 | 6.3 |
| `examples/person_detection_py/code/calibration.py`、`examples/person_detection_py/code/ground_geometry.py` | 内参与地面几何、误差统计 | 6.4 |
| `examples/person_detection_py/code/*_app.py` | 相机、标定、地面及桌面窗口与资源生命周期 | 6.4 |
| `examples/person_detection_py/code/app_runtime.py`、`examples/person_detection_py/code/launch.py` | 可写数据目录、解释器与依赖启动入口 | 6.4、6.5 |
| `examples/person_detection_py/code/packaged_selftest.py`、`examples/person_detection_py/code/test_*.py`、`examples/person_detection_py/code/tools/*.py` | GUI／几何测试、Windows打包与包自检；非本轮板端证据 | 6.5、8.4 |
| `CMakeLists.txt`、`**/CMakeLists.txt`、`cmake/*` | 目标、安装包、版本生成、平台配置与检查入口 | 8.1～8.3、8.8 |
| `modules/*/config/*.yaml`、`modules/person_detection/config/calibration/*`、`examples/person_detection_py/data/*.json` | 业务配置模板和标定格式；现场文件不能以样例替代 | 5.5.2、5.8、6.4 |
| `models/*`、`examples/person_detection_py/*.rknn`、根目录`stub_model_*.rknn` | 4份真实RKNN、ONNX及3份stub占位文件；限位示例旧zch文件已删除，6.6保留历史身份 | 6.6、8.3.1 |
| README／CHANGELOG、`docs/`、Doxyfile、CI、格式配置及Python依赖／启动脚本 | 说明、依赖、文档生成和CI；历史记录按原版本解释 | 6.4～6.5、8.4、8.6 |

以上文件组及下表按固定提交 `6367d2c` 的 `git ls-tree -r --name-only` 重新核对，行数读取该提交的Git对象并包含注释及空行。不计 `build/`、本地 `spec/`、未跟踪交付物和生成版本头；目录树见3.2。

| 项目 | 数量 |
| --- | ---: |
| 跟踪文件 | 137 |
| `.cpp` / `.h` / `.c` / `.py` | 26 / 26 / 3 / 17 |
| Markdown / `.yaml` / `.yml` | 14 / 5 / 1 |
| `src/`＋`include/` 的 C++／头文件 | 8 个，3,005 行 |
| `modules/` 的 C++／头文件 | 15 个，5,400 行 |
| `tests/` 的 C++／头文件 | 6 个，1,345 行 |
| `examples/` 的 C/C++／头／Python | 39 个，11,882 行 |
| 入库模型与桩文件 | 4 个实际 `.rknn`、1 个 `.onnx`，另有根目录3个4字节 `.rknn`占位文件 |

<a id="12-先理解这些术语"></a>
<a id="sub-1-4"></a>

### 1.4 先理解这些术语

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

<a id="13-主控怎样调用它"></a>
<a id="sub-1-5"></a>

### 1.5 主控怎样调用它

一次完整接入按以下顺序进行：

1. **创建检测器**：选择人员、限位或冰雪功能，创建相应Detector对象。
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
| Linux x86_64＋vendored stub | 默认配置可构建 C++ 业务库与测试，不执行模型计算 | 无OpenCV／OpenCV构建、CTest 4/4及5/5已运行 |
| Linux aarch64＋真实 RKNN | 工具链、环境变量与 runtime 选择存在；目标 RK3576/RK3588 | 未交叉编译、未上板 |
| Windows C++ | 有 MSVC UTF-8 配置，仍围绕共享库和 RKNN | 未构建；新增自动导出配置但作用域存在问题，未确认可交付 |
| Python Windows 桌面工具 | Tk/OpenCV 标定、相机、地面测量及 PyInstaller 脚本 | 原提交Linux虚拟显示74项记录；e60d3be复验缺Tk，本轮未重跑、未打Windows包 |
| Python RKNN 探针 | 动态加载 `librknnrt`，直接执行单类 YOLOX | 未运行 NPU／相机 |
| ONNX、QNN、旧 mock | 当前无相应 C++ 产品实现 | 不适用；入库 ONNX 不等于有执行入口 |

顶层core和业务库均显式 `SHARED`，日志固定静态嵌入core，不提供全静态产品。`EVS_ALOG_STATIC` 已删除；旧 `EVS_BACKEND`、`EVS_BUILD_SHARED`、`EVS_BUILD_TOOLS`、`EVS_WITH_GSTREAMER` 等开关也不再控制现行构建。[顶层目标](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:38)、[业务目标](/home/tronlong/lyp/code/edgevision/modules/person_detection/CMakeLists.txt:39)

<a id="sub-2-2"></a>

### 2.2 库与宿主的边界

客户入口仅接受紧凑 RGB24／灰度，不直接采集 `/dev/video*`，不接收相机流地址，也不执行主控报文解析。NV12/BGR、stride、DMA 等只在底层 `Frame/Preprocessor` 中可见，不能原样传给 `ImageData`。宿主需要做格式整备、图像时间戳管理、相机身份关联以及工况与图像的同步。

当前库无独立工作线程、队列、异步回调结果、动态插件管理或网络服务。`height_limit_threading` 中的 threading 指穿绳／穿孔判定，不是多线程执行框架。[客户图像结构](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:48)、[穿孔类型](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.h:12)

<a id="三目录结构总览"></a>
<a id="sec-03"></a>

## 3. 文档与源码目录总览

<a id="sub-3-1"></a>

### 3.1 文档入口与路径约定

本报告面向固定版本的源码理解与接入；源码仓库中的 `docs/person_detection.md`、`docs/height_limit.md`、`docs/winch_snow.md` 是配套说明，接口和分支行为仍以对应公共头及实现为准。资料目录README、AGENTS及旧专题可能停留在旧架构，不作为本提交接口依据。构建与部署见第8章，问题见第11章，按症状定位见第12章。

<a id="sub-3-2"></a>

### 3.2 源码结构与阅读顺序

以下是固定提交 `6367d2c` 的源码导航树，逐项核对路径与CMake职责；按阅读需要选择展开，未展示全部137个跟踪文件。`build/`、本地交付目录及生成版本头不属于这棵跟踪源码树。模型统一以实际存放位置标注，不再把已删除的限位示例模型放在examples下。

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
│   ├── include/alg/alg_common.h    ImageData、WorkingCondition、业务框与模块号
│   ├── person_detection/
│   │   ├── CMakeLists.txt          libperson_detection及生成版本头
│   │   ├── include/alg/person_detection.h
│   │   ├── src/
│   │   │   ├── person_detection.cpp
│   │   │   ├── person_calibration.cpp
│   │   │   └── person_calibration.h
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
│       │   ├── winch_snow.cpp      四API、候选／NMS与连续三帧确认
│       │   ├── snow_measurement.cpp
│       │   └── snow_measurement.h
│       └── config/winch_snow.yaml
├── third_party/
│   ├── alog/                      CMake、include/alg/alog.h、src/alog.cpp
│   │                              PIC静态日志回调，仅内嵌core
│   └── rknn_stub/                 CMake、include/rknn_api.h、stub.c
│                                  主机零分runtime；不运行真实模型
├── tests/
│   ├── CMakeLists.txt
│   ├── test_types.cpp
│   ├── test_height_limit.cpp
│   ├── test_person_detection.cpp
│   ├── test_person_calibration.cpp OpenCV时启用
│   ├── test_winch_snow.cpp         冰雪契约／时序；另编隔离脚本runtime
│   └── test_util.h
├── examples/
│   ├── README.md
│   ├── height_limit/              CMake、README、build.sh、compat/
│   │                              basic／batch／angle／interval／count／still_demo
│   ├── person_detection/          CMake、README、build.sh、compat/
│   │                              near_load／under_load／under_boom_demo
│   ├── winch_snow/
│   │   ├── CMakeLists.txt
│   │   ├── README.md
│   │   ├── build.sh
│   │   ├── basic_demo/
│   │   │   ├── main.cpp           initialize → 多帧detect → release
│   │   │   └── demo_common.h      日志、参数／配置／序列、JSON及绘图
│   │   └── tests/test_demo.py      运行回归与可选构建回归
│   └── person_detection_py/       person_detect.py、person.rknn、person_images/
│                                  code/标定／地面GUI及测试工具、data/标定样例
├── models/
│   ├── README.md
│   ├── limit_switch.rknn
│   ├── person_detection.rknn
│   ├── winch_model.rknn
│   └── yolov5s.onnx
├── stub_model_height_limit.rknn    根目录3个4字节stub占位文件，不是真实模型
├── stub_model_person.rknn
├── stub_model_winch_snow.rknn
├── docs/                          三组业务API说明及groups.dox
└── cmake/                         包导出／打包、版本模板、工具链与平台／警告／格式检查
```


阅读次序建议：先看对应 `modules/*/include/alg/*.h` 与 `alg_common.h`，沿同名 `.cpp` 进入模型调用，再按需要读 `rknn_backend.cpp` 的两条分流。只读 README 容易遗漏 core 内部后处理、客户相机字段和阈值校验的实际差异。

版本头由 `cmake/version.h.in` 生成到构建目录并安装；源码目录不再保存四份版本头。`src/` 下预处理与decoder已拍平，`modules/` 保存三组功能及共享客户结构。

<a id="四核心架构设计"></a>
<a id="sec-04"></a>

## 4. 核心架构设计

<a id="sub-4-1"></a>

### 4.1 整体分层

```mermaid
flowchart TD
    HOST["主控：采集图像、同步工况、执行报警"]
    subgraph BUSINESS["业务共享库：按功能选择"]
        PERSON["person_detection<br/>三个人员Detector、标定、可选合并、区域策略"]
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
    PERSON -. "地面标定必需" .-> CALIB["OpenCV：core、imgproc、calib3d"]
    JSON["各相机／倍率标定JSON"] --> PERSON
    BUSINESS -. "日志" .-> LOG["ALOG → 主控日志回调"]
    CORE -. "日志" .-> LOG
```

图中实线为处理调用，虚线为辅助能力。三个业务库直接导出C++类，没有旧插件注册、自动发现或 `dlopen` 管理器；宿主按[8.8](#sub-8-8)链接所需业务库。ELF依赖与日志内嵌方式见[8.1](#sub-8-1)。

业务对象自行持有backend、预处理器、decoder、配置和跨帧状态。人员三个类共用 `PersonEngine`，但每个实例的模型和计数各自独立；三组业务均持有独立decoder。`shared_ptr<RknnBackend>` 是持有方式，不再对应进程级模型缓存。[人员引擎](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:836)

<a id="sub-4-2"></a>

### 4.2 可替换点与实际耦合

模型路径和输入尺寸可由客户结构设置；core 提供显式格式 API及 `IDetectionDecoder`。但是产品 Detector 的格式选择固定在实现中：三组业务均固定单类YOLOX；人员已不再走通用80类通路。配置中没有 backend、decoder 或 mapper 名称，不能靠 YAML 换成其它解码器。

`create_decoder()` 已是闭集分支，不使用注册表。新增功能可建立新的业务库复用 core；新增模型输出通常要同时检查 SDK 形状、收行逻辑、业务类别数与预处理锚点。[工厂闭集](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:325)

<a id="sub-4-3"></a>

### 4.3 生命周期、所有权与并发

所有客户 Detector 使用 PIMPL、禁用拷贝与移动。成功初始化后再次 `initialize()` 返回 0 并忽略新配置；替换模型须 `release()` 后重新初始化。初始化局部 backend 与回滚对象避免普通失败留下已提交的半成品；成功 warmup 要求实际推理返回成功。

`detect()` 同步执行。RGB 借用原图，灰度在每次调用的局部 vector 中扩展为 RGB；预处理和后处理还会分配局部缓冲，旧版跨帧复用灰度缓冲的描述不再适用。输入有效期覆盖整个调用，结果 vector 由调用者持有。

同一实例的初始化、检测、热更新和释放必须串行。实现没有互斥锁；`loaded_` 的 atomic 只保护一个状态位，不保护 SDK 上下文与容器。不同实例各有上下文，真实 SDK 多上下文并发吞吐与驱动约束仍需板测。[后端并发契约](/home/tronlong/lyp/code/edgevision/include/evs/rknn_backend.h:22)、[客户灰度转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:420)

<a id="sub-4-4"></a>

### 4.4 调用失败时怎样处理

客户 `detect()` 将 `bad_alloc` 转成模块 `MemoryAllocation`，其它 `std::exception` 转成 `PostprocessFailed`；`initialize()` 仅显式捕获 `bad_alloc`。此前fe1c219删除内部reject后，人员／限位仍不保证错误清空；冰雪已在本轮恢复清结果契约。

人员三个Detector在engine成功后才赋新结果，未初始化、推理失败或异常仍可能保留旧目标／报警。限位在初始化及图像入口校验后才重置，前置失败可保留旧结果，后续失败也不统一清窗口。冰雪已修复：外层在内部返回非零及两个标准异常catch中清空结果并清连续计数；错误相机恢复未知、耗时0、比例-1，成功作业跳帧则保留配置相机号。19cfba8探针的冰雪旧结果残留结论仅属历史，不能套用当前版本。所有宿主仍应先判断返回0再消费业务输出。[冰雪错误收束](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:524)

限位安装适配的内部try段先捕获 `std::exception` 并降为Unknown，其中的分配异常不会再到达外层转换；该try段外的转色等异常仍向外传播。构造对象仍可抛分配异常，入口未声明 `noexcept`，宿主日志回调也不应抛异常。`release()` 可重复调用；底层后端的重复load、旧尺寸与耗时残留问题见5.2。

<a id="五核心模块深度解析"></a>
<a id="sec-05"></a>

## 5. 核心模块深度分析

<a id="sub-5-1"></a>

### 5.1 Preprocessor：把原图变成模型输入

公共配置包含输入宽高、目标 RGB/BGR、letterbox 和 `letterbox_top_left`。`configure()` 仅检查输入宽高为正；CPU 输出紧密 uint8 NHWC，字节数为模型宽×高×3，灰边 114，不依赖 OpenCV/RGA。

处理先将原图转紧密三通道缓冲，再做 6 位定点双线性缩放。letterbox 采用最小缩放比，缩放尺寸四舍五入，默认居中；左上锚点将 pad 置 0。三类业务中，人员已改为BGR、左上锚定，限位为RGB、左上锚定，冰雪为RGB、居中；客户入口仍统一是RGB／灰度，人员内部负责转BGR。不能把BGR字节直接当RGB输入，也不能复用同一组pad假设。[缩放与填充](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:177)、[限位锚点](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:562)

`map_target_to_original()` 对中心减 pad、除 scale，并对宽高作相应缩放，最终除以原图尺寸。它不裁框、不检查 scale 是否为零／有限；调用者应保证 map 与实际输入一致，业务再将框转成可用像素坐标。[逆映射](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:298)

**源码及探针确认的预处理问题（NV12数值为e60d3be记录，放大边缘另有本次探针）：**

- NV12 查表把 U、V 的贡献各完整算了一遍，再叠加两表，R 多了 U 项、B 多了 V 项，G 的权重也错误。2×2、所有 Y=100、U=255、V=128 的实际输出为 `(255,0,255)`；OpenCV 4.6 `COLOR_YUV2RGB_NV12` 为 `(98,48,255)`。中性 U/V 不容易暴露问题；RGB/灰度客户入口不经过此转色函数。[建表](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:30)、[叠加](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:83)
- 采样要求第二邻点也落在原图内。1:1输入最后一行／列因邻点越界被填114；放大时左上边缘也可能变灰，宽或高为1可能整图变灰。本轮64×32→640×640定向探针首像素为114，而内部样本颜色正确；左上锚定不等于与OpenCV边缘逐像素一致。这是源码边界行为，不能把相同尺寸理解为字节恒等变换。[邻点判断](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:206)
- 底层 `run()` 未充分校验 stride、NV12 奇数尺寸、枚举或缓冲长度。`Frame` 无长度字段，宿主须保证真实布局；客户 `ImageData` 自有更严格的尺寸／通道检查，但仍无法验证指针后可读字节数。[输入检查](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:143)

<a id="sub-5-2"></a>

### 5.2 RknnBackend：加载模型并执行推理

`load()` 读取整个非空模型文件后调用 `rknn_init`，查询输入 0 和输出信息。输入要求 4 维、batch=1、NHWC/NCHW；I/O 数量只要求至少一个输入，没有严格拒绝多输入模型，后续只设置输入 0。专用验证才要求三通道与单输出。[模型加载](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:157)

| 环节 | 实际行为 |
| --- | --- |
| 空模型路径 | `InvalidParameter (0x1001)` |
| 文件不可读／空文件 | `StorageRead (0x6001)`，不是统一 `ModelLoadFailed` |
| `rknn_init`／I/O 查询失败 | `ModelLoadFailed (0x2002)` |
| 输入形状／专用输出不符 | `ModelInvalidFormat (0x2003)` |
| 输入为空／短于模型元素数 | `NullPointer`／`InvalidImageSize` |
| SDK 设置输入、运行、取输出失败 | `InferFailed (0x3001)` |

`init_timeout_s` 仍被忽略；客户头现明确“初始化超时控制预留，当前实现未启用”，没有实际deadline。`EVS_NPU_CORE_MASK` 可设置核亲和，但返回值未处理；这不是自动负载均衡或重试机制。

FLOAT32 输入将 uint8 乘 `EVS_RKNN_INPUT_SCALE`（默认 1.0）转为 float；其它输入统一按 UINT8 提交给 SDK，`pass_through=0`，由 runtime 处理转换。输出 `want_float=1`，量化反量化由 SDK 完成；当前代码没有显式审核输出类型／zero-point／scale，因此不能宣称做过完整量化契约校验。[输入设置](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:378)

输入实现只拒绝 `input.size()<need`，允许额外尾字节；UINT8 提交整个向量长度，FLOAT32 只转换前 need 个字节。通用 `infer()` 将 `ri.fmt` 设为模型格式，却未把公开约定的 NHWC 数据重排；NCHW模型在直接调用通用infer时存在被错误解释的风险。专用 `inferDetectionRows()` 固定提交NHWC，当前三组业务均走该专用通路，避免这一处标记冲突。[布局分支](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:371)

成功取得 SDK 输出后，`OutputGuard` 保证异常／失败也归还输出，公开 vector 保存解码后数据。`last_run_us` 从 `rknn_run` 前计到取输出、查询和解码结束，**不是纯 NPU run 时间**，也不包含业务外部的预处理／HSV／穿孔。失败可能保留旧耗时。[计时与归还](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:406)

直接使用底层 API 时还须注意：`load()` 没有先释放既有上下文；重复 load 可能覆盖旧 ctx。`release()` 销毁 ctx 并清模型，但没有清输入宽高和耗时，`input_shape()` 只看旧宽度，释放后仍可能返回旧尺寸；业务封装通过销毁整个 backend 规避部分残留。[释放／形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:501)

<a id="sub-5-3"></a>

### 5.3 模型输出怎样变成检测框

后端仍提供两种解析方式，但当前三个业务Detector均已选择严格的单类YOLOX通路。底层保留的通用兼容接口需要单独区分。

| 使用者 | 调用 | 模型输出的处理方式 |
| --- | --- | --- |
| 人员、限位、冰雪 | `inferDetectionRows(...,"yolox",1,...)`＋独立YoloXDecoder | 严格检查单输出／单类YOLOX张量，收成每行5个float的归一化框与分数 |
| 直接使用底层RknnBackend的调用方 | `infer()` | 保留通用检测头兼容与84列输出；当前业务Detector不经过此接口 |

人员初始化创建decoder，预热及逐帧检测均改用Rows。warmup=false时模型格式验证仍可能延后到首帧；warmup=true的Rows错误统一映为ModelLoadFailed。仅initialize成功不能代替实际推理验证。[人员初始化](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:916)、[实际推理](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1050)

<a id="sub-5-3-1"></a>

#### 5.3.1 三组业务使用的单输出解析

这是当前人员、限位和冰雪共用的通路。它先验证实际输入尺寸、三通道、一个输出、类别数 1～4096，再按固定格式收行。头注释称“不含 80 类”，实现并未排除 80；模型能力应按代码条件判断。[验证入口](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:291)

| 格式 | 原始矩阵形状 | 解析结果／限制 |
| --- | --- | --- |
| `flat6` | `[R,6]` 或 `[1,R,6]` | `[class,conf,cx,cy,w,h]`；类别整数且合法、分数0～1、全部有限 |
| `yolov8` | `[R,4+C]`／`[1,R,4+C]`，也支持通道前置转置 | 像素中心与宽高除输入尺寸，概率要求0～1 |
| `yolox` | `[R,5+C]` 或 `[1,R,5+C]` | 输入边长可被32整除，R精确匹配stride8/16/32网格总数 |

R 范围 1～100000，元素数与矩阵严格相符。YOLOX 采用 `(raw+grid)*stride` 与 `exp(raw)*stride`，分数为 objectness×class，假设概率已 sigmoid；该通路不读取 `EVS_YOLOX_SIGMOID`。零分仍保留合法几何；零分且几何无法表达时保留空行，正分几何异常则整帧失败。[形状](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:39)、[数值解析](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:107)

此通路不做 NMS、Top-K 或业务阈值过滤，不接受任意 YOLOX 网格、v8 split 多输出或 v11 多头。三个业务Detector均不会自动获得通用helper的所有输出头兼容能力；人员自己的分数下限和NMS在业务层执行。

<a id="sub-5-3-2"></a>

#### 5.3.2 底层保留的通用兼容解析

底层 `infer()` 交给 `yolo::decode_heads()` 尝试识别 YOLOv11 DFL 分离头、YOLOv8 split/fused、YOLOX packed／多尺度、YOLOv5 三锚头。人员已退出这条通路；这里仍统一输出每行84个float：`cx,cy,w,h,s0...s79`，只有胜出类别得分非零。[分派](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:999)

融合v8会尝试通道主序和锚主序，按通道内的概率命中选分数通道，保留解出框更多的布局；它不是仅按维度读取固定的前4列。负分值经sigmoid，>1不作概率；多块融合输出循环解码会覆盖前块候选，最终只保留最后一块匹配张量的结果。[融合v8实现](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:729)

内部包含固定候选阈值 0.05、NMS 前 Top3000、通常 IoU0.45／YOLOX0.5 等处理；很多几何依赖 640 输入常量。v8 部分布局可识别较少类数并扩成84列，但这不是客户人员接口对任意模型／尺寸的承诺。**这些阈值／Top3000／NMS属于底层通用接口，不再决定当前人员影子列表；人员的0.05下限和业务NMS见5.5.1。**[常量与NMS](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:36)

未知头可能没有任何分支匹配，`decode_heads()` 仍输出空行，`infer()` 返回 0；直接使用该通用接口时，成功空结果无法区分“无目标”与“模型没解开”；不能再据此描述当前人员Detector。开启 `EVS_RKNN_DEBUG` 时直接读前六个 float，未检查输出是否足够短，异常输出存在额外调试越界风险。[通用返回](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:473)

| 环境变量 | 实际作用与时机 |
| --- | --- |
| `EVS_RKNN_HEAD_MODE`／`EVS_YOLO_HEAD_MODE` | load时前者优先，默认3(Auto)；0原始logits、1目标／类别已激活、2完整Detect已融合 |
| `EVS_YOLO11_SIGMOID` | 通用v11默认已激活；值为1时再做sigmoid，首次调用静态缓存 |
| `EVS_YOLOX_SIGMOID` | 通用YOLOX在Auto时读取；Raw强制激活，ClsAct／AllAct不再激活 |
| `EVS_RKNN_DEBUG`／`EVS_YOLO_DUMP` | 环境中存在即输出张量／候选诊断，不按字符串0自动关闭 |

v5在Auto模式还会读取并缓存 `EVS_YOLO_HEAD_MODE`，不能仅由load时的头模式值推断最终激活方式。这些通用兼容选项不能改变专用Rows通路要求概率在0～1的校验。环境变量是进程级设置，部分首次读取后缓存，不是客户Detector的逐帧热更新配置。[头模式读取](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:222)、[v11激活](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:372)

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

`NearLoadDetector` 接收臂头、左长焦、右长焦3路；`UnderLoadDetector` 也接收这3个图像参数，但臂头仅供载荷面积预留入口，不进入人员推理。`UnderBoomDetector` 接收左右2路。空data人员推理路跳过，全部人员推理路为空报错（UnderLoad即左右长焦均空，臂头非空也不能代替）；任一实际执行路非法或推理失败，整次返回错误且可能保留旧公开结果。各路串行使用同一后端，固定单类YOLOX；按模型实际输入尺寸执行Rows解析，再由YoloXDecoder取类0。[执行入口](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:971)

客户图像仍为紧凑RGB24／灰度；内部目标格式改成BGR，letterbox贴左上、其余填114。单类模型、颜色和锚点与Python方向对齐，但CPU定点插值、边缘和后处理顺序仍不相同，不能据此认定真实输出已经一致。[预处理配置](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:923)

| 分流步骤 | 当前行为 |
| --- | --- |
| 固定影子下限 | objectness×class分数≥0.05才进入all_persons；恰好0.05保留，零分／更低分丢弃 |
| 逐路业务NMS | 原模型坐标、映回原图前，按置信度降序贪心保留；IoU>cfg.nms_threshold则抑制，不跨相机NMS |
| shadow_input | NMS后的候选映回原图并转像素框；不再按业务confidence筛选、不做地面映射，距离／角度保持-1 |
| display_objects | 在同一批NMS后候选上再检查业务confidence，然后定位及可选跨路地面点合并 |

因此影子不是全候选，且会随nms_threshold变化；confidence即使降到0.05以下，也不能恢复先前被固定下限或NMS剔除的框。NMS阈值在使用处钳到[0,1]，NaN及负值按0，但updateConfig仍直接接受并保存非法值。IoU未做最终限幅，本机相同0.2宽高框曾算出1.000000238，阈值1时也可能抑制同框。此实现没有旧通用helper的Top3000，候选多时最坏平方比较，未测真实模型开销。[NMS实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:85)、[列表分流](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1061)

`result_code`只表示展示列表非空，耗时为各路backend计时之和整除1000；新业务NMS不在这个耗时字段内。video_channel非空需有3／2项，按角色映射到展示／影子平行数组；只校验长度，未校验数值范围或重复。未配置时来源数组为空，标量camera_channel仍为0xFFFFFFFF。

detect_period_ms默认0，每次推理；大于0时按非空路时间戳的低32位最大值节流。虽然公开timestamp_ms已变int64_t，内部仍显式截成uint32_t，不能等同于取完整64位最大值。未到周期成功返回空结果，不推进／清零连续计数；周期检查早于逐路尺寸校验。[节流](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:996)

<a id="sub-5-5-2"></a>

#### 5.5.2 标定、倍率与任务坐标

`CalibrationConfig` 保存左右长焦JSON路径，以及near-load使用的 `boom_zoom_calibrations[{zoom_ratio,path}]`。适用路径全空则关闭定位；左右路径必须成对，臂头可独立配置。文件在initialize时加载，更换标定须释放重建；其它两种任务不使用臂头列表。[加载与倍率选择](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:528)

| 环节 | 当前实现与接入要求 |
| --- | --- |
| JSON格式 | `kind=four_point_ground`、format_version按整数解释为1、正整数image_size、各4个有限且不退化的image_points/world_points_m；世界坐标已是米，另乘可选正值world_scale |
| 内参与镜像 | 可选opencv_pinhole的K与畸变；有camera块就去畸变并由对应点重算单应，无camera则直接单应。输入点按image_horizontal_flip（优先）或camera.input_horizontal_flip镜像；标定点方向必须匹配 |
| 图像尺寸 | 宽高比相对误差≤1%时缩放到标定尺寸；比例不符、地平线／背面投影或非有限结果返回未知位置。四点区域外仍允许外推，没有公开外推标记 |
| 臂头倍率 | 用WorkingCondition.zoom_ratio选择最近标定倍率；未知／非正／非有限时臂头定位无效。倍率排序后等距取较小项，不插值，超范围仍取最近项；代码未强制1～30范围 |
| 取点 | 臂头取输出像素框中心，左右长焦取框底边中点；左上越界框转换缺陷也会影响定位取点，见9.2 |
| 参考点 | 标定须统一到车体坐标（大臂根部地面投影为原点、+X向大臂前方、+Y向左）：near-load／under-load减去吊钩假设位置(hoist_radius,0)，under-boom以原点为参考；角度为顺时针atan2(-dy,dx)，归一化到0～360° |

C++使用四点单应和可选去畸变，没有运行Python的IPPE姿态或compare模式，也不读取JSON保存的旧H作为最终矩阵。`focal_length`、新增 `steel_rope_height` 当前均不参与计算。局部定位误差按8像素乘局部米／像素估算，仅供跨路合并使用。[映射实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:387)、[参考点变换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:519)

<a id="sub-5-5-3"></a>

#### 5.5.3 区域告警与现存边界

| 模块 | 区域及触发 | 无效工况 |
| --- | --- | --- |
| 0x0004 | 吊钩参考10m圆，作业中连续3次实际检测区内有人 | 策略写有区内立即报警，但参考点转换先把位置置未知，因此当前仍无法走到该分支 |
| 0x0005 | actual_lifting有限且≥1吨才启用吊钩参考区域；面积算法占位仍返回2m，作业中连续3次区内有人才报警 | 仅记录；吊重不足或非有限时区域关闭，仍返回人员结果 |
| 0x0006 | 原点参考、半径max(50,hoist_radius)、轴0°±40°扇区，连续3次 | 仅记录 |

工况检查臂长／幅度0～200、臂角0～90、is_working为0或1且浮点有限；作业条件为context_valid且任一作业／起升／伸缩标志为真。静止清计数，只有未知距离时保持计数，明确无区内且无未知目标才清零；计数属于一次多路调用，不属于单人或单相机。b88b8bd内部策略探针得到LogOnly、LogOnly、Alarm，证明该提交正例策略可达，未替代真实模型与标定的端到端验收。[策略实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:229)

<a id="sub-5-5-4"></a>

#### 5.5.4 可选多相机合并

`EVS_PERSON_MERGE_MULTI_CAMERA=OFF` 默认逐路输出，同一人可有多个展示框。开启后仅对地面定位有效、角色不同的候选匹配：距离门限为clamp(2×hypot(两点sigma),0.3m,2m)，按距离／门限贪心分组；位置按confidence／sigma²加权，像素框及相机号取最高检测分代表，影子列表不合并。无跨帧跟踪或身份ID。[分组实现](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:564)

**已复现的可选分组缺陷**：组间合并只查本次配对端点的角色，未检查两组完整角色集合。Boom、Left、Left、Right四个相近候选可合为同一组，违背“同组同角色最多一个”的注释，可能少报人数并偏移融合位置。默认关闭时不经过此路径；开启前需修复并验证拥挤场景。

<a id="sub-5-6"></a>

### 5.6 高度限位库

**作用**：先找限位开关重锤，再看钢丝绳是否穿过中心孔；在一轮检测结束时返回安装状态。理解本功能要分清“这一帧看到了什么”和“这一轮最终决定了什么”。

<a id="sub-5-6-1"></a>

#### 5.6.1 模型、观察结果与状态枚举

固定单类YOLOX＋RGB左上letterbox；按配置confidence解码，最高分框送安装判定。公开detections已经过阈值，与“未过滤影子输入”的头注释不符；nms_threshold仍未参与业务NMS。

`LimitSwitchState` 已改为 **Unknown=0、NotInstalled=1、Wrong=2、Correct=3**，`kMissing` 已删除，库升为2.0.0.0／SONAME2。旧枚举数值和旧二进制不能直接复用。窗口结束无框返回MATCH＋decided＋NotInstalled＋WARN；Unknown仍不报警。`inferred` 表示本次是否推理，`decided` 表示是否结束一轮，两者独立。[公共定义](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:44)

**零阈值边界仍在**：decoder保留“分数≥阈值”的框，限位未额外丢弃零分。confidence=0时stub的8400个零分框成为检出，无OpenCV最终可由默认阈值下的NotInstalled/WARN变成Unknown/NONE。该现象原版已测，当前相关筛选逻辑未修复，不能用零阈值仅观察低分而忽略业务影响。

<a id="sub-5-6-2"></a>

#### 5.6.2 检测窗口

`AlgorithmConfig` 默认起止5°／75°、静止角差阈值0.05°、min_frames=10、still_timeout_ms=15000；DetectConfig新增detect_period_ms，结构默认0，YAML样例为500ms。初始化校验角度有限且0≤start<finish≤90、stall≥0、帧数≥1、超时>0及周期有限非负；更新DetectConfig仍直接赋值。

| 输入条件 | 是否推理／窗口行为 |
| --- | --- |
| 工况无效或角度<start | 不推理，清窗口，返回Unknown、NO_RESULT、无告警 |
| 角度在[start,finish]但未到周期 | 不推理，返回空结果、Unknown、inferred=false；不计帧、不检查静止超时，保留窗口 |
| 在窗且到周期 | 先检查角差／时间，再推理、观察、计帧；达到min_frames或静止超时结束一轮 |
| 角度>finish | 不推理，直接用已有窗口证据结窗；没有任何观察时为MATCH＋decided＋Unknown、无告警 |

`EVS_HEIGHT_LIMIT_RESULT_BUFFER=ON` 默认优先缓存窗口内**检测置信度最高的明确Wrong/Correct观察**；相同分数保留先出现者，不按穿孔评分、投票或多数帧裁决。没有明确观察时回退最后一次有效观察，包括未检出；关闭缓存则始终用末次观察。故“最后一帧漏检必覆盖此前正确判定”已不适用于默认配置。[缓存与结窗](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:250)

公开detections、耗时、inferred描述本次调用，最终状态可以来自历史帧；角度超过finish时也可能以空框、inferred=false结束并给出历史判定。结窗立即复位，下一在窗帧可重开；仍没有基本臂长基准、结果锁存或必须离窗再重开的门控。

静止按相邻实际推理帧角差≤stall计时，使用图像timestamp_ms；超时那一帧仍先完成推理再裁决。不是墙钟deadline，跳过帧不触发静止检查；公开时间戳已64位，但内部now／last_infer_ms／still_start_ms仍为uint32_t。高位被丢弃，倒退仍按32位回绕处理，公式少计1ms；跨越完整2^32毫秒会丢失持续时间。拒帧／推理错误不保证清输出，也不统一清除轮次，失败前更新的角度计时可能保留。[门控与观察](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:341)

<a id="sub-5-6-3"></a>

#### 5.6.3 OpenCV 穿孔启发式

`judge_switch_mount()` 从原图转 BGR，四舍五入并裁取重锤 ROI，调用 `ThreadingDetector`。Threaded→内部3、NotThreaded→2、Uncertain或内部try捕获的异常→0，再映射到客户枚举；不能直接把内部整数当公开枚举。[安装适配](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_mount.cpp:28)

启发式采用固定中心孔先验 `Rect(0.37,0.45,0.34,0.40)`，输入短边至少48、最大边归一化256。通过5%～95%灰度分位对比度≥20、Laplacian方差≥12的质量门后，执行灰度拉伸、去噪、LSD线段检测，在方向和宽长比限制下扫描穿过孔区的带状结构。最多80条候选，方向与水平夹角限制60°。[参数](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.h:28)

分数由双侧边缘、成对支持与带内均匀度加权，主要权重0.35／0.25／0.40；≥0.65判穿过、≤0.60判未穿、中间不确定。质量门通过却找不到候选时可能以0分判未穿。这是依赖 ROI、方向与纹理的图像启发式，分数不是经标定的概率，未做现场精度评测。[扫描及分类](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.cpp:328)

未启用 OpenCV 时库仍可初始化，安装入口恒返回未知；有框无法确认正确／错误安装，无框结束仍可 NotInstalled+WARN。源码要求 OpenCV≥4.5.4，配置回退找到更老版本并不保证编译成功。

<a id="sub-5-7"></a>

### 5.7 卷扬冰雪库

**作用**：先找卷扬，再估计卷扬框内疑似冰雪的面积。这里的面积来自颜色规则，实际还会计入框内背景。**当前状态**：常量命名空间修复后，OpenCV业务库已编译通过；像素规则来自源码核查，未验收真实模型或现场精度。

<a id="sub-5-7-1"></a>

#### 5.7.1 新接口与编译状态

新入口为 `evs::winch_snow::Detector`，未知比例常量为 `kSnowRatioUnknown=-1`。公开 `WinchSnowResult` 只有 `snow_detections`、单个 `snow_ratio`、结果与告警、耗时及相机号，没有旧 `objects[]/valid/ratio` 或掩码。[客户结果](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:66)

初始化校验相机0～254、非空路径、尺寸0～8192、三个阈值有限且0～1；任一维0则两维取模型自报值。合法配置在无 OpenCV 时返回 `0x00081009`，没有公开可用的纯框降级模式。热更新整组校验，非法返回 OutOfRange 并保留原配置。[初始化的能力检查](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:372)

当前入口为 `detect(image, working_cond, result)`，旧两参重载已删除。先检查初始化和图像参数，仅 `is_working == 1` 时跳过转换、预处理和推理；成功清空候选、报警、比例和耗时，保留配置相机号。工况不锁存，恢复0可再次推理；context_valid及其它运动字段不参与判断，非0/1也未校验，值2仍检测。无OpenCV仍不能正常初始化，不能靠作业跳帧绕过能力检查。[新增签名](/home/tronlong/lyp/code/edgevision/modules/winch_snow/include/alg/winch_snow.h:118)、[门控顺序](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:215)

本轮增加错误清结果、连续三帧、阈值变化重置及模型静态契约测试。OpenCV＋全部示例CTest 6/6。初始化在取得尺寸后无条件调用validateDetectionModel，要求输入宽高匹配、3通道、单输出及单类YOLOX形状；warmup=false也拒绝不匹配模型。预热保留具体错误类别，推理失败返回0x00083001，不再统一变成ModelLoadFailed；加载、尺寸、契约、解码器及预热失败均输出阶段与完整码。详见8.3与9.6。

<a id="sub-5-7-2"></a>

#### 5.7.2 候选、业务对象与像素裁剪

固定单类 YOLOX、RGB 居中 letterbox，后端保留候选后，core内decoder用零阈值解码。映回原图后检查几何／分数有限性，裁四边至[0,1]并四舍五入像素端点；零面积或零像素框先被剔除。[候选分流](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:152)

| 集合 | 筛选与含义 |
| --- | --- |
| `snow_detections` | 保留合法非零像素框的模型顺序、零／低分、重复；成功帧内不受三个业务阈值筛减 |
| 内部 selected | 类0、正分、达到 confidence，再按 IoU>nms_threshold 做 NMS |
| 内部计量对象 | NMS后不限制2个，不再按x/y重排；过小或交叠可无效 |

候选实为**卷扬定位框**，不是独立检测出的冰雪附着物。NMS返回void，取消超过两个对象的OutOfRange错误，保留置信度降序（同分顺序不保证）。业务集合为空时保留影子候选，清连续计数并提前成功返回，跳过整帧像素准备。仍先剔除零像素框再选业务对象。[业务筛选与NMS](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:155)

<a id="sub-5-7-3"></a>

#### 5.7.3 HSV 面积与有效性

整帧准备 BGR、gray、HSV候选；H不受限、S≤80、V≥180。每框至少3×3，保留框任意像素交叠则不计量；灰度均值<12，或均值≥250且标准差<3，视为不可观测。候选在框内做3×3开、闭运算，重裁回框，比例分母是整个矩形框面积，包含背景。[HSV与质量门](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:110)、[逐框计量](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:172)

这仍是面积粗估，没有语义分割或独立冰雪分类，不能从代码推出已可靠区分白漆、反光、原始纹理和真实冰雪。暗雪漏计、亮背景误计、定位框背景占比均需现场数据验证。

任一内部有效对象比例≥面积阈值算本帧超标；连续计数饱和到3，只有最近连续3个推理帧均超标才WARN，随后继续逐帧检测、不锁存。没有跟踪同一个对象，没有时间间隔上限；即使不同对象轮流超标也可累计。作业跳过、无对象、全部无效／未达阈值、检测失败和捕获标准异常均清零。成功初始化、release及任一阈值实际变化也清零；相同配置或非法更新保持计数。

`result_code=MATCH`仍仅表示业务对象存在；`snow_ratio`只有业务对象总数恰为1且它有效才给数值。多个对象即使已确认报警仍为-1；一个有效一个无效也为-1。框、比例及耗时来自当前帧，不跨帧平均。公开结果不含逐对象有效性，宿主无法定位哪个对象触发报警。[汇总](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:341)

<a id="sub-5-8"></a>

### 5.8 哪些配置可以动态修改

三组初始化只接受C++ Config，不解析YAML；五份业务模板由宿主或C++示例转换成结构。人员camera.video_channel已有对应结构，image_width/image_height及canary仍由宿主负责；限位示例只读取三个角度参数，不读取min_frames／still_timeout_ms。模型和标定相对路径按进程工作目录解释，不自动相对YAML目录。

| 更新项 | 人员 | 高度限位 | 冰雪 |
| --- | --- | --- | --- |
| confidence | 赋值使用，但不校验 | 赋值使用，但不校验 | 有限／0～1校验后使用 |
| nms | 已参与逐路业务NMS，影响影子与展示；使用处钳值 | 仅保存，未接业务NMS | 参与业务NMS |
| detect_period_ms | 更新后用于抽帧，不校验 | 更新后用于抽帧，不校验 | 无 |
| snow_ratio_threshold | 无 | 无 | 校验后用于报警 |
| 标定文件／倍率表／通道列表 | 需释放重建 | 无 | 相机号需释放重建 |
| 角度窗口／帧数／静止超时 | 无 | AlgorithmConfig仅初始化设置 | 无 |
| 模型／输入尺寸 | 需释放重建 | 需释放重建 | 需释放重建 |
| 跨帧状态 | 更新不清连续计数 | 更新不清窗口 | 阈值实际变化清三帧确认计数；相同／非法配置不清 |

人员新增NMS使用处钳值不等于拒绝非法更新。客户头写有“自动校验、非法不更新”，但人员／限位 `updateConfig()` 只有直接赋值，NaN、负值、>1可返回成功，不能将头注释当成已经落实的契约。[人员更新](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1225)、[限位更新](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:635)

<a id="六工具与辅助能力详解"></a>
<a id="sec-06"></a>

## 6. 基础工具与资源管理

<a id="sub-6-1"></a>

### 6.1 ALOG：只有宿主回调，没有旧 Logger 桥

宿主使用客户集成套件的 `alg/alog.h`（本仓不再安装该头），在工作线程启动前调用 `alg_log_set_cb()`。级别为 Debug=0、Info=1、Notice=2、Warn=3、Error=4、Fatal=5。没有库内阈值、文件／ring／sink、默认 stderr 桥、TaskDebug 或取证策略；未注册时立即返回，过滤与持久化由宿主承担。Fatal 本身不会终止进程。[日志实现](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:38)

消息在栈上以1024字节 `vsnprintf` 格式化，过长截断。tag/file/msg 只在回调期间有效，异步写日志必须复制。回调为同步执行，会加入调用延迟；未注册只是不格式化／不回调，宏实参仍会求值，不能理解成绝对零开销。

`g_cb` 是无锁非 atomic 全局函数指针。并发注册／注销与 emit 有数据竞争，且检查与调用之间再次读取它。建议在启动阶段注册，工作线程全部停止后再注销；不要在回调里递归发相同日志，也不要抛异常。[回调状态](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:14)

日志固定为PIC静态归档，仅嵌入 `libevs_core.so`，业务库及独立构建fallback均从core解析日志符号。`EVS_ALOG_STATIC` 开关、`edgevision::alog` 导出目标和alog安装规则已删除；全量SDK与模块包均不含libalog或alog.h。宿主含自己的配套客户头并链接core，避免再嵌入第二份日志归档形成不同回调状态。19cfba8的nm及日志探针确认core导出alg_log_set_cb／alg_log_emit，注册后能收到业务日志；本轮实现未改。[固定静态归档](/home/tronlong/lyp/code/edgevision/third_party/alog/CMakeLists.txt:25)、[core链接](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:56)

<a id="sub-6-2"></a>

### 6.2 C++场景示例

| 目录 | 可执行程序 | 用途与范围 |
| --- | --- | --- |
| examples/height_limit | height_limit_basic、height_limit_batch | 单图重复调用；目录／单图批量标注，batch按每图指定次数结窗，覆盖周期与窗口计数参数 |
| 同上 | height_limit_angle、height_limit_interval、height_limit_count、height_limit_still | 用同一图片和模拟工况／时间戳检查角度门控、抽帧、累计推理次数及静止超时；不验证穿孔精度 |
| examples/person_detection | person_near_load、person_under_load、person_under_boom | 各路图、YAML、重复帧、工况、标注与JSON；under-load新增--boom-image、--actual-lifting，后者默认0吨不启用区域报警 |
| examples/winch_snow | winch_snow_basic | 单图重复／JSON序列回放；只读image、is_working、可选timestamp_ms；严格拒绝额外字段，逐帧JSON、原图和标注输出 |

冰雪示例的六个文件及完整宿主调用链见[四API报告新增第11章](卷扬冰雪四个对外API调用链分析_0836b37.md#section-11)。main实际只调用initialize、detect、release，没有调用updateConfig；三帧确认完全在库内完成。标注图只按类别／置信度筛候选，不做NMS，不能把绘图框等同于有效计量对象；YAML未知键会忽略，不能将其称为严格配置解析器。

根 `EVS_BUILD_EXAMPLES=ON` 同时构建6个限位、3个人员及1个冰雪示例，三类目录可独立find_package构建。示例链接业务target＋core，将图片转成紧凑RGB；--image可把同一图片送到多个角色，仅用于接入检查。自带简易YAML解析器支持所用键值／行内列表；模型及标定转绝对路径时以进程工作目录为基准。[根示例入口](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:156)

上一轮b88b8bd的显示改动保留在宿主示例：限位angle／count／interval／still打印每次infer_ms，batch累计本图耗时并除以指定调用次数。该数值来自已整数毫秒化的backend计时，不是全链路延迟或FPS。限位batch及人员标注改为白底黑边黑字，尽量把文字移入图内；极小图或长文本仍可能裁切。

OpenCV优先显式指定含OpenCVConfig.cmake的 `OpenCV_DIR`；原两份build.sh依次使用环境OpenCV_DIR、EVS_OPENCV_DIR、EVS_OPENCV454_DIR安装前缀及sysroot，并将选定目录传给库与示例。独立构建已正确设置$ORIGIN；aarch64／arm64且OpenCV≥4.8时，共用一个compat目标并真正链接，fmod也加入GLIBC_2.38版本节点。示例和OpenCV测试增加--allow-shlib-undefined，把共享库传递依赖的解析延后至设备加载器；链接成功不证明板端依赖完整。

仍须区分以下部署事实：

| 项目 | 当前情况 |
| --- | --- |
| 限位／人员compat产物 | 这两份build.sh在构建后删除示例目录的libglibc238_compat.so，后续未恢复；启用该兼容分支时会缺少已链接的运行库。未执行板端脚本，此项为源码确认 |
| 默认模型 | 限位与人员示例已统一从根models/复制limit_switch.rknn、person_detection.rknn；旧zch副本已删除，冰雪使用winch_model.rknn，见6.6 |
| 运行库复制 | 当前无需单独复制alog，脚本残留libalog匹配不再影响新产物；RKNN runtime由目标板提供或另行交付，OpenCV传递依赖仍需配套 |
| 限位／人员构建目录／SDK | 默认已统一build，自定义BUILD_DIR未向示例传edgevision_DIR；默认交叉SDK／环境脚本路径仍属于原开发机 |
| 人员演示文件 | 同一个单类模型复制为3个名字，现C++已使用单类YOLOX；模型与现场匹配仍未验收，同一局部JSON复制多路及倍率也不能代表真实车体标定 |
| compat函数 | 负数fmod语义仍与标准不同；主机无优化独立链接还暴露缺libm的trunc引用，Release优化探针可通过，详见8.3.6 |

冰雪build.sh不能套用上述两项脚本缺陷：它显式传入BUILD_DIR/cmake，先清理旧compat再构建以恢复当前目标，且支持WINCH_SNOW_MODEL替换。补跑test_demo.py的2项BuildTests已在主机工具链／stub环境验证自定义构建目录和资源更新；真实aarch64＋OpenCV≥4.8运行依赖仍未验收。

两份部署脚本仅做语法和源码核查；本轮未执行真实交叉编译、脚本整包部署或上板运行。[限位部署脚本](/home/tronlong/lyp/code/edgevision/examples/height_limit/build.sh:74)、[人员部署脚本](/home/tronlong/lyp/code/edgevision/examples/person_detection/build.sh:75)

<a id="sub-6-3"></a>

### 6.3 Python 人员 RKNN 探针

`examples/person_detection_py/person_detect.py` 通过脚本自己的 RKNNLite 封装直接调用 runtime，不调用 C++ `person_detection`。固定640、BGR、左上letterbox、填114；单类YOLOX按8400网格解码，objectness×class，默认类0，也可all-classes。先逆映射、裁剪到原图并去除退化框，再按类NMS，最后取整输出像素框；脚点取底边中心。[预处理](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:56)、[解码](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:682)

当前C++人员已改为单类YOLOX、内部BGR和左上letterbox，与该脚本在模型类别／颜色方向／锚点上对齐；但定点插值、边缘处理、exp数值限制以及裁框和NMS顺序仍不同。Python先按配置confidence筛分、exp前裁到[-20,20]、逆映射裁剪并去退化后再NMS；C++使用固定0.05下限、不裁exp输入，先在模型坐标做NMS再映回及像素转换。默认confidence也分别为0.45和0.5，不能把脚本跑通等同于C++已验收。入库模型已由 `person_v3.rknn` 原样改名为默认的 `person.rknn`，默认缺文件问题已修复。README的80类 `[1,8400,85]` 描述与已记录的单类模型元数据 `[1,8400,6]` 不符。[默认模型名](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/person_detect.py:749)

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

<a id="sub-6-5"></a>

### 6.5 Windows 包装与文档生成

打包脚本限定 Windows x64，PyInstaller onedir/windowed，排除camera入口、测试及不相关大依赖；冻结后数据优先EXE旁data，不可写回退LOCALAPPDATA。验证脚本解压到新中文目录，清理Python／Conda环境，运行EXE `--self-test`，覆盖合成棋盘／投影、文件读写及Tk窗口，不开相机。[构建脚本](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/build_windows.py:67)、[包装验证](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/tools/verify_windows_package.py:15)

本次没有生成或执行 Windows EXE/ZIP，74项Linux测试不能替代Windows移机验证。Doxyfile已改为当前alog和modules目录，并新增 `docs/groups.dox`；仍遗漏共享客户头所在的 `modules/include`，生成版本头也不在源码扫描目录。[Doxyfile](/home/tronlong/lyp/code/edgevision/Doxyfile:10)

<a id="sub-6-6"></a>

### 6.6 模型资产与元数据

模型身份按本轮文件重新核对（未执行真实模型推理）；旧zch文件已删除，表中仅作历史记录。新增models/person_detection.rknn与Python目录的person.rknn内容相同：

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `models/limit_switch.rknn` | 10,665,756 | `00f6fee42c5be756748ea9e87cd446e14ed66c851c696cdc5a8d04a0e77470bc` |
| `models/winch_model.rknn` | 10,665,756 | `aa328d06f185bdf126a10b0357a28caa1249246e89e14474eb7669b9237550b7` |
| `examples/person_detection_py/person.rknn` | 10,665,756 | `1276daa08004ff2d37ec84ffdb83a968647038bcdac14e2e86f109e91aa7ced5` |
| `models/person_detection.rknn` | 10,665,756 | `1276daa08004ff2d37ec84ffdb83a968647038bcdac14e2e86f109e91aa7ced5` |
| 已删除：`examples/height_limit/zch_generalize_int8.rknn`（历史） | 6,747,548 | `9ef3d7cdcb3f31fefe9f5f7bd86efc29e6e1ab7b8783f9050848f1f5d1c3e8bf` |
| `models/yolov5s.onnx` | 28,932,988 | `1adc5b06dfe402427af2657ce5cdd9098ef3c5b1e718c9ad1362247f6eb0102e` |

前轮检查的四份 RKNN（含已删除旧zch）可打印元数据均声明 RK3588、compiler2.1.0、原始输入 `[1,3,640,640]`、输出 `[1,8400,6]`，并有 `rgb2bgr=true`；量化布局声明为 int8 输入／输出。它们大小相同或形状相同不代表权重相同。新增限位模型与旧zch文件的大小和SHA均不同；本轮示例与部署脚本已统一使用根models/limit_switch.rknn，不再从旧zch文件复制。旧模型板测不覆盖新增模型。元数据不能证明 RK3576兼容、输入RGB/BGR配套正确、SDK实际查询格式、推理精度或性能，仍须真实运行。这里依据模型二进制中的可打印元数据，不以README作为这些张量声明的证据；可用 `strings <模型文件> | head -9` 复查。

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
    CFG["主控读取配置，填业务Config"] --> INIT["Detector.initialize"]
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

配置检查程度因模块而异：冰雪校验阈值、相机号并要求OpenCV；人员新增通道长度和标定校验；限位新增窗口／周期校验，confidence与NMS仍缺校验。客户库不解析YAML，也不监听配置文件。输出格式验证取决于warmup与后端通路，详见5.2～5.3。

<a id="72-cpu-单帧检测主链"></a>
<a id="sub-7-3"></a>

### 7.3 CPU 单帧检测主链

```mermaid
flowchart TD
    I["主控调用detect：ImageData＋所需工况"] --> V{"已初始化且本路图像合法？"}
    V -- 否 --> ERR["返回模块错误码；人员／限位可能保留旧值，冰雪清空"]
    V -- 是 --> GATE{"角度／周期／冰雪工况允许推理？"}
    GATE -- 否 --> SKIP["返回0；人员为空结果，限位可跳过或结窗<br/>冰雪作业跳帧清结果、保留相机号"]
    GATE -- 是 --> RGB["借用RGB／灰度扩展为RGB"]
    RGB --> PRE["evs_core：缩放、letterbox，保存逆映射参数"]
    PRE --> ROWS["三组业务：inferDetectionRows，严格单类YOLOX收行"]
    ROWS --> DEC["YoloXDecoder：行转Target；人员取≥0.05并逐路NMS"]
    DEC --> MAP["map_target_to_original：回到原图坐标"]
    MAP --> RULE{"执行本模块规则"}
    RULE -- 人员 --> P["人员地面定位、可选跨路合并、区域策略"]
    RULE -- 限位 --> H["选框、安装观察、更新窗口并按条件裁决"]
    RULE -- 冰雪 --> S["候选分流、NMS、HSV计量与报警"]
    P --> OUT["填业务Result，返回0"]
    H --> OUT
    S --> OUT
    PRE -. "失败" .-> ERR
    ROWS -. "失败" .-> ERR
    S -. "对象数量超限等错误" .-> ERR
```

图为共性流程；人员周期检查先于逐路图像校验，限位先校验图像再执行角度／周期门控，冰雪不做周期门控，但图像校验后以is_working==1跳过。人员的空data路会跳过，所有路均空才拒绝；非空路非法或推理失败时整次返回错误。图中人员／限位错误出口不保证清公开结果，冰雪错误出口清结果与连续计数，限位已有窗口状态也可能保留，见4.4。客户框为原图像素左上点＋宽高，内部 `Target` 为归一化中心＋宽高。

<a id="73-人员多路与告警链路"></a>
<a id="sub-7-4"></a>

### 7.4 人员多路与告警链路

```mermaid
flowchart TD
    INPUT["2或3路图像＋同步工况＋zoom_ratio"] --> PERIOD{"到检测周期？"}
    PERIOD -- 否 --> EMPTY["成功空结果；连续计数保持"]
    PERIOD -- 是 --> NEXT["下一非空路：RGB转BGR、左上letterbox、单类YOLOX"]
    NEXT --> BOX["分数≥0.05 → 按业务阈值逐路NMS → 原图像素框"]
    BOX --> SHADOW["shadow_input＋来源；位置保持未知"]
    BOX --> CONF{"达到业务置信度？"}
    CONF -- 是 --> CAL["按角色／最近倍率取标定：中心或脚点 → 地面米制坐标"]
    CONF -- 否 --> MORE{"还有非空路？"}
    CAL --> CAND["保存候选；失败定位保持未知"]
    CAND --> MORE
    MORE -- 是 --> NEXT
    MORE -- 否 --> MERGE["默认逐路输出；编译开关可启用地面点合并"]
    MERGE --> POLAR["减任务参考点 → distance_m／angle_deg"]
    POLAR --> POLICY["未知只记录；作业区内连续3次 → WARN"]
    POLICY --> OUT["展示／影子列表、平行相机数组、结果与告警"]
```

JSON在initialize加载；图像分辨率、镜像、倍率及世界参考系必须与实际相机一致。未配置标定仍能出框；影子列表保持未知位置；没有跨帧跟踪。

<a id="74-限位窗口与最终裁决"></a>
<a id="sub-7-5"></a>

### 7.5 限位窗口与最终裁决

```mermaid
flowchart TD
    F["校验图像与工况"] --> C{"有效且角度至少start？"}
    C -- 否 --> X["不推理；清窗口，Unknown"]
    C -- 是 --> A{"角度超过finish？"}
    A -- 是 --> E["用已有证据结窗，不推理"]
    A -- 否 --> P{"到检测周期？"}
    P -- 否 --> SKIP["空结果，inferred=false；窗口保持"]
    P -- 是 --> OBS["更新角度计时 → 推理与安装观察 → 累计帧数"]
    OBS --> CACHE["默认缓存最高检测分的明确Wrong／Correct"]
    CACHE --> Q{"达到min_frames或静止超时？"}
    Q -- 否 --> U["发布本帧观察，decided=false"]
    Q -- 是 --> E
    E --> Z["优先明确缓存，否则末次观察；无观察为Unknown"]
    Z --> R["NotInstalled／Wrong报警；复位，下次可重开"]
```

缓存开关关闭时使用末次观察；公开本帧框不保证来自最终判定的证据帧。

<a id="75-冰雪候选与计量分流"></a>
<a id="sub-7-6"></a>

### 7.6 冰雪候选与计量分流

```mermaid
flowchart TD
    INPUT["初始化及图像参数校验"] --> WORK{"is_working == 1？"}
    WORK -- 是 --> SKIP["成功跳帧：清计数与结果、耗时0、保留相机号"]
    WORK -- 否 --> ROW["预处理／单类YOLOX → 逆映射／检查／像素裁剪"]
    ROW --> CAND["合法候选 → snow_detections；保留低分、零分、重复"]
    ROW --> FILTER["正分且达到置信度 → NMS；无2对象上限"]
    FILTER --> EMPTY{"业务对象为空？"}
    EMPTY -- 是 --> ZERO["清计数；保留候选，成功返回"]
    EMPTY -- 否 --> VALID["逐对象检查小框、交叠、暗或均白；有效者做HSV计量"]
    VALID --> HIT{"任一有效对象比例达到阈值？"}
    HIT -- 是 --> COUNT["计数加1，饱和到3；达到3才WARN"]
    HIT -- 否 --> CLEAR["计数清零，NONE"]
    COUNT --> OUT["MATCH；仅唯一业务对象且有效时公开比例，否则-1"]
    CLEAR --> OUT
    CAND --> OUT
    INPUT -. 错误 .-> ERR["外层清结果与计数；相机未知，返回错误码"]
```


当前OpenCV产品库已构建，零分stub与脚本runtime正分／异常输出已测试；合成场景可验证HSV与连续计数调用，真实模型和现场精度未验收。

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

把以下程序保存为宿主工程的 `main.cpp`。模型路径从命令行传入，库由8.8的CMake链接。该调用已用默认安装头／库和stub验证，输出成功空结果；真实人员模型适配见7.8.2。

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

使用 `LimitStatusConfig` 与 `WorkingCondition`，输入紧凑RGB／灰度，提供合理递增图像时间戳。返回0后分别处理inferred、本帧detections、decided、switch_state与alert_level；抽帧跳过不等于未安装，角度超窗可不推理而结窗。最终Unknown不按Wrong／NotInstalled自动报警。

有框分类需OpenCV且需独立带标签ROI测试；正确／错误安装、低对比、模糊、方向偏转和孔位置偏差应分别验收。窗外不推理，窗内按detect_period_ms限频；初始化AlgorithmConfig决定角度、次数及超时。默认缓存明确观察，但最终状态可不对应本帧框，宿主需按decided处理；基本臂、失败帧和结窗后重开语义仍须明确。

<a id="114-场景四冰雪接入"></a>
<a id="sub-7-8-4"></a>

#### 7.8.4 场景四：冰雪接入

开启OpenCV并验证真实runtime；以 `WinchSnowConfig` 绑定一个0～254相机号，一实例一路，主副卷扬各建实例。改用 `detect(image,condition,result)`；图像合法且is_working恰为1时成功跳帧，0时检测。宿主负责可靠工况、重试及告警锁存；成功无告警也可能只是跳帧，不能当作已完成冰雪检查。

读取告警前不以 `snow_ratio!=-1` 为门槛，双对象报警仍可能比例未知；`snow_detections` 用于观察卷扬候选。若现场必须逐卷扬显示比例／有效性，目前公开接口信息不足，需要补充契约后实现。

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

core与snow为1.0.0.0／SONAME1；person为1.2.0.0／SONAME1；height为2.0.0.0／SONAME2。四份版本头由 `cmake/version.h.in` 生成到build并安装。**此前冰雪detect签名已变，本轮又改变共享ImageData布局，版本及SONAME均未随之调整**；人员、限位和冰雪宿主都须同步头库重编，不能仅替换某组业务库。

完整安装SDK和构建树均支持 `find_package(edgevision CONFIG REQUIRED)`，导出core与三个业务目标，stub配置另导出rknnrt；`edgevision::alog` 已删除。按模块tar包刻意不包含全仓CMake包，应手工指定include／lib，或使用完整SDK。导出头路径仍硬写include，自定义 `CMAKE_INSTALL_INCLUDEDIR` 可能失配；构建树包有源码／build绝对路径，不能按安装SDK迁移。[安装与导出](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:159)

| 配置 | 依赖和搜索路径 |
| --- | --- |
| 主机stub | 业务→core；core内嵌ALOG并依赖rknnrt；core安装RUNPATH为 `$ORIGIN` |
| 真实SDK | SDK头和runtime为core私有依赖，不导出编译机SDK路径；core不写SDK RPATH，宿主负责运行库搜索路径 |
| OpenCV | height穿孔及snow计量需要core/imgproc，person标定另需calib3d；本次完整构建和5项CTest通过 |

core与业务默认隐藏内部ELF符号，公共类和函数用 `types.h` 中的EVS_API导出；原export.h已删除。`decode_flat6` 没有旧decode_person别名。Windows自动导出变量仍设置在函数作用域，未构建Windows，不能保证生效。

<a id="sub-8-2"></a>

### 8.2 现行选项与依赖

| 选项／变量 | 现行语义 |
| --- | --- |
| `BUILD_TESTING` | CTest提供，默认ON；无OpenCV为4项，OpenCV为5项；OFF不创建测试 |
| `EVS_WITH_OPENCV` | 默认OFF；ON启用冰雪计量、限位穿孔与人员地面标定 |
| 日志构建 | 固定PIC静态归档内嵌core；EVS_ALOG_STATIC已删除，旧-D参数不再控制配置 |
| `RKNN_API_LIB` | 真实runtime文件；可用同名环境变量 |
| `RKNN_API_LIB_DIR` | 不给完整库路径时搜索rknnrt/rknn_api |
| `RKNN_API_INCLUDE_DIR` | 真实SDK头目录 |
| `OpenCV_DIR` | 含OpenCVConfig.cmake的配置目录；显式-D优先于同名环境变量，库与示例应选同一套 |
| `EVS_OPENCV_DIR`／`EVS_OPENCV454_DIR` | 前者为build.sh的配置目录别名；后者由脚本／示例尝试展开安装前缀，直接配置业务模块时不保证相同展开行为 |
| `EVS_OPENCV_INCLUDE/CORE/IMGPROC` | 三个**环境变量**同时给出时替代find_package |
| `EVS_BUILD_EXAMPLES` | 默认OFF；ON同时纳入6个限位及3个人员示例，需OpenCV图像读写依赖 |
| `EVS_PERSON_MERGE_MULTI_CAMERA` | 默认OFF；开启人员跨路地面点分组融合 |
| `EVS_HEIGHT_LIMIT_RESULT_BUFFER` | 默认ON；缓存明确安装判定，关闭则用末次观察 |
| `CLANG_FORMAT` | 指定检查程序；没有可执行程序就不创建check-format |

人员OpenCV分支单独find_package要求core/calib3d/imgproc，因此仅指定旧EVS_OPENCV_*三个环境变量不足以保证全仓依赖配置完整。

任一 RKNN_API_* 有值即进入真实SDK分支；未找到库变量或缺头目录时配置失败。直接给不存在的完整库路径可能到链接阶段才报错，配置通过不证明SDK路径有效。三个值全部未设置时自动用stub，并打印 `No RKNN SDK given`。stub只保证SDK接口存在，不检查模型内容；后端仍要求路径存在且文件非空。[SDK选择](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:92)

真实SDK分支也会默认创建同一批使用占位模型的测试；它们不是硬件模型测试，板端构建应设 `BUILD_TESTING=OFF`。

旧 `EVS_BACKEND=mock/x86/onnx` 不会切换运行时；旧 `EVS_BUILD_SHARED=OFF` 也不会产生core／业务静态归档。继续使用旧命令即使配置结束，也可能只是带未使用变量的默认stub构建。

<a id="sub-8-3"></a>

### 8.3 固定提交的构建验证

**当前6367d2c实测（2026-11-03）**：在新目录 `/tmp/edgevision_audit_6367d2c_default` 与 `_opencv` 完成Release全量构建；无OpenCV CTest **4/4**，OpenCV＋全部10个示例CTest **6/6**。环境为GNU13.3、CMake3.28.3、OpenCV4.6，未提供真实RKNN SDK。新增测试runtime隔离于 `tests/winch_runtime/Release/librknnrt.so`，仅由冰雪测试选择，不会替换产品stub或进入交付库。`test_winch_snow`覆盖三帧确认／中断／重新确认、双对象且公开比例未知、阈值变化／不变／非法更新、异常清结果，以及关闭预热时的模型契约校验；`test_winch_snow_example`覆盖CLI配置与序列回放。

```bash
cmake -S /home/tronlong/lyp/code/edgevision -B /tmp/edgevision_audit_6367d2c_default -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/edgevision_audit_6367d2c_default -j4
ctest --test-dir /tmp/edgevision_audit_6367d2c_default --output-on-failure
cmake -S /home/tronlong/lyp/code/edgevision -B /tmp/edgevision_audit_6367d2c_opencv -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build /tmp/edgevision_audit_6367d2c_opencv -j4
ctest --test-dir /tmp/edgevision_audit_6367d2c_opencv --output-on-failure
```

正分输出来自脚本runtime，不是模型推理；它能验证业务链路与时序，不能证明模型精度。配置仍有GNUInstallDirs开发警告；本机缺clang-format，未跑格式检查。安装、宿主、模块打包、旧探针及人员Python工具测试本轮未重跑；冰雪示例Python回归已执行，见下方补充记录。

**同日补充核验**：逐文件阅读examples/winch_snow的全部6个跟踪文件，直接运行test_demo.py并同时传--build-checks与--temporal-runtime，8项全部通过、无跳过；另补9项解析／入口定向检查，全部符合正文描述。相较CTest，额外覆盖资源改变不重链时的复制更新、build.sh自定义目录及替换模型；build.sh使用主机工具链／stub SDK模拟，不能称为真实交叉构建通过。完整命令、15帧期望输出与未覆盖项见[四API报告11.9](卷扬冰雪四个对外API调用链分析_0836b37.md#section-11-9)。

**以下8.3.1～8.3.6保留0836b37历史实测**，其数量、路径及缺陷结论按该提交解释；其中冰雪错误残留与测试覆盖不足已由本轮修复和上述测试取代。环境为Linux x86_64、GNU C/C++13.3.0、CMake3.28.3、OpenCV4.6.0，使用vendored RKNN stub，源码未修改。本机缺clang-format，未跑风格检查。

```bash
EVS_SRC=/home/tronlong/lyp/code/edgevision
EVS_WORK=/tmp/edgevision_audit_0836b37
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

#### 8.3.1 默认配置：构建与CTest 4/4

```bash
cmake -S "$EVS_SRC" -B "${EVS_WORK}_default" -DCMAKE_BUILD_TYPE=Release
cmake --build "${EVS_WORK}_default" -j4
ctest --test-dir "${EVS_WORK}_default" --output-on-failure
```

test_types、test_winch_snow、test_height_limit、test_person_detection全部通过。无OpenCV的snow只验证NotSupported及错误路径；没有可用的纯框检测降级。

stub固定640×640×3 NHWC UINT8，输出[1,8400,6]全零float分数，不执行模型。这些测试不证明真实目标正例、HSV／穿孔精度、NCHW、量化或NPU性能。[stub实现](/home/tronlong/lyp/code/edgevision/third_party/rknn_stub/stub.c:11)

<a id="sub-8-3-2"></a>

#### 8.3.2 日志内嵌与符号验证

当前日志只有固定静态嵌入一种配置，不再单独运行EVS_ALOG_STATIC矩阵。默认构建中的libalog.a仅为内部中间产物，产品仍为共享库。

19cfba8的readelf／nm确认安装core依赖rknnrt、不依赖libalog，RUNPATH为$ORIGIN，且导出alg_log_set_cb和alg_log_emit；日志探针注册后收到4条。相关日志实现及构建规则本轮未改，未重复符号探针，也未验证外部客户套件版本。

b88b8bd默认／静态日志各4/4为旧配置历史结果，不再作为当前存在两种日志模式的依据。

<a id="833-opencv产品可构建测试未全通过"></a>
<a id="sub-8-3-3"></a>

#### 8.3.3 OpenCV：全量构建与CTest 5/5

```bash
cmake -S "$EVS_SRC" -B "${EVS_WORK}_opencv" \
  -DCMAKE_BUILD_TYPE=Release -DEVS_WITH_OPENCV=ON -DEVS_BUILD_EXAMPLES=ON
cmake --build "${EVS_WORK}_opencv" -j4
ctest --test-dir "${EVS_WORK}_opencv" --output-on-failure
```

全量构建及5项CTest全部通过，含人员标定测试。冰雪断言已改为要求合法零分候选非空且各confidence为0；新覆盖作业跳帧清结果、图像校验先于工况及恢复检测。[测试断言](/home/tronlong/lyp/code/edgevision/tests/test_winch_snow.cpp:563)

这修复了b88b8bd的4/5失败，不证明真实有对象的HSV计量已经验收。测试先用成功跳帧把结果清空，再检查非法图像，未覆盖“旧WARN→错误调用”；独立探针已复现该缺口。本轮未重跑人员合并ON／限位缓存OFF配置，也未执行aarch64／OpenCV≥4.8完整兼容部署分支。

<a id="sub-8-3-4"></a>

#### 8.3.4 安装、动态依赖与外部调用

```bash
cmake --install "${EVS_WORK}_default" --prefix "${EVS_WORK}_sdk"
cmake --build "${EVS_WORK}_default" --target package-modules -j4
```

完整SDK安装成功，包含core、三组业务、stub runtime、四份版本头、客户／核心头、配置、文档及CMake包；不含libalog、alog.h、export.h和模型。最小人员宿主通过find_package编译并运行，输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff`。

打包生成 `edgevision_person_detection_1.0.0.0_x86_64.tar.gz`、height_limit和winch_snow对应包。每个包只含本模块业务库及其头／配置，另带core、共享客户头、核心头、文档和stub runtime；本次检查均不含其它业务库、alog、模型或CMake包，三个包均已包含int64_t时间戳的新公共头。包名版本统一取根project的1.0.0.0，**不是**person的1.2.0.0或height的2.0.0.0；架构来自CMAKE_SYSTEM_PROCESSOR。[打包目标](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:234)、[打包脚本](/home/tronlong/lyp/code/edgevision/cmake/PackageModules.cmake:20)

按模块包使用include／lib手工接入；find_package用于完整SDK或构建树。真实SDK模式不安装RKNN runtime；OpenCV及其传递依赖、客户alog.h和真实模型仍需配套准备。主机stub包不能直接用作板端交付。

<a id="sub-8-3-5"></a>

#### 8.3.5 示例编译与独立构建历史

0836b37根工程启用EVS_BUILD_EXAMPLES后，6个限位与3个人员入口均编译通过；6367d2c额外构建winch_snow_basic，当前共10个，新增CLI测试通过；补充BuildTests已执行冰雪独立构建，两类旧示例独立构建未重跑。两份build.sh删除EVS_ALOG_STATIC传参的语法验证属于19cfba8记录，本轮脚本调整模型来源，未重跑真实交叉脚本。

**b88b8bd历史记录**：根工程9个stub入口运行均返回0，两类独立示例构建通过，代表入口RUNPATH为$ORIGIN；限位角度／周期／计数／静止打印PASS，batch及人员生成标注结果。该记录不替代当前板端部署，已知脚本缺口见6.2。

独立构建仍可使用构建树包，例如：

```bash
cmake -S "$EVS_SRC/examples/height_limit" \
  -B "${EVS_WORK}_height_examples" \
  -Dedgevision_DIR="${EVS_WORK}_opencv/cmake"
cmake --build "${EVS_WORK}_height_examples" -j4
```

此独立命令为复现入口，本轮未执行。

<a id="sub-8-3-6"></a>

#### 8.3.6 定向探针与历史边界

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

表中历史探针保留原提交；所有定向探针均不计入当前CTest。本次未修改仓库测试或业务源码，仍无真实模型、有对象HSV及板端性能结果。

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

`e60d3be` 复核时重新尝试因环境缺Tk，四个模块导入失败，未进入74项测试；该依赖错误不作为业务回归失败。16个Python文件均通过AST语法解析。真实相机／RKNN、Windows包和现场精度仍未验证。

<a id="sub-8-5"></a>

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

上述命令未开OpenCV，snow不能成功初始化，人员也不能加载标定。正式计量／定位需开启OpenCV并提供含calib3d的目标库；主机构建及测试范围见8.3.3。每次换工具链使用新build目录；检查产物架构、runtime／SDK版本、glibc与OpenCV ABI、模型适配、库搜索路径及宿主重编。不能复制x86 stub到板端代替真实runtime。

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

- workflow允许MR、分支和任意tag，抑制已有MR的分支流水线。但两个检查／构建job没有rules，按GitLab默认排除MR作业的语义推导，可能出现MR无检查、分支又被抑制的漏跑风险；尚未经服务器CI Lint验证。[本仓规则](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:7)、[GitLab规则说明](https://docs.gitlab.com/ci/jobs/job_rules/)
- 发布job只匹配v前缀tag，并要求去v后的字符串等于根project版本。当前 `v1.0.0.0` 通过，`v1.0.0`、`v1.0.0.1` 被拒绝；非v标签仅检查／构建。脚本不比对CHANGELOG或各业务版本。[版本检查](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:65)
- release通过artifact取得前序模块包；打包架构来自CMAKE_SYSTEM_PROCESSOR，上传阶段按uname -m找包，异构runner或交叉配置可能不一致。[GitLab产物传递规则](https://docs.gitlab.com/ci/jobs/job_artifacts/)
- 包上传用 `CI_JOB_TOKEN`，创建Release用 `GITLAB_RELEASE_TOKEN`。HTTP错误使curl失败；若第二步失败，包可能已上传，脚本不回滚。[发布请求](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:81)

**6367d2c已修正包名偏差**：Release JSON中三个资源名与下载URL均改成 `edgevision_<模块>_<版本>_<架构>.tar.gz`，与上传文件名一致。此前19cfba8发现的连接号／下划线差异已消除；本轮仅核对源码，没有向GitLab发送发布请求。[上传名称](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:88)、[Release URL](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:95)

**历史验证范围（807fd77）：** 本地YAML解析和三个job的Shell语法检查通过；以替代curl模拟发布，正确tag能生成压缩包及合法Release JSON，错误tag被拒绝。实际runner、服务端lint、权限、上传和Release均未验收。

风格检查覆盖modules、examples的C++／头、alog、include/src/tests，未覆盖Python、示例compat.c及stub头。CI未启用OpenCV和示例，不能覆盖新增冰雪工况测试的OpenCV分支、示例兼容部署或真实有目标业务问题；当前OpenCV断言已通过；本机缺clang-format，未执行格式检查。[扫描范围](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:252)

<a id="sub-8-7"></a>

### 8.7 历史测试与板端记录的使用限制

旧基线 `e3e86d9` 的mock共享6/6、纯静态4/4，`d6b63ba` 的OpenCV／CLI／模型回归，以及更早设备帧率和UI取证，均属于旧架构。当前测试、输入、库名、模型路径、日志和业务接口已变化，不能转写为当前 `6367d2c` 的实测保证。

d24c481的OpenCV全量构建曾在CalibrationSet测试链接处失败，原4项子集3通过、冰雪失败；随后a0aa869已修复测试装配并将标定纳入CTest；b88b8bd时仍有的冰雪候选断言现也已修复。该旧失败不再作为现存构建阻断。

本报告保留历史基线和变更对照以解释迁移；旧截图、Base64架构图、过时命令及逐次历史结果不再置于现行实现正文。旧SDK和 `archives/` 可用于历史追溯，不能作为本提交二进制。若需重用旧结论，必须同时复核提交、模型SHA、设备、runtime、预处理与宿主版本。

<a id="117-业务共享库的链接与部署"></a>
<a id="sub-8-8"></a>

### 8.8 业务共享库的链接与部署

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
| `UnderLoadDetector` | `PersonUnderLoadConfig` | `PersonUnderLoadResult` | `detect(boom, left, right, condition, result)` |
| `UnderBoomDetector` | `PersonUnderBoomConfig` | `PersonUnderBoomResult` | `detect(left, right, condition, result)` |
| 限位 `Detector` | `LimitStatusConfig` | `LimitStatusResult` | `detect(image, condition, result)` |
| 冰雪 `Detector` | `WinchSnowConfig` | `WinchSnowResult` | `detect(image, condition, result)` |

公共依赖为core（内嵌日志），真实推理另需同架构 `librknnrt.so`。冰雪计量、限位穿孔及人员标定均需启用OpenCV；人员另需calib3d。产品库及当前5项OpenCV测试已通过，验证边界见8.3.3。

**方式一：宿主与源码一起构建。** 宿主目录放置7.8.1的 `main.cpp` 和下面的 `CMakeLists.txt`，配置时传 `-DEDGEVISION_SOURCE_DIR="$EVS_SRC"`；OpenCV选项按第八章设置。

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
cmake -S "$EVS_WORK/host" -B "${EVS_WORK}_host" \
  -DCMAKE_PREFIX_PATH="${EVS_WORK}_sdk"
cmake --build "${EVS_WORK}_host" -j4
# 仅用于主机stub；板端传入真实模型。
printf 'stub' > "$EVS_WORK/example.stub.rknn"
env LD_LIBRARY_PATH="${EVS_WORK}_sdk/lib" \
  "${EVS_WORK}_host/evs_host" "$EVS_WORK/example.stub.rknn"
```

构建树方式将包位置改为 `-Dedgevision_DIR="${EVS_WORK}_default/cmake"`，无需先安装。需要限位或冰雪时替换／追加对应 `edgevision::height_limit`、`edgevision::winch_snow` 并使用各自接口；公共头由目标接口传递。**构建树接入必须保留显式core链接**：业务目标对core是PRIVATE依赖，单独链接业务目标不能传播其公共客户头所需的evs包含目录；安装后头被合并到同一include目录，可能掩盖这一问题。

`e60d3be` 核验时验证了两种接入方式、默认／静态日志SDK，并将默认SDK复制到新前缀重新查找包、编译和运行；均输出 `status=0 display=0 shadow=0 alert=0 camera=0xffffffff`。不再需要手工查找tool或额外指定stub构建目录；生成版本头也经安装包编译检查。

**板端部署。** 保持下列目录关系，将实际so文件及对应SONAME符号链接一同交付（height为.so.2，其余产品为.so.1）；真实SDK配置不自动安装RKNN运行库，模型也需单独交付。

```text
deploy/
├── bin/evs_host
├── lib/                    所需业务库、core（内嵌ALOG）
│                           配套librknnrt及所需OpenCV运行库（或使用板端系统库）
└── models/                 经验证的真实RKNN模型
```

在 `deploy/` 下启动人员示例：

```bash
env LD_LIBRARY_PATH="$PWD/lib" bin/evs_host "$PWD/models/person.rknn"
```

宿主负责模型路径和YAML到Config的转换，库不自动读取模板。日志注册使用客户集成套件提供的alog.h并链接core，不再链接edgevision::alog或私有libalog.a。按模块tar包不含CMake包，手工链接人员库可使用 `-I<包>/include -L<包>/lib -lperson_detection -levs_core`，并配置运行库搜索路径；完整安装SDK可用前述find_package。设备上的库、头、模型与工具链须配套，主机stub不可部署为板端runtime。

<a id="九接口设计与数据契约"></a>
<a id="sec-09"></a>

## 9. 接口契约与配置映射

<a id="sub-9-1"></a>

### 9.1 客户头、类型与ABI迁移

客户包含 `alg/person_detection.h`、`alg/height_limit.h`、`alg/winch_snow.h`，共享业务结构由 `alg/alg_common.h` 定义，错误类型由 `evs/types.h` 提供。现行 `evs::winch_snow` 与旧 `evs::winch_ice` 不同，类／命名空间／结构字段／库名都发生变化，不能只重命名so替换旧插件。

PIMPL减少实现细节暴露，但接口仍含 `std::string/std::vector/std::unique_ptr` 和C++名字修饰，依赖工具链、标准库与编译ABI。此前重构在WorkingCondition插入zoom_ratio／steel_rope_height，人员Config／Result增加容器，限位枚举重排及Result增加inferred，公共布局已改变；此前EvsStatus更名为EvsErrorCode且无旧别名，EVS_API合入types.h，冰雪新增工况且无旧重载；0836b37将ImageData.timestamp_ms从uint32_t改成int64_t；本轮WorkingCondition末尾新增float actual_lifting（吨），UnderLoadDetector::detect新增首个boom_image参数，改变结构布局与C++符号，而各库版本／SONAME未同步调整。默认actual_lifting=0会关闭载荷下方区域报警，升级宿主必须实际赋值，不能只改编译签名。height升为SONAME2，person仍为SONAME1也不构成旧宿主ABI兼容承诺；应同步整套客户头、core及业务库并重编宿主。没有旧冻结头／插件混用测试，也没有C ABI算法包装。

<a id="sub-9-2"></a>

### 9.2 图像、框与缓冲

| 类型 | 坐标／格式 | 宿主应注意 |
| --- | --- | --- |
| `ImageData` | 紧凑RGB24或8位灰度；uint32尺寸；int64_t timestamp_ms（毫秒） | 无stride、buffer length、相机号或颜色枚举；新布局须重编宿主 |
| 底层 `Frame` | RGB/BGR/NV12，字节stride，timestamp_us，camera_id | CPU必须有data；dma_fd不能替代它 |
| 内部 `Target` | 归一化中心x/y与w/h | decoder阶段相对模型；逆映射后才相对原图 |
| `Detection`／`DetectedObject` | 原图像素左上x/y＋width/height，uint32 | 不能再套中心坐标公式；不要重复乘图宽 |
| 人员位置 | 展示目标可为米制距离与顺时针角度；未知为-1 | 影子目标仍未知；有框不保证定位成功，不把-1当0米 |

客户make_frame会拒绝空指针、非正尺寸、不支持通道以及可能溢出的尺寸；人员允许部分空路，限位／冰雪单路空输入报错。RGB借用至返回，灰度局部扩展；人员内部再转BGR，库不负责释放原始像素。没有缓冲长度可校验实际可读内存，也不应把BGR字节标成RGB送入。

`map_target_to_original`不裁剪归一化框。人员／限位的像素转换先钳制左上点，再以原宽高限制右下边界，左／上越界时没有扣掉被裁去部分，可能把框向图内画大。例如100×100图、中心(0,0)、归一化宽高(0.4,0.4)，正确图内交集为20×20，e60d3be实测两个转换函数均输出(0,0,40,40)。冰雪按四边先裁剪再舍入，此例为20×20；差异不只是1像素舍入。当前人员定位取该输出框的中心／底边中心，因此该缺陷还会改变地面位置与区域判断；限位内部安装ROI另用原始Target裁剪，展示框与ROI也可能不一致。[人员转换](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:452)、[限位转换](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:164)

<a id="sub-9-3"></a>

### 9.3 工况、单位与同步

`WorkingCondition.context_valid` 默认true，焦距默认0，臂长／幅度为米、角度为度；包含is_working、起升／伸缩动作、timestamp_us及新增actual_lifting（吨，默认0）；载荷下方人员仅在其有限且≥1吨时启用报警区域。库不检查图像／工况时间差，也不要求时间单调；限位自身用图像timestamp_ms算静止时长，倒退存在前述风险。[工况定义](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:69)

**timestamp_ms现为int64_t毫秒**；这改变公共ImageData布局，不只是日志格式修正。本机x86_64结构由24变32字节，时间戳偏移由20变24；旧宿主必须重编。人员取各路低32位的最大值，限位周期及静止计时也隐式截成32位，故不支持完整64位持续时间语义；负时间戳未拒绝，毫秒乘1000写入Frame.timestamp_us也未做溢出校验。示例interval／still日志已用%lld及long long转换，日志正确并不代表内部计时已64位化。[公共字段](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:59)、[人员截断](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1000)、[限位计时](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:384)

人员会校验更多业务数值，限位围绕臂长／臂角有效性处理；冰雪新增工况参数，仅按is_working==1跳帧，忽略context_valid和起升／伸缩动作。zoom_ratio为臂头当前倍率，默认0表示未知，决定最近倍率标定选择；focal_length和steel_rope_height尚未参与算法，不能用焦距替代zoom_ratio。多路图像／工况的同步仍由宿主保证。

<a id="sub-9-4"></a>

### 9.4 相机号：三种现行行为

通用 helper 定义低字节先放第一路、空字节0xFF。例如 `pack_camera_channel(7)==0xFFFFFF07`，相机0为合法值。但客户实现没有统一遵守这个形式：

| 模块／入口 | 本提交实际值 | 影响 |
| --- | --- | --- |
| 三个人员标量结果 | 成功也保持默认`0xFFFFFFFF` | 不用此标量识别来源 |
| 人员目标来源数组 | 非空video_channel按角色映射到display／shadow平行数组；未配置则为空 | 合并展示只保留代表框来源，其融合位置可来自多路；不是完整贡献相机列表 |
| 高度限位结果 | 成功也保持`0xFFFFFFFF` | 不能靠返回字段判断实际通道 |
| 卷扬冰雪结果 | 直接写配置单号，如`7==0x00000007` | 高字节不是0xFF；不可按通用打包解释 |
| 冰雪错误调用 | 外层清结果后为0xFFFFFFFF | 与成功作业跳帧保留配置号区别；先检查返回码 |

冰雪当前测试也断言camera==7，说明这不是报告中的进制显示问题。宿主应明确按模块处理并在外部保存路由信息；公共头引用pack的注释与实现不一致，应作为接口整改项。[冰雪赋值](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:277)、[人员结果发布](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:1199)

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
| `0x00074001` | 限位窗口参数／初始化周期非法 |
| `0x00071002` | 限位单路data为空 |
| `0x00073003` | 限位图像尺寸非法 |
| `0x00081009` | 冰雪合法配置但构建无OpenCV |
| `0x00081003` | 冰雪非法热更新；已取消NMS对象数量上限 |
| `0x00084001` | 冰雪初始化配置非法 |
| `0x00082003` | 冰雪初始化无条件校验的模型契约或逐帧输出形状不符 |
| `0x00083001` | 冰雪预热或逐帧推理失败，保留具体类别 |

不要把头文件常见错误码清单当成每条失败路径的穷举。特别是文件打不开返回StorageRead；成功初始化也不等于所有输出验证已经执行，底层通用infer仍可成功空结果，但当前业务均走严格Rows，不再由该通用分支解释人员空输出。

<a id="sub-9-6"></a>

### 9.6 冰雪专用接口的数据契约

宿主先检查返回码，再判断是否作业跳帧、读取候选（不要求MATCH）、比例和告警。错误返回时外层清空结果和连续计数，默认相机为未知；成功跳帧仍保留配置相机号。候选数组可在NO_RESULT时非空；MATCH不保证可计量；比例-1不保证无报警。

| 情形 | result_code | snow_ratio | alert |
| --- | --- | --- | --- |
| 合法图像且is_working==1 | NO_RESULT（候选空、耗时0、保留相机号，计数清零） | -1 | NONE |
| 只有低分合法卷扬候选 | NO_RESULT（计数清零，跳过像素准备） | -1 | NONE |
| 一个业务对象，计量有效 | MATCH | 当前帧0～1 | 连续3个有效超标推理帧才WARN |
| 业务对象全部过小／交叠／不可观测／未超标 | MATCH | 单对象有效则数值，否则-1 | NONE，计数清零 |
| 多个业务对象，至少一个有效超标 | MATCH | -1 | 连续3个此类超标帧才WARN；不要求同一对象 |
| NMS后超过两个对象 | 正常继续计量，不再报数量错误 | -1 | 按上述三帧确认 |
| 未初始化、非法图像、推理／后处理失败及捕获标准异常 | 调用错误；结果重置，计数清零 | -1 | NONE |
| 无OpenCV初始化 | NotSupported，不能正常检测 | 不适用 | 不适用 |

阈值实际变化、成功初始化与release也清计数；相同配置和非法更新保留计数。结果框、比例及耗时不做跨帧平均，WARN不锁存。宿主仍无法读取逐对象valid／ratio／掩码；不能用公开snow_ratio是否为负作为告警门槛。测试覆盖是脚本runtime的合成正例，现场计量仍待验收。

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

算法库输出的是观测与判断，不负责执行联锁、保持报警、恢复策略或传感器故障处置。`ALERT_NONE` 可表示无对象、未知距离、未知姿态、计量无效、窗口未结束或冰雪作业跳帧，不能一律解释为确认安全。人员／限位错误调用还可能保留旧告警；冰雪已清结果，但前三个超标帧中的前两帧仍NONE。必须先检查返回码。人员已接入地面定位；缺标定、倍率未知、投影失败或参考工况无效仍可使有框目标保持未知，正式接入必须验证这些降级状态。

头文件中的≤1秒、≤15秒、≥1fps是需求／说明，当前没有相应强制执行与本次硬件验收。此前五处初始化注释已由“约60秒返回Timeout”改为“超时控制预留，当前实现未启用”，属于说明纠正，没有增加超时机制。SDK卡死、低帧率、时戳倒退、相机离线后的主控行为须由产品定义并验证。[初始化说明](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:133)

<a id="十二问题清单后续重点与验证边界"></a>
<a id="sec-11"></a>

## 11. 源码问题与验证结论

<a id="121-已确认问题与影响"></a>
<a id="sub-11-1"></a>

### 11.1 已确认问题与影响

优先影响识别／告警的项目如下；“源码确认”不等于已在设备复现。

| 问题 | 影响与证据 |
| --- | --- |
| 可选人员跨路合并允许重复角色同组 | 可能合并不同人员并改变位置；b88b8bd内部探针复现，当前算法未修复，默认关闭，见5.5.4 |
| 人员／限位左上越界像素框转换不正确 | 框可大于真实交集；新增人员定位依赖此框，影响脚点／中心和区域判断，见9.2 |
| 限位confidence=0保留零分框 | stub无目标可由NotInstalled报警变为Unknown不报警，原探针及当前源码见5.6.1 |
| NV12转色查表错误 | 底层Frame通路明显偏色；客户RGB入口不经过NV12转换，见5.1及8.3.6 |
| 底层通用infer的NCHW标记与NHWC字节不一致 | 风险仍在直接调用底层API时存在；当前三组业务均使用固定提交NHWC的Rows，见5.2 |
| 人员模型及标定仍需现场验证 | 单类模型与C++通路的旧不匹配已调整；插值／边缘／NMS顺序仍与Python有差异，同一标定复制多路／倍率仍不成立，见5.5.1、6.2～6.3 |
| 无效工况的near-load立即告警分支不可达 | 吊钩参考转换先将位置置未知，与策略注释不一致，见5.5.3 |

接口和窗口仍需对齐的部分：

| 问题 | 影响与入口 |
| --- | --- |
| 人员／限位错误返回仍不保证清结果 | 前置错误可残留旧告警；冰雪已在c9d1bb7清结果、f8828ff清计数，历史三组探针不可全量套用，见4.4 |
| 人员／限位更新参数未校验；限位NMS仍未接入 | 人员NMS已生效并影响影子，但非法更新仍成功；使用处钳值不等于配置校验，见5.8 |
| 人员固定影子下限与NMS数值／性能边界 | confidence低于0.05也无法恢复更低分；IoU未限幅，无Top-K，需补正分模型及持续性能验证，见5.5.1、8.3.6 |
| 限位无基本臂基准，结窗立即允许重开 | 与业务时机／锁存需求需进一步确认，见5.6.2 |
| 64位公开时间戳仍被内部32位计时截断 | 人员周期、限位周期／静止计时均丢高位，长间隔及负值行为未对齐；已探针复现，见8.3.6、9.3 |
| 错误帧与抽帧边界 | 跳帧不推进策略，失败不统一清轮次，宿主仍需定义离线与失帧行为，见5.5～5.6 |
| 标量相机号不统一 | 人员已有目标来源数组，但人员／限位标量仍未知，snow直接单号，见9.4 |
| 底层通用输出不认识仍可能成功空结果 | 当前人员已退出该分支；直接调用infer的消费者仍需自查，见5.3.2 |
| 影子过滤、最终限位证据、冰雪逐对象信息与注释／需求有差异 | 影子不是全原始输出；最终限位状态不一定对应本帧；snow隐藏逐对象valid／ratio，见第五章 |
| 公共ImageData布局及冰雪签名变化但版本未充分体现 | 三组业务共享新64位时间戳布局；只替换so会有ABI风险，须同步头库重编，见9.1 |

构建与部署的实测失败及剩余风险：

| 问题 | 影响与入口 |
| --- | --- |
| CI Release文件名偏差已修复 | 6367d2c统一三个资源名及URL为下划线；服务端发布未验收，见8.6 |
| 部署脚本删除所需compat文件 | aarch64＋OpenCV≥4.8分支链接后又删除同目录产物，后续无恢复；源码确认，见6.2 |
| 示例模型来源已统一 | 限位／人员改从根models/取模型；仍需核对真实平台与模型精度，见6.6 |
| 示例运行库与自定义包路径仍不完整 | RPATH和compat链接已修复，alog已内嵌；runtime交付及自定义BUILD_DIR包路径仍需处理，见6.2 |
| 构建树业务target未传播core公共头依赖 | 当前消费者须显式链接业务＋core；本轮宿主验证通过，见8.8 |
| MR检查job触发规则风险、CI未覆盖OpenCV | 可能漏跑MR检查，也未覆盖当前OpenCV工况／标定路径，见8.6 |
| runtime与交叉SDK需自行匹配 | 真实SDK安装不带runtime；脚本有原开发机绝对路径，见8.5 |
| 其它已有边界 | ALOG回调注册竞争、底层重复load／release状态、预处理边缘与stride防御、Windows导出作用域、Doxygen遗漏，分别见5.1～5.2、6.1、6.5、8.1 |

<a id="122-如何判断是否具备交付条件"></a>
<a id="sub-11-2"></a>

### 11.2 如何判断是否具备交付条件

6367d2c主机构建、4/4及6/6 CTest与10个示例编译已验证；完整安装宿主和打包仅有0836b37历史记录。人员／限位错误结果及脚本部署仍有缺口；冰雪错误清空和Release包名已修复。客户alog.h、真实SDK与模型也须另行配套，不能由主机通过推定可直接现场交付。

现场交付仍须验证真实模型／颜色布局、每路与每倍率车体标定、人员区域正例、限位穿孔及证据切换、冰雪有效／无效比例、故障降级和板端持续运行。主机stub和源码探针不替代这些验收。

<a id="123-建议实施顺序"></a>
<a id="sub-11-3"></a>

### 11.3 建议实施顺序

1. 对齐人员／限位错误结果契约并覆盖“旧告警→失败”；建立OpenCV／10示例CI，修正部署脚本compat及运行库，验证新的统一模型来源。
2. 完成时间戳内部64位化及ABI迁移；验证人员新YOLOX／BGR／NMS正例与性能，修正越界框、NV12转色及底层通用输入布局。
3. 完成每路／倍率车体标定及C++正例验收；可选跨路合并先修角色冲突再启用。
4. 验证限位明确缓存与末次回退，明确基本臂、失败帧、时间戳和重开策略。
5. 对齐更新参数、相机、影子和逐对象结果契约，完善部署与板端持续验证。

<a id="124-本报告的验证边界"></a>
<a id="sub-11-4"></a>

### 11.4 本报告的验证边界

6367d2c本次执行两组Release全量主机构建与CTest（无OpenCV 4/4，OpenCV＋10示例6/6），并检查7个增量提交、模型身份和文档定位。冰雪脚本runtime使正分、连续告警、异常和静态模型契约可在主机复现；产品和其它测试仍使用普通零分stub。补充完成冰雪示例6文件逐项核对及8项运行／构建回归，见四API报告第11章；源码工作区未修改。

脚本输出不是模型运算，不证明真实NPU、定位／HSV精度、多人或多卷扬现场效果。本轮未重跑安装宿主、模块打包、人员／限位独立示例构建及旧探针、人员Python工具、相机、持续性能、交叉部署、Windows、旧二进制混用或GitLab服务端发布。0836b37的安装与探针、19cfba8的日志与错误结果、b88b8bd的独立示例／配置矩阵及更早记录均保留原提交身份；被本轮修复的旧问题不作为当前缺陷。

<a id="125-核验依据与复现入口"></a>
<a id="sub-11-5"></a>

### 11.5 核验依据与复现入口

| 依据 | 复核方法 |
| --- | --- |
| 固定源码 | `git -C /home/tronlong/lyp/code/edgevision show 6367d2c:<路径>` |
| 本轮增量 | `git -C /home/tronlong/lyp/code/edgevision diff 0836b37 6367d2c` |
| 模型身份 | 6.6的文件大小与SHA-256 |
| C++构建与错误 | `6367d2c`；8.3两组配置4/4、6/6与10示例；安装、模块包及旧探针均标原提交 |
| 新版CI | 6367d2c修正上传／URL名称偏差；807fd77模拟仅为历史，当前服务端未验证 |
| 数值与策略探针 | 8.3.6的当前探针输入与结果；历史数值标明原提交 |
| 客户库调用 | 7.8.1的完整程序、8.8的CMake与运行命令 |
| Python前轮结果 | 8.4的原提交、依赖版本及测试命令 |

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

### 11.7 本轮增量核验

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

本轮无OpenCV CTest 4/4、OpenCV＋10示例全量构建及CTest 6/6通过；真实模型／板端未验证。0836b37的人员单类YOLOX、BGR左上预处理、逐路NMS及64位公开时间戳仍保留；内部32位计时截断与其它未改缺陷继续按正文记录。

<a id="sec-12"></a>

## 12. 设备与宿主异常排查

按“加载→输入→推理／解码→映射→业务状态→宿主执行”逐段定位。下表是从已核查实现整理的排查顺序，不表示这些症状全部做过设备复现。

| 症状 | 按顺序检查 | 详细入口 |
| --- | --- | --- |
| 程序启动即找不到so／符号 | 核对ELF架构、实际加载库、SONAME和库搜索路径；height现在依赖.so.2；公共结构变化后重编宿主，不能混用旧头与库 | 8.1、8.5、8.8、9.1 |
| 编译提示缺evs/export.h、EvsStatus或旧冰雪detect | 更新include为evs/types.h、枚举名为EvsErrorCode、冰雪调用补工况；同步头库重编。构建树仍需显式链接core | 8.8、9.1 |
| 旧构建树仍报CalibrationSet链接失败 | 核对是否已到a0aa869之后并重配；现测试直接编入实现且已通过，区别旧产物／旧配置与当前源码 | 8.3.3、8.7 |
| 冰雪成功但没有推理 | 检查is_working是否为1；合法图像会成功跳帧，context_valid不影响此判断，耗时0且保留相机号 | 5.7.1、9.6 |
| 错误调用后仍读到报警或旧框 | 人员／限位仍可能残留旧结果；冰雪已清空结果与计数。先检查返回码再消费Result | 4.4、9.5 |
| 模块包找不到CMake配置／alog.h | 模块tar不含全仓CMake包，手工指定include与lib或使用完整SDK；alog.h使用客户配套头 | 8.3.4、8.8、9.7 |
| 初始化失败或更换配置没有生效 | 先读完整模块错误码；核对模型、标定及工作目录、OpenCV开关；已初始化再次initialize会忽略新配置，更换模型／标定须释放重建 | 4.3、5.8、9.5 |
| 返回0但始终没有框 | 确认不是stub；人员当前需单类YOLOX、内部BGR／左上letterbox；检查固定0.05下限、NMS及周期。直接调用底层infer时另查未知头成功空结果 | 5.1～5.3、5.5.1 |
| 调低人员confidence仍没有更多影子框 | shadow已受0.05下限和业务NMS过滤；nms_threshold也会改变影子列表，不能仅调confidence | 5.5.1、5.8 |
| 换新版库后抽帧异常或宿主崩溃 | 同步新的int64_t时间戳公共头并重编全部调用方；内部计时仍取低32位，检查大时间差、负值和时戳回退 | 8.3.6、9.1、9.3 |
| 框在左上边缘被画大或位置不准 | 区分归一化中心框与客户像素左上框；不要重复逆映射；检查已知左上越界裁剪问题及末行列预处理边界 | 5.1、9.2 |
| 人员有框但距离／角度是-1 | 先区分shadow与display；核对适用JSON是否加载、宽高比／镜像／世界坐标、臂头zoom_ratio及投影有效性，吊钩参考还需有效工况 | 5.5.1～5.5.3 |
| 多倍率定位突变或地面坐标偏移 | 检查是否跨越最近倍率选择边界，当前不插值；确认各路／倍率各自标定，且世界点使用同一车体原点和方向 | 5.5.2、7.1 |
| 人员区内目标未报警或报警不连续 | 核对工况、任务区域与参考点、3次实际推理计数；跳过帧保持计数、静止清零，未知位置不触发区域报警；无效工况near-load分支有限制 | 5.5.3、7.4 |
| 人员目标数量或来源异常 | 默认跨路不去重；来源看两个平行数组，未配置video_channel时为空；合并ON存在重复角色同组缺陷，标量camera_channel不可代替来源数组 | 5.5.4、9.4 |
| 限位没有推理或一直Unknown | 检查图像合法性、工况、起止角度、detect_period_ms及图像时间戳；窗外／跳帧inferred=false，有框无OpenCV也只能判断未知姿态 | 5.6、7.5 |
| 限位最终状态与当前框不同 | 最终状态可来自窗口内最高检测分的明确观察；角度超窗不推理也可结窗。分开读inferred、decided、detections和switch_state | 5.6.2、7.8.3 |
| 限位未安装却不报警或过早结束 | 先看是否decided；排查confidence=0零分框、时间戳倒退、静止超时和窗口重开；Unknown不自动报警 | 5.6.1～5.6.2、9.3 |
| 冰雪比例为-1但仍有候选／报警 | 候选、业务对象与有效计量是三层；两个对象时公开比例仍为-1，任一有效超标对象可推进三帧确认；不能按比例未知跳过告警 | 5.7、9.6 |
| 冰雪不报警或报警中断 | 检查连续3个推理帧是否都有有效超标对象；动作、无目标、不可计量、失败及阈值变化清计数；OutOfRange仅用于非法热更新，已无2对象上限 | 5.7、9.5～9.6 |
| 没日志、日志丢失或耗时偏高 | 使用客户配套alog.h注册core导出的回调，避免再嵌入另一份日志归档；异步保存需复制消息，回调同步耗时计入调用 | 6.1、9.7 |
| 示例能编译但板端启动失败 | RPATH与compat链接已修复；检查compat是否被脚本删掉、RKNN及OpenCV传递依赖是否齐全，并核对工作目录、模型SHA、标定和目标ABI | 6.2、8.5、8.8 |

现场保留固定提交、宿主及库哈希、实际加载路径、模型身份、各路图像尺寸／格式／时间戳、同步工况、实际配置与标定、返回码及完整结果。先确定哪一步开始偏离预期，再修改模型、配置或业务逻辑。

<a id="sec-13"></a>

## 13. 源码定位索引

以下入口针对固定提交6367d2c；文件范围和职责见1.3。路径链接打开本地工作树，源码变化后应使用完整提交读取，不把移动后的行号当作原提交证据。

| 源码入口 | 阅读内容 | 正文位置 |
| --- | --- | --- |
| [CMakeLists.txt:32](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:32) | core编译单元、共享库与SDK／stub选择 | 8.1、8.2 |
| [CMakeLists.txt:149](/home/tronlong/lyp/code/edgevision/CMakeLists.txt:149) | CTest、限位示例、安装与CMake包导出 | 8.3、8.8 |
| [include/evs/infer_prepost.h:43](/home/tronlong/lyp/code/edgevision/include/evs/infer_prepost.h:43) | 底层图像、预处理配置与逆映射接口 | 5.1、9.2 |
| [include/evs/rknn_backend.h:22](/home/tronlong/lyp/code/edgevision/include/evs/rknn_backend.h:22) | 后端生命周期与并发约束 | 4.3、5.2 |
| [include/evs/types.h:117](/home/tronlong/lyp/code/edgevision/include/evs/types.h:117) | 模块错误码工具 | 9.5 |
| [include/evs/types.h:69](/home/tronlong/lyp/code/edgevision/include/evs/types.h:69) | 新EvsErrorCode枚举；EVS_API也已合入本头 | 9.1、9.5 |
| [modules/include/alg/alg_common.h:48](/home/tronlong/lyp/code/edgevision/modules/include/alg/alg_common.h:48) | 客户ImageData、工况及像素结果结构 | 9.2、9.3 |
| [src/preprocess.cpp:141](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:141) | CPU预处理；NV12转色另见文件起始处 | 5.1 |
| [src/preprocess.cpp:298](/home/tronlong/lyp/code/edgevision/src/preprocess.cpp:298) | 归一化框回原图 | 5.1 |
| [src/backend/rknn/rknn_backend.cpp:378](/home/tronlong/lyp/code/edgevision/src/backend/rknn/rknn_backend.cpp:378) | 通用输入设置、SDK推理及输出分流 | 5.2、5.3 |
| [src/backend/rknn/detection_rows.h:1](/home/tronlong/lyp/code/edgevision/src/backend/rknn/detection_rows.h:1) | 显式单类输出收行与形状／数值校验 | 5.3.1 |
| [src/backend/rknn/yolo_decode.h:999](/home/tronlong/lyp/code/edgevision/src/backend/rknn/yolo_decode.h:999) | 通用检测头分派 | 5.3.2 |
| [src/detection_decoder.cpp:325](/home/tronlong/lyp/code/edgevision/src/detection_decoder.cpp:325) | 行decoder工厂 | 5.4 |
| [modules/person_detection/src/person_detection.cpp:89](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:89) | 逐路业务NMS及阈值使用；影子固定下限见文件开头 | 5.5.1、5.8 |
| [modules/person_detection/include/alg/person_detection.h:59](/home/tronlong/lyp/code/edgevision/modules/person_detection/include/alg/person_detection.h:59) | 检测配置、标定／通道及结果数组 | 5.5、9.4 |
| [modules/person_detection/src/person_calibration.cpp:243](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:243) | JSON载入、对应点和单应矩阵 | 5.5.2 |
| [modules/person_detection/src/person_calibration.cpp:387](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:387) | 像素到地面坐标、局部尺度 | 5.5.2 |
| [modules/person_detection/src/person_calibration.cpp:619](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_calibration.cpp:619) | 按角色与最近倍率选择标定 | 5.5.2 |
| [modules/person_detection/src/person_detection.cpp:229](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:229) | 区域判断、连续计数与告警 | 5.5.3 |
| [modules/person_detection/src/person_detection.cpp:519](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:519) | 任务参考点和顺时针极坐标 | 5.5.2、7.1 |
| [modules/person_detection/src/person_detection.cpp:599](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:599) | 可选跨路分组与角色冲突边界 | 5.5.4 |
| [modules/person_detection/src/person_detection.cpp:971](/home/tronlong/lyp/code/edgevision/modules/person_detection/src/person_detection.cpp:971) | 多路调用、节流、展示／影子分流 | 5.5.1、7.4 |
| [modules/height_limit/include/alg/height_limit.h:44](/home/tronlong/lyp/code/edgevision/modules/height_limit/include/alg/height_limit.h:44) | 新枚举、窗口参数、inferred与decided | 5.6、9.1 |
| [modules/height_limit/src/height_limit.cpp:250](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:250) | 明确观察缓存和最终裁决 | 5.6.2、7.5 |
| [modules/height_limit/src/height_limit.cpp:335](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit.cpp:335) | 角度／周期门控、推理和窗口推进 | 5.6.2 |
| [modules/height_limit/src/height_limit_mount.cpp:22](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_mount.cpp:22) | ROI与穿孔结果适配 | 5.6.3 |
| [modules/height_limit/src/height_limit_threading.cpp:328](/home/tronlong/lyp/code/edgevision/modules/height_limit/src/height_limit_threading.cpp:328) | 穿孔线段／带状证据与分类 | 5.6.3 |
| [modules/winch_snow/src/winch_snow.cpp:152](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:152) | 卷扬候选与业务对象筛选 | 5.7.2 |
| [modules/winch_snow/src/winch_snow.cpp:215](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:215) | 图像校验、作业跳帧、连续告警及错误清空 | 4.4、5.7.1、9.6 |
| [modules/winch_snow/src/winch_snow.cpp:339](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/winch_snow.cpp:339) | 单比例与多对象告警汇总 | 5.7.3、9.6 |
| [modules/winch_snow/src/snow_measurement.cpp:110](/home/tronlong/lyp/code/edgevision/modules/winch_snow/src/snow_measurement.cpp:110) | HSV候选、逐框计量与质量门 | 5.7.3 |
| [third_party/alog/src/alog.cpp:23](/home/tronlong/lyp/code/edgevision/third_party/alog/src/alog.cpp:23) | 日志回调注册与同步转发 | 6.1、9.7 |
| [third_party/rknn_stub/stub.c:11](/home/tronlong/lyp/code/edgevision/third_party/rknn_stub/stub.c:11) | 固定零分桩输出 | 8.3.1 |
| [tests/CMakeLists.txt:45](/home/tronlong/lyp/code/edgevision/tests/CMakeLists.txt:45) | 标定测试直接编入实现与OpenCV链接 | 8.3.3 |
| [examples/height_limit/CMakeLists.txt:98](/home/tronlong/lyp/code/edgevision/examples/height_limit/CMakeLists.txt:98) | 独立RPATH与compat实际链接 | 6.2、8.3.5 |
| [examples/person_detection/CMakeLists.txt:87](/home/tronlong/lyp/code/edgevision/examples/person_detection/CMakeLists.txt:87) | 人员示例RPATH与compat链接 | 6.2 |
| [examples/height_limit/build.sh:84](/home/tronlong/lyp/code/edgevision/examples/height_limit/build.sh:84) | 构建后清理兼容库；运行库复制列表 | 6.2 |
| [examples/height_limit/build.sh:117](/home/tronlong/lyp/code/edgevision/examples/height_limit/build.sh:117) | 根models/limit_switch.rknn复制到部署目录 | 6.6 |
| [examples/person_detection/build.sh:84](/home/tronlong/lyp/code/edgevision/examples/person_detection/build.sh:84) | 人员脚本兼容库清理与后续部署 | 6.2 |
| [examples/person_detection/near_load_demo/demo_common.h:268](/home/tronlong/lyp/code/edgevision/examples/person_detection/near_load_demo/demo_common.h:268) | 人员示例YAML到Config适配 | 6.2 |
| [examples/height_limit/basic_demo/demo_common.h:169](/home/tronlong/lyp/code/edgevision/examples/height_limit/basic_demo/demo_common.h:169) | 限位示例YAML适配 | 6.2 |
| [examples/person_detection_py/code/ground_geometry.py:142](/home/tronlong/lyp/code/edgevision/examples/person_detection_py/code/ground_geometry.py:142) | Python地面几何，与C++能力边界区分 | 6.4 |
| [.gitlab-ci.yml:39](/home/tronlong/lyp/code/edgevision/.gitlab-ci.yml:39) | CI构建选项与发布流程 | 8.6 |
| [examples/winch_snow/basic_demo/main.cpp](/home/tronlong/lyp/code/edgevision/examples/winch_snow/basic_demo/main.cpp:1) | 单图／序列回放、初始化／检测／释放及结果输出；未调用updateConfig | 6.2、8.3 |
| [tests/test_winch_snow.cpp](/home/tronlong/lyp/code/edgevision/tests/test_winch_snow.cpp:1) | 隔离runtime、初始化契约、连续确认与错误重置 | 5.7、8.3 |
| [cmake/PackageModules.cmake:20](/home/tronlong/lyp/code/edgevision/cmake/PackageModules.cmake:20) | core＋单业务组件安装、架构包名及打包 | 8.3.4 |

```bash
git -C /home/tronlong/lyp/code/edgevision show 6367d2cff3de6b19141aa007ba1ef59ba74aa27e:modules/person_detection/src/person_detection.cpp
git -C /home/tronlong/lyp/code/edgevision show 6367d2cff3de6b19141aa007ba1ef59ba74aa27e:modules/height_limit/src/height_limit.cpp
git -C /home/tronlong/lyp/code/edgevision diff 0836b37 6367d2c -- CMakeLists.txt modules tests examples models
```
