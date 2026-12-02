# yolov5_object_detect 源码全链路分析

这是一个运行在 RK3576 上的车载摄像头行人检测进程。它从 Qt 一侧取得 BGR 图像，通过 RKNN 推理，向 Qt 回写检测框，同时向本机消息链路发布 AEB（自动紧急制动）和 BSD（盲区检测）事件。GPIO 123 的写入条件可从源码确认，车辆信号映射和制动效果需要结合实际部署核验。源码入口见 [main.cc](/home/tronlong/lyp/code/yolov5_object_detect/main.cc:2627)，构建目标见 [CMakeLists.txt](/home/tronlong/lyp/code/yolov5_object_detect/CMakeLists.txt:52)。

## 阅读导航

| 想了解 | 从这里读 |
| --- | --- |
| 进程做什么，通道怎样运行 | [数据通路](#21-数据通路) → [启动、调度和退出](#三启动调度和退出) |
| 怎样从一帧图像得到检测框和距离 | [图像输入、模型与后处理](#四图像输入模型与后处理) → [标定、框数据和共享内存](#五标定框数据和共享内存) |
| 哪些条件会发告警，报文是什么样 | [事件、掩码和 GPIO](#六事件掩码和-gpio) → [配置优先级及边界](#七配置优先级及边界) |
| 怎样构建或排查设备问题 | [构建、安装与部署资料](#八构建安装与部署资料) → [故障定位](#十故障定位) |
| 历史说明哪些仍适用，结论怎样验证 | [原有资料复核](#九原有资料复核) → [验证记录与待测边界](#十一验证记录与待测边界) |

## 一、项目范围与核验基线

| 项目 | 核验记录 |
| --- | --- |
| 功能源码 | `/home/tronlong/lyp/code/yolov5_object_detect/` |
| 分支与提交 | `feature/multi_process_acc_boxdet_yolov5_zhuangzaiji`，`e9c7957bba33d92e428a88c7f54937ba9e621223`，读取时工作树干净 |
| 文档位置 | `/home/tronlong/lyp/perCode/idevelop_md/yolov5_object_detect/`，可从 [AGENTS.md](AGENTS.md) 查维护入口 |
| 代码范围 | 223 个受 Git 跟踪的文件，其中 177 个在内置 `spdlog/` 中，其余 46 个为项目文件及随附的 cJSON、文档和资产等。逐项核对顶层 CMake 的 14 个编译单元、辅助接口、配置、资产和既有 Markdown 中的主张。第三方组件按本项目调用与构建边界核验。 |
| 接口对照 | 同机 `qt5_qml_c001` 的 `feature/startup-update`（`641af2c`）及 `skes` 的 `main_ui`（`73661c3`）。仅对照下文列出的生产端和读取端。 |
| 证据范围 | 文中路径及行号以对应的本机源码提交为准。分析覆盖当前应用源码及其接口，包含默认和备选分支。主机和交叉环境的验证范围见[第十一节](#十一验证记录与待测边界)。 |

## 二、源码与组件职责

### 2.1 数据通路

```mermaid
flowchart TD
    Qt["Qt 摄像头应用"] --> Pic["/picshare0…3 · BGR 与帧尾元数据"]
    Pic --> Input["串行轮询 · 后视 ROI · RGB/缩放"]
    Input --> Infer["RKNN 推理 · 模型后处理 · 行人过滤"]
    Infer --> Map["框回原图 · 单应性映射"]
    Map --> Smooth["每通道框匹配和预测"]
    Smooth --> DetShm["/detection_boxes"]
    DetShm --> View["Qt 检测框桥接"]
    Map --> Hit["每通道保留 Y 最小框 · 前后向 mask"]
    Hit --> Event["本轮 AEB/BSD 状态和报文"]
    Event --> Relay["本机 nanomsg · 19225 · /skes/event"]
    Event --> GPIO["AEB 触发分支 · GPIO 123"]
```

### 2.2 源码速查

| 路径 | 内容与当前运行关系 |
| --- | --- |
| `main.cc` | 入口、参数、模型选择、图像共享内存输入、按通道调度、推理、行人过滤、坐标映射、告警组包及引脚输出。 |
| `preprocess.cc/.h` | 主链路调用 OpenCV letterbox 或 RGA resize。 |
| `postprocess.cc/.h` | YOLOv5 三头 INT8 和单已解码输出两条后处理路径、标签、NMS 及框坐标回映射。 |
| `yolov11_postprocess.cpp/.h` | YOLOv11 九路 FP16 张量解码。编入可执行文件，由模型宏决定是否调用。 |
| `homography_loader.cpp/.h` | 初始化四路 H 矩阵，从标定文本逐路覆盖。 |
| `det_box.h`、`box_smoother.cpp/.h` | 进程内检测框和按通道进行的框匹配、预测。 |
| `detection_shm.h`、`detection_shm_writer.cpp/.h` | POSIX 检测框共享内存 ABI、初始化、变更判断和序列号更新。 |
| `pub_json.cpp/.hpp` | nanomsg 发布 socket、二进制封装。另外提供主题明文前缀和循环发送函数。 |
| `camera_grab.cpp/.h`、`grab_api.cpp/.h` | SysV YUYV/UYVY 抓拍辅助链。主程序仍检查设备映射及推算 key，主推理的读帧经 `/picshareN`。 |
| `camera_shm_stream.h` | 声明帧、摄像头和输出配置，以及推流、旋转、编码等接口。本仓库构建清单中无这些声明的实现。 |
| `shm_preview.h`、`shm_writer.cpp` | 标定预览的 BGRA 共享内存写端辅助接口。已编入目标，主入口无调用。 |
| `stitcher.cpp/.h` | 读取 `/stitchsrcN`、布局拼接、写 `/stitchview` 的可选类。已编入目标，主入口无实例或启动调用。 |
| `GpioDo.cpp/.h` | 编入目标的 GPIO 95/94 双路 DO 实现，`GpioDo::setAlarm(bsdTriggered)` 调用在注释中。实际 AEB 使用 `main.cc` 的 GPIO 123 实现。 |
| `parallel_detection.h` | 并行处理类接口声明。当前目标无配套实现单元，主入口没有包含或创建该类。 |
| `cJSON.c/.h`、`spdlog/` | 随仓库提供的 JSON 和日志第三方代码。前者直接编译，后者在顶层 CMake 中只加入包含目录，头文件版本为 1.17.0。 |
| `CMakeLists.txt`、`conf_yolo.json`、`yolo11.rknn` | 构建规则、行人分数样例和已跟踪的备选模型文件。默认模型与标签等资产另有部署依赖。 |
| `create_mask.py` | 离线生成灰度 AEB mask 的脚本，支持四点多边形和 PNG/JPEG 输出，默认 1280×720，导入 Pillow、NumPy。 |
| `CMakeLists_修改示例.txt`、`main_cc_integration_example.patch` 和既有 Markdown | 集成示例和历史说明。真实编译单元以顶层 `CMakeLists.txt:52–67` 为准。 |

## 三、启动、调度和退出

### 3.1 启动和命令行

```text
yolov5_object_detect [channel] [letterbox|resize] [out_path]
```

- **通道。** 无参数时自动扫描。显式指定时，`atoi` 的结果须在 0～3，纯非数字文本会当作 0，带数字前缀的字符串也可能通过。
- **缩放。** 第二个位置参数只能跟在通道后，默认 `letterbox`。帧与模型大小不同才会检查该参数。
- **输出路径。** 第三个位置参数读入 `out_path`，之后没有使用。旧 `print_usage()` 所列宽、高、重试和 `--uyvy` 属于辅助抓拍遗留用法。依据为 `main.cc:483–485,2724–2784,3162–3180`。

1. **日志和 CPU 亲和性。** 入口先调用 `yolo_log_init()`，命名主线程为 `yolo_main`，然后尝试设 CPU 亲和性。默认 CPU 4，`YOLO_CPU_CORE` 用 `atoi` 解析并检查在线 CPU 数量，设置失败只记录告警。调用针对 `getpid()` 对应的主线程，且日志初始化在前。其他线程的实际亲和性需看各 TID，日志中的核型和频率文字无法验证板端运行频率。依据为 `main.cc:108–124,2599–2667`。
2. **运行资源。** 程序先初始化标定、启动配置监控线程 `yolo_mon_cfg`、核对设备名和 key，再加载模型及张量属性。随后初始化检测框写入器和平滑器，加载行人阈值及前后向 mask，建立 PUB socket。依据为 `main.cc:2751–2874,2905–3015`。
3. **初始化失败。** 模型加载和 SDK 版本查询失败时会直接返回。监控线程此时仍可 join，析构会触发 `std::terminate`。检测框写入器初始化失败只记日志，PUB socket 返回 `-1` 后程序也继续。依据为 `main.cc:2760–2761,2794–2820,2849–2856,3013–3015`、`pub_json.cpp:37–49`。

### 3.2 通道选择和单轮行为

| 运行条件 | 本轮处理 |
| --- | --- |
| 显式指定单路 | 直接尝试该路。 |
| 自动扫描，四个对象均不可打开 | 休眠 20 ms，跳过本轮及事件发布。 |
| 自动扫描，只有一路可打开 | 处理该路。 |
| 自动扫描，多路含后视 | 先处理后视 2，再轮转选一路其他通道。 |
| 自动扫描，多路且无后视 | 依轮转顺序选两路。 |

自动模式每轮先试开 `/picshare0…3`，随后才检查对象内容和帧号。候选通道取帧失败时只跳过该路，轮末仍会根据空 `hits` 尝试发布。此情况包括显式指定一路而对象不存在，也包括自动扫描发现对象但实际无有效帧。依据为 `main.cc:3018–3086,3554–3719`。

取帧到推理、框更新、事件发送均在主线程串行执行。每轮新建 `hits`，默认最多汇集本轮两路各一个框。相邻轮次处理的通道可变，`normal` 仅描述本轮逻辑，无法单凭报文判定未处理通道已没有目标。仓库没有为四路各建推理线程或设置 NPU core mask 的主链路。依据为 `main.cc:2794–2845,3018–3079,3394–3427,3554–3721`。

| 通道 | 方位 | POSIX 图像对象 | 设备映射和辅助 SysV key | 报文 camera.id |
| --- | --- | --- | --- | --- |
| 0 | 前 | `/picshare0` | `/dev/video2`、`0x8002` | 1 |
| 1 | 右 | `/picshare1` | `/dev/video3`、`0x8003` | 2 |
| 2 | 后 | `/picshare2` | `/dev/video11`、`0x800B` | 3 |
| 3 | 左 | `/picshare3` | `/dev/video12`、`0x800C` | 4 |

映射表还定义索引 4、5 对应 `/dev/video13`、`/dev/video14`，供辅助接口使用。依据为 `camera_grab.cpp:15–63`、`main.cc:1452–1469,1682–1686,2724–2734`。

### 3.3 退出和资源释放

主循环为 `do … while (true)`，未注册会令循环结束的信号处理。末尾写有释放标签、停止并 join 监控线程、销毁 context、释放模型数据、关闭检测共享内存的代码，循环本身没有自然抵达这段清理的分支。发布 socket 也无主路径显式关闭。依据为 `main.cc:3721–3745`。

## 四、图像输入、模型与后处理

### 4.1 图像输入协议

- 布局为连续 `rows * cols * 3` 字节的 BGR 像素，紧随其后是 `PicMetaV2`。尾部依次为 `uint64_t frame_seq`、三个 `int32_t`（rows、cols、type）、`uint32_t pad`、`uint64_t data_bytes`，目标布局 32 字节。读端要求 `CV_8UC3`、宽高在 1～4096，期望像素字节数、声明字节数、实际对象长度三者相符。依据为 `main.cc:298–306,413–441`。
- 每路检测读缓存以对象全名为 key。读端只读 mmap，遇到 inode 替换、文件尺寸变化或超过约 500 ms 未取得新帧，按条件重新映射。缺帧或重复序号按最多 50 次、等待 1 ms 的配置轮询，实际耗时还包含系统调用和调度。只比较 `frame_seq` 是否等于上次成功值，`nth=1` 表示接受通过检查的所有序号，但读的是单槽最新帧，生产快于消费时可跳帧。超时重置 `last_seq` 后，内容一直停在原序号的对象也有机会再次被读取。依据为 `main.cc:317–449,2868–2872,3082–3086`。
- 拷贝前连续读两次尾部，像素读完再比较一次尾部。Qt 的两类生产函数都是先写像素再复制尾部，覆盖像素期间尾部仍可能与上一帧相同。由此可知当前比较机制只能发现一部分并发更新，完整帧的一致性仍需观察写端协议。Qt 对照位于 `src/VideoSurfaceItem.cpp:36–42,145–159,1012–1015` 和 `src/camera_shm_multi.cpp:383–389,456–470,893–900`。
- `PICSHARE_REAR_FULLRES` 已定义，代码以 1280×720 打印后视期望尺寸。实际解包、ROI 和坐标映射按元数据中的宽高执行，尺寸不同只出现诊断日志。它在本仓库中使用 `defined(...)` 判断，设为数值 0 仍走已定义分支。依据为 `main.cc:2575–2586,3103–3128,1332–1343`。

### 4.2 模型选择和张量契约

模型以文件名从进程工作目录读取。`load_yolo_net()` 通过 RKNN 查询 I/O 数量、张量类型、FMT、量化参数及尺寸。`use_yolo_net()` 切换模型时复制 context 和属性，并设置首个输入的字节数。提交给 RKNN 的输入固定为单个 UINT8 NHWC，`pass_through=0`。默认模型两路变量共用 context 和模型缓冲，`rear_net.data` 置空用于区分释放所有权。依据为 `main.cc:151–281,2686–2713,2794–2845`。

| 编译路径 | 前/右/左模型文件 | 后视模型文件 | 后处理契约 |
| --- | --- | --- | --- |
| 当前默认 `USE_YOLOV5` | `yolov5s-640-640_rk3576.rknn` | 同文件，同 context | 3 个原始 INT8 输出，stride 8、16、32，按已激活值、anchor、每头 zp/scale 解码。 |
| `USE_YOLOV5_R6` 或 `USE_YOLOV5_960` | `aeb_yolo_r6_rk3576.rknn` 或 `yolov5s_960_rk3576.rknn` | 固定默认 YOLOv5 文件，独立 context | 全局 `USE_YOLOV5_DECODED` 令取输出请求 float，走单已解码输出，支持去除前导 1 后的 `N×85` 或 `85×N`。 |
| `USE_YOLOV5_R6_INT8` 或 `USE_YOLOV5_960_INT8` | `last_r6ep19_rk3576.rknn` 或 `yolov5s_960_heads_rk3576.rknn` | 固定默认 YOLOv5 文件，独立 context | 都走三头解码，640/960 的网格按模型尺寸计算，量化、布局和 anchor 匹配需要用实际模型核验。 |
| 解除文件内的 `USE_YOLOV5` 定义，走 `USE_YOLO11` | `yolo11.rknn` | 同文件，同 context | 固定 80×80、40×40、20×20 三组网格，各有回归、分类、objectness 输出，合计 9 个 FP16 缓冲。DFL 16 bin、分类只读 class 0、与 objectness 相乘。 |

四个 YOLOv5 变体宏互斥。文件内无条件定义 `USE_YOLOV5`，单独添加 `-DUSE_YOLO11` 会命中冲突检查。单输出变体的后视还有两处独立问题。它以默认三头模型进入全局单输出分支，而该分支要求输出数为 1。更早在填充 descriptors 时，`outputs` 仍是按前侧模型的输出数初始化的一次性 vector，切到输出数更大的后视时可能越界。选择了单个后视通道也会先加载前侧模型，再按命名差异加载后视模型。依据为 `main.cc:2555–2573,2670–2702,2794–2828,3006–3011,3074–3078,3191–3251`、`postprocess.cc:273–321`、`yolov11_postprocess.cpp:112–190`。

张量属性查询成功后，主程序在三头分支对输入输出数量不匹配只打印告警，仍继续推理。输入数组固定只有一项，属性数组只存最多九项。后处理按编译分支直接索引三个或九个输出，INT8 路径还按实际输出数逐项取量化属性。切换或替换模型时，张量数量和布局不满足契约可导致数组或缓冲访问越界，且该风险独立于后视模型切换。依据为 `main.cc:203–281,2823–2847,3185–3225,3248–3265`。

### 4.3 从原图到检测结果

ROI 是送入模型的图像区域。Letterbox 是等比缩放后补边，NMS 是通过框的重叠关系抑制重复候选。调用顺序可按以下六个步骤跟读。

1. 每路读到 BGR 后，后视以 1280×720 为参考缩放并裁剪 `(x=98, y=205, w=1076, h=496)`，与帧边界求交，宽高至少为 2 时生效。其他路用全帧。鱼眼纠正函数及 `/root/cameras/avm_app/yaml/{front,right,back,left}.yaml` 路径仍存在，主循环留着“暂关”标注，实际未 remap。依据为 `main.cc:515–582,2588–2596,3088–3128`。
2. 预处理先做 BGR→RGB，前后分别复用颜色转换缓冲。默认 letterbox 保持比例后居中补 (128,128,128)，记录左右上下 padding 与等比 scale。直缩放选项在尺寸变化时用 RGA，64 字节对齐缓冲加 import/wrap/check/resize，再拷回 OpenCV Mat。此路径可失败并跳过该路。代码中的 NV12 DMA-BUF letterbox 辅助函数无主循环调用。依据为 `main.cc:1401–1438,3130–3183`、`preprocess.cc:22–147`。
3. `rknn_inputs_set()`、`rknn_run()`、`rknn_outputs_get()` 依序调用，同步获取结果。主路径未检查 `rknn_inputs_set` 返回值，后两步失败跳过当前通道。`rknn_outputs_release` 在取输出失败及成功走完当前通道时调用。依据为 `main.cc:3185–3207,3543–3544`。
4. YOLOv5 后处理按 80 类从候选中选最大类别，使用 objectness 和类别概率相乘为最终分数，按分数排序并调用 NMS。三头实现的初筛分别比较量化 objectness 和类别概率；单输出实现另外检查乘积阈值并要求宽高大于 1。两个 YOLOv5 分支把 NMS 后的结果限制在前 64 个保留框，再由主循环判断标签和行人分数。YOLOv11 解 FP16、计算 DFL、做 NMS 后返回 class 0 框。默认框阈值 0.25、NMS 0.45，行人阈值另行叠加。依据为 `postprocess.h:7–12`、`postprocess.cc:204–259,336–420,423–514`、`yolov11_postprocess.cpp:139–226`、`main.cc:3280–3356`。
5. 后处理先撤销 padding、缩放，主循环再加回 ROI 左上角。YOLOv11 有明确的 ROI 原图边界裁切。YOLOv5 按模型宽高裁过后除 scale，当前无统一的 ROI 尺寸二次裁切，主循环只拒绝退化框。YOLOv5 标签匹配忽略大小写，接受 `person` 或 `people`，不会去除行末空白。依据为 `postprocess.cc:37–71,397–418,490–505`、`yolov11_postprocess.cpp:198–221`、`main.cc:491–508,3284–3344`。
6. 两个 YOLOv5 实现共用 `nms()`。`classIds` 仍按原候选顺序，而外层逻辑用排序位置 `i` 检查 `classIds[i]`，内层沿用同一索引，彼此重叠的不同类会互相抑制。主机已复现高分 bicycle 抑制重叠的 person。YOLOv5 标签读取的失败被 `loadLabelName()` 的固定成功返回掩盖，三头分支生成有效候选时会把空标签传给 `strncpy`，已用 UBSan 复现。解码分支对缺条目写 `unknown`。依据为 `postprocess.cc:74–102,114–146,261–270,409–416,497–505`。

**缩放边界。** 输入共享内存校验接受 4096×1，因为宽高均在允许范围内。将这种图送入 640×640 的 letterbox 时，按比例缩放后的高度会舍入为 0。主机 OpenCV 4.6.0 在第一个 `cv::resize` 抛出异常，后面的尺寸补救分支尚未执行，主循环也未捕获该异常。该结果来自合成输入，未观察到实际摄像头产生这种分辨率。依据为 `main.cc:423–431,3165–3174`、`preprocess.cc:22–34`。

### 4.4 辅助图像接口

- `cg_read_yuyv_frame()` 另有 SysV 环形缓冲读取逻辑，通过设备号映射 key、`shmget/shmat`、进程共享 `pthread_mutex_t` 使用 100 个槽。每槽是 16 字节 packed `FrameHeader` 和像素数据。它消费读指针并递减计数，空队列返回 `-2`，尺寸错则丢当前槽并返回 `-3`。`grab_one_image()` 将 YUYV/UYVY 转 BGR，默认 BMP 编码，可回退 PPM，尝试保存 `/tmp/cam<ch>_<时间>.<扩展名>` 并返回内存图像。依据为 `camera_grab.h:14–53`、`camera_grab.cpp:80–221`、`grab_api.cpp:44–153`。
- `Stitcher` 自带启动/停止线程接口，支持 2×2、横排和竖排，默认 1920×1080、保持比例，逐路取帧后用本批最大帧序号写输出对象，默认 `/stitchview`。预览 writer 使用调用者给定的对象名，内部以 `0xC01A11C5` 头、BGRA 像素和奇偶 seq 发布，与 BGR 帧尾协议和检测框 ABI 各自独立。依据为 `stitcher.h:42–70,106–138`、`stitcher.cpp:379–468`、`shm_preview.h:6–56`、`shm_writer.cpp:10–66`。
- 拼接输入用独立实现读取 `/stitchsrcN`。它核对对象长度与尾部声明，并直接按尾部宽高构造 Mat，缺少主检测读端的像素长度对照、复制前后尾部复核和 inode 重建检测。排查拼接热启时应检查该模块自己的映射状态。拼接写函数直接拷贝 Mat 数据，调用链自产出完整图像，外部调用传入非连续 Mat 时不能沿用这一前提。依据为 `stitcher.cpp:44–129,135–185,418–451`。
- 2×2 拼接可以用背景填空格。横排和竖排的公开函数把格数至少设为 1，却按该格数读取输入向量，直接传空向量时访问 `imgs[0]`，已用主机边界断言复现。内部的 `composeAndPublish()` 有“全部为空即返回”的防线，因此当前类内调用链不会把空向量传入这两个函数。依据为 `stitcher.cpp:235–322,408–434`。

## 五、标定、框数据和共享内存

### 5.1 标定坐标和三处距离

`map_ground_point()` 先将原图像素 `(x,y)` 乘以 `(1280 / 图宽, 720 / 图高)`。四路分别选前、右、后、左 H，将 `H × [u,v,1]ᵀ` 做透视除法。分母绝对值小于 `1e-9` 返回 NaN。标定常量和加载器使用厘米作为世界坐标单位，设备文件的单位仍须与其生产端对应。依据为 `main.cc:1245–1293,1317–1343`、`homography_loader.cpp:78–105`。

Qt 对照版本从 `/userdata/calibration_<ch>_1280x720.json` 读取点对，至少需要四组，使用 OpenCV RANSAC 求 H，再将 3×3 矩阵保存到 `/userdata/matrix_<ch>_1280x720.txt`。这是 YOLO 启动时读取的文件。保存界面探针更新和 YOLO 重启是不同操作，保存本身不会让已经运行的 YOLO 重新加载。YOLO 读取失败会保持相应通道的默认值，读取成功也只说明取得九个数字，例如全零矩阵仍会被接收。依据为 Qt `qml/CalibrationPage.qml:58–97,733–762,1038`、`src/HomographyHelper.cpp:34–69`、`src/homography_calib.cpp:33–85,105–130`，以及 `main.cc:2751–2757`、`homography_loader.cpp:21–46,78–105`。

| 用途 | 点、单位及实际处理 |
| --- | --- |
| UI 框 `DetBox.mapped_y` → `DetectionBox.mappedY` | 取框底边中点映射后的 Y，单位 cm。YOLOv5 的中点 x 存为 `int`，YOLOv11 用浮点中点。此处会保留非正值，也没有 `isfinite` 过滤。平滑器调整框坐标时保留此距离。 |
| 每路选框与 BSD | 在合格行人框中比较有符号 `pt.y`，仅当更小才替换候选，所以同值沿用先遇到的框，负值可以入选，NaN 比较不会选中。BSD 用所选框的 `h.wy / 100`，按米作一级阈值判断。 |
| AEB 代表点 `detected_position` | 根据原始候选框重新映射，默认浮点底边中点。世界 X、Y 除以 100 转成 m，`distance=wy`，角度为 `atan2(wy, wx) × 180 / π`。四角分别映射，任一点的 X 或 Y 非有限时，该点返回 `(0,0)`。报文像素代表点用 `lround`，浮点字段由输出流保留两位小数。 |

YOLOv5 UI 距离与 AEB 距离共享 H 及世界 Y 定义，同时存在中点取整、框平滑和报文精度差异。AEB 在写共享内存的平滑步骤之前收集候选。源码局部变量虽名为 `euclidean_dist`，其赋值是 `pt.y`，AEB 也是直接取 Y。Qt 对照版本的 `qml/MainPage.qml` 对“最近”距离使用正值判定并在显示米时换算，UI 和事件的候选条件因此也有差异。依据为 `main.cc:1562–1577,1641–1721,3273–3356,3394–3427,3485–3497,3574–3584`、`box_smoother.cpp:120–153`、Qt `qml/MainPage.qml:651,756–768,1054–1056,1082`。

### 5.2 框匹配与可见性

- `BoxSmoother(0.3, 0.6, 180, 40, 0.3, 2, true)` 以通道分缓存。当前使用 IoU 至少 0.3 的贪心一对一匹配，180 px 的中心距离参数只用于另一个匹配模式。新框原样返回，匹配框根据最近两个原始中心估计位移，速度上限 40 px/处理帧，当前中心加上约 `0.3 × 0.6` 倍的限速位移，再还原框坐标。尺寸沿用当前框的宽高，输出整数坐标，分数和 `mapped_y` 保留当前值。没有目标时主循环清除该通道的平滑缓存。依据为 `main.cc:2858–2866,3485–3497`、`box_smoother.cpp:36–153,157–282`。
- 每条历史只保留配置数量的最近框，但容器没有清除未匹配历史。新历史追加到末尾，`last_frame` 则每轮按当前检测顺序覆盖，下一轮又把两个数组用同一个索引关联。持续有框且候选次序或数量变化时，这可能让历史索引与上一帧框错位，历史条目也可累积。依据为 `box_smoother.cpp:182–208,221–276`。
- 主机样例以首帧 A、B 两个框起始，第二帧互换返回顺序，第三帧只保留 B。B 每处理帧右移 5 px，第三帧原框左边为 120，平滑输出为 127，符合误用 A 历史导致位移被限到 40 px 后再乘 0.18 的路径。此结果验证历史错配可以实际影响输出，受影响频率需用现场数据判断。
- 有框时更新共享内存并刷新本地时刻。由有到无时，需成功处理一帧且距上次有框达到 100 ms，才尝试发布空框。掉流、推理失败或从轮询集合消失会在到达这段逻辑前跳过，旧框可能保留。初始化后从未检出目标的通道仍可保留头部尺寸 0。依据为 `main.cc:3082–3086,3185–3207,3497–3544`、`detection_shm_writer.cpp:66–81`。

### 5.3 检测框共享内存 ABI

ABI 在这里指写端与读端必须一致的二进制布局，包括字段类型、大小和偏移。两端用 `seq` 的奇偶值和读前读后比较来识别写入过程。

| 元素 | 已核对的布局或行为 |
| --- | --- |
| 对象 | POSIX `/detection_boxes`，Linux 上可检查 `/dev/shm/detection_boxes`。writer 同时使用 `O_CREAT` 和 `O_RDWR`，创建权限参数 0666，实际权限还受 umask 等限制。 |
| 总头 | `magic=0xDE7EC710`，小端前四字节 `10 c7 7e de`。版本 1，随后两个保留 `uint32_t`。通道数组从偏移 16 开始。 |
| 每通道 | `atomic<uint32_t> seq`、`has`、`width`、`height`、`boxCount`。框数组从通道内偏移 20 开始。64 个框后跟 64 字节 padding，结构体没有 `alignas(64)`。 |
| 单框 | 24 字节，4 个 `int32_t` 坐标加 `float conf`、`float mappedY`。传入过多框时只写前 64 个，减少框数时实际清零未用尾部。 |
| 尺寸 | x86_64 GCC 13.3 主机检查和 RK3576 AArch64 GCC 12.4 交叉静态断言一致。每路 1620 字节，四路加总头为 6496 字节，`atomic<uint32_t>` 的 `is_always_lock_free` 为 true。 |
| 更新 | writer 写奇数 seq、屏障、数据、屏障、偶数 seq。尺寸、状态和框没有变化时跳过写入，分数与 `mapped_y` 的差值容忍量为 0.01。seq 表示实际写入变更，无法充当帧心跳。结构中没有帧序号、时间戳或生产者 PID。 |

每个 writer 初始化都会清零全部通道，使用位置参数指定单路的实例仍打开同一个共享内存对象。多个进程同时使用当前目标，启动清理已足以相互影响，更新协议也未实现同一通道的多写者协作。writer 的 `close()` 解除映射和关闭 fd，对象没有由本实现 unlink。初始化失败时的“只写文件”日志与主循环不符，`/tmp/has_peopleN` 没有实际写入。依据为 `detection_shm.h:11–42`、`detection_shm_writer.cpp:35–232`、`main.cc:2763–2770,2849–2856,3000–3004,3512–3539`。

Qt 对照版本的 `DetectionBoxShmBridge.h` 字段与 writer 一致。它以只读方式打开，检查最小长度和 magic，构造成功后启用 1 ms 定时读取，前后各取一次 seq，忽略奇数、未变化或读过程中变化的 seq。构造时打开失败不会在该分支启动定时器，`setCurrentChannel()` 触发的读取仍可重试初始化。因此先有共享内存再启动界面，与界面先启动，行为可能不同。依据为 Qt `src/DetectionBoxShmBridge.h:10–36`、`src/DetectionBoxShmBridge.cpp:34–48,55–102,120–186`。

## 六、事件、掩码和 GPIO

### 6.1 AEB 与 BSD 的本轮状态

1. **候选框。** 每通道只有 Y 最小的原始行人框进入下一步。前/后视对其做 AEB 双 mask 判定，左右路直接以 level 2 加入。前/后视某一帧的最小 Y 框落在双 mask 外时，代码不会再尝试该帧的次小 Y 框。筛选后的 `hits` 同时用于 AEB 和 BSD，因此前/后视 mask 会间接影响两类事件，UI 框仍从原始行人列表平滑后写出。依据为 `main.cc:3273–3356,3394–3427,3485–3515,3564–3585`。
2. **掩码命中。** 图片转为灰度，期望 1080×720，已有 1280×720 的图保留原尺寸，其他尺寸用线性插值变到期望尺寸。框按参考 mask 尺寸从全帧坐标缩放后求相交。实际函数名为 `box_overlaps_black_mask`，条件是裁切后的框内至少一个像素值 **大于 127**。L1 命中优先于 L2，均无文件时放行并记 level 2，单 L1 时复制给 L2。两张 mask 尺寸不同时，框只按首个已加载 mask 的尺寸换算一次，L2 检查仍用那组坐标。依据为 `main.cc:726–772,845–959,987–1022,2937–2953,2981–2997`。
3. 默认 `AEB_SEND_MERGED=1`。全局 AEB 开启且 `hits` 有前视或后视即为 `triggered`，两个 mask 等级都可使其触发。只有左右路命中时总体是 `normal`，AEB 正常段固定列前、后占位。关闭时为 `disabled`，有命中时当前实现仍把本轮命中写入 AEB 段，目标对象里仍是 `alarm.trigger=true`。无命中且关闭时 AEB `data` 为空。触发或有命中且关闭时写入的框列表包含本轮所有通过筛选的通道，可能含侧视。依据为 `main.cc:1554–1560,1583–1606,1682–1689,3593–3632,3658–3691`。
4. BSD 遍历同一 `hits`，通道通过当前开关结果时，再比较 `wy / 100 <= lvl1`。二级和三级由 `get_alarm_level` 分类，只有一级改为 `triggered`。每份合并报文都有四路 BSD 对象，未命中或本轮未处理且启用的通道为 `normal`。总开关关闭后，整段及各路都写 `disabled`。依据为 `main.cc:1895–1932,2532–2548,3564–3595,3634–3640,3693–3700`。
5. 首次可发。之后用 `steady_clock` 对距上一次 `nn_send` 返回非负的时间限频，当前状态为 `triggered` 时至少 51 ms，`normal` 和 `disabled` 至少 101 ms。触发且获准尝试发送时，`alarm_seq` 从进程内 0 开始递增，正常/关闭为 0，发送失败也可能消耗已分配的序号。合并模式的 GPIO 检查在发送节流之前。`AEB_SEND_MERGED=0` 的逐路路径用 49 ms 节流，只有命中获准时才写 GPIO 及发送报文，路径未读 `aebEnabled`，左右通道也可直接放行。切宏前要按这一独立分支核对开关、触发方位及报文，仅切换命令行通道数不会切到它。依据为 `main.cc:3429–3483,3554–3719`。
6. 实际 GPIO 路径初次尝试 export 123、设置 direction 为 out，置本地初始化标志，再读 value；若首字符为 `0` 则写 `1`。初始化和写入有失败余地，代码没有正常状态回落到 0 的动作。辅助 `GpioDo` 对 95/94 有 10 秒保持窗口，且收到后续关闭调用才可能拉低，当前 BSD 主链路的调用已注释。依据为 `main.cc:781–834,3590–3603`、`GpioDo.cpp:14–15,61–88,140–177`。

辅助 `GpioDo::init(gpioA, gpioB)` 用传入参数导出引脚，实际写值函数始终用 95/94。传非默认值无法把报警输出切换到对应引脚，初始化拉低也仍写 95/94。GPIO 123 的主路径是独立函数，初始化标志在尝试 export 和设方向后就置位，后续触发会继续读写 value，但不会重做这两个初始化步骤。依据为 `GpioDo.cpp:14–15,32–88`、`main.cc:803–834`。

### 6.2 nanomsg 线路与字段

`openPubSocket()` 创建 `AF_SP / NN_PUB` 并 `nn_connect` 本机 `tcp://127.0.0.1:19225`。主题为 `/skes/event`（11 字节）。`buildFrame()` 先写 1 字节主题长度、主题内容，再写 4 字节小端 JSON 字节长度、JSON 正文。主路径使用长度前缀版本，`buildFramePlainPrefix()` 和 `publishLoop()` 为辅助函数。SKES 对照源码的 relay 从配置读取 SUB 地址，默认也是 19225，PUB 默认 19226。`nn_connect` 和 `nn_send` 的本地返回值不能单独证明 relay 或下游收到报文。依据为 `main.cc:3013–3014,3644–3655,3704–3715`、`pub_json.cpp:15–80`、SKES `skes-core/skes-relay/skes-relay.c:460–486`。

SKES 对照版本给 `skes_linker_init()` 传 `is_bind=true`，因此 relay 绑定订阅端与发布端。事件回调分派到 `on_msg_event()`，解析 JSON 和消息头后通过 relay 的 PUB 句柄再次发布事件。源码中的转发路径和部署设备上的实际订阅、连接及收到的数据都需要各自核对。依据为 SKES `skes-core/skes-utils/utils.c:1309–1345`、`skes-core/skes-relay/skes-relay.c:321–348,415–446,468–485`。

| JSON 层级 | 当前合并模式字段 |
| --- | --- |
| 根 | `version=""`、`id=""`、`ts` 为本轮起点的 Unix 毫秒，`action="post"`、`type="alarm"`、`data=[AEB, BSD]`。 |
| AEB 段 | `source="aeb"`、`alarm_seq`、`alarm_ts_ms` 为毫秒、内层 `ts` 为秒、`code=0`、`desc=""`、`status`、`data`。 |
| AEB 命中项 | `alarm.trigger` 与 `alarm.level`，`camera.id`、`camera.position`（`front/right_side/rear/left_side`），`bounding_boxes[0].points` 按左上、右上、左下、右下给像素及世界坐标，`detected_position` 含 `angle`、`distance`、`origin_coords` 与 `coords`。两组代表点坐标在当前实现中相同。 |
| AEB 正常占位 | 前、后相机的 `camera` 和 `alarm.trigger=false`，不含框。 |
| BSD 段 | `source="bsd"`、`ts` 为秒、`code=0`、`desc=""`、`status`、`schema="bsd_quad_v2"`、`quad_layout=true` 和四个 `data` 项。每项 `camera` 有 `id/status/position`，方位用 `front/right/rear/left`。 |

依据为 `main.cc:1452–1469,1612–1721,1849–1945,3021–3026,3616–3646`。

逐路 AEB 报文只有一段 `source="aeb"`，其中 `status` 固定序列化为字面值 `"normal,triggered,disabled"`，目标项仍写 `alarm.trigger=true`。这三个状态名以逗号连接成一个 JSON 字符串，与单个 `"triggered"` 等值比较会失败。主机用右视候选生成并解析该 JSON，确认实际字段。依据为 `main.cc:1735–1843,3465–3474`。

## 七、配置优先级及边界

| 配置 | 实际读取与生效时机 |
| --- | --- |
| `/root/cameras/conf_yolo.json`、工作目录 `conf_yolo.json` | 启动时按顺序读取。首个可打开文件决定结果，内容无效或字段缺失不会继续找下一个。数值要求 `0 < person_min_conf <= 1`，其他情况回退 0.55。已提交样例 0.45。 |
| `/userdata/matrix_<ch>_1280x720.txt` | 当前普通构建启动读一次。每文件按行优先读取前 9 个 double，失败保留该路已初始化的矩阵。加载器不检查矩阵可逆性、单位和后续多余字段。两个编译分支各有自己的默认矩阵，前视相同，右/后/左的常量不同。 |
| `/userdata/calibration_<ch>.json` | 每通道首次成功取帧或尺寸变化时构造多边形 mask。接受 `imgW/imgH` 或 `image.width/height` 与 `points[].px/py`，跳过 `inserted=false`，可用最大点坐标推定尺度。缺文件、解析失败或少于 3 点时生成全白图。当前 `g_regionMask` 只存储，`REGION_MIN_OVERLAP` 只定义，均无候选过滤使用点。 |
| 前向 AEB mask | `front_mask_l1` 与 `front_mask_l2` 各自按 `/userdata`、`/usrdata` 搜索，目录内扩展名依序 `.png/.jpg/.jpeg`。L1 失败才查同样次序的旧名 `front_mask`。 |
| 后向 AEB mask | `aeb_rear_mask_l1`、`aeb_rear_mask_l2` 只在 `/userdata` 顺序查三种扩展名。L1 失败查旧名 `aeb_rear_mask`，先 `/userdata` 后 `/usrdata`。两路图片都只在启动读取。 |
| `/tmp/ui_config.json` 的 AEB | 先看根 `aebEnabled`，字段不存在才查 `aeb.enabled`。接受布尔、数字和约定字符串（`true/1/yes/on`、`false/0/no/off`，忽略大小写）。约每 1000 ms 检查 `st_mtime`，内容失败用缓存，首次默认开。 |
| `/tmp/ui_config.json` 的 BSD 总开关 | 当前每次组包走 `read_bsd_enabled()`，读 `pedestrian.bsdEnabled`。缺失/打不开/解析失败默认开，数字非 0 为真，字符串只认四个真值之一，未识别字符串为假。 |
| `/tmp/ui_config.json` 的 BSD 距离 | 主路径调用带 `cam_index` 的重载，从 `pedestrian.ranges.chN.lvl1/lvl2/lvl3` 读 `valuedouble`，约 1000 ms 检查 `st_mtime`，内部只有一个缓存，初值 5/7/10 m。旧两输出重载的 `effective`、旧门限或文件回退行为不能套到当前调用链。 |
| `/root/cameras/settings.json` | 监控线程先 sleep 再每秒读 `settings.show_boxes/merge_boxes`，缺文件、无效 JSON 或缺 `settings` 对象时尝试重写默认结构。初始 true/false，接受数字 0/非 0 和字符串（`"1"` 为真）。字段不完整时仅做 replace，第三方实现对不存在键不插入。当前检测输出不消费这两个标志。 |

定位依据为 `main.cc:593–712,1029–1194,1201–1236,1895–1902,1981–2053,2100–2278,2281–2526,2905–2998,3090–3099,3571–3595`、`homography_loader.cpp:21–46,78–105`、`cJSON.c:681`。

BSD 运行配置的具体后果如下。

- 一份配置改变后，第一次走逐路重载会只读取此次调用的 `chN`。通常由本轮第一个被处理的命中决定，无命中时也可能由四路状态填充的首路开始。随后其他通道读到同一组缓存门限。这个重载不读取文件中的逐路启用位。重解析成功时，它把缓存的 `enabled` 设为 true，并返回 true，但没有写入输出参数 `*out_enabled`。该输出保留调用处的初值，触发计算为 true，四路状态填充为 false。Qt 的配置产出含四路阈值与启用字段，YOLO 主链路只消费上述字段和路径。依据为 `main.cc:1895–1902,2281–2412,3567–3575` 及 Qt `src/SettingsManager.cpp:177–218`。
- JSON 能解析但缺 `pedestrian` 时，逐路重载把空节点传给自带 cJSON 的 `cJSON_GetObjectItem()`，在 `object->child` 处解引用，已在 UBSan 复现。缺 `ranges` 或通道对象存在但缺其中一级字段时，部分调用的局部 `lvl1/lvl2/lvl3` 尚未初始化，成功重解析末尾却读这些值进缓存。两种失败条件应按实际配置完整性区分。依据为 `main.cc:2361–2409,3567–3573`、`cJSON.c:655`。
- 配置监控和主循环都使用自带 cJSON。该实现的 `cJSON_ParseWithOpts` 无条件重置进程全局错误指针 `ep`，不同线程同时解析时存在共享状态竞争。逐路 BSD 解析分支还有一次 `cJSON_Print(pedestrian)` 的返回缓冲未释放，解析频次与实际内存增长需看运行现场。依据为 `main.cc:1188–1194,2361–2365,3571–3595`、`cJSON.c:27–29,315–331`。

**同秒配置更新。** Qt 对照版本直接打开并截断 `/tmp/ui_config.json` 再写入。YOLO 的 AEB 和逐路 BSD 缓存比较秒粒度的 `st_mtime`，在读取解析之前即记录该值。同一秒内写入新配置，或一次解析失败后同秒补写完整 JSON，都可能继续用缓存。BSD 总开关另走不缓存的独立读取，读取失败默认启用，所以同一份文件在更新过程中，各字段可能按不同版本或默认值判断。主机用显式设定秒/纳秒时间戳的样例复现了 AEB 旧值保留与 BSD 总开关直接读到新值。依据为 `main.cc:1981–2007,2303–2353,2444–2496` 及 Qt `src/SettingsManager.cpp:229–249`。

## 八、构建、安装与部署资料

- 顶层 CMake 生成单个 C++17 目标。路径通过普通 `set()` 硬编码到 `/home/xp/rk3576/rk3576_linux6.1_release` 下的 `external/rknpu2` 和 Buildroot AArch64 sysroot。在另一个开发机上，仅传同名 `-D` 缓存变量会被该处普通变量覆盖。依赖有 `librknnrt.so`、`librga.so`、`OpenCV_LIBS`、单列的 `opencv_videoio`、DRM、nanomsg、pthread。必须联查 FindOpenCV 命中结果、编译头文件、链接项及板端动态依赖。依据为 `CMakeLists.txt:1–50,69–77`。
- `LOAD_HOMOGRAPHY_FROM_USERDATA` 缓存默认 OFF，这个分支省略预处理宏，`main.cc` 在未定义时设置为 1。ON 也明确传 1。只有有效宏值 0 才选用 `main.cc` 的内置分支。`PERSON_DIST_USE_TOP` 会传 1 或 0，目前业务源码无宏调用点，框脚点仍在主循环中取底边。依据为 `CMakeLists.txt:79–91`、`main.cc:1201–1236,2751–2757,3298–3305,3334–3344`。
- 安装规则在源码下设 `install/yolov5_object_detect` 为默认前缀，将可执行文件、`model/car.jpg`、`model/coco_80_labels_list.txt`、`model/rknn_models/yolov5s-640-640_rk3576.rknn` 和 `conf_yolo.json` 安装到前缀根。当前 `model/` 未出现且被 `.gitignore` 忽略，安装样例图也没有进入部署主推理。只有 9,832,329 字节的 `yolo11.rknn` 在 Git 中，安装规则没有它。启动前应核对可执行文件实际工作目录与模型、标签的相对路径。依据为 `CMakeLists.txt:14–16,93–102`、`.gitignore:1–2`、`main.cc:180–200,2686–2713`、`postprocess.cc:27`。
- 当前 Git 里缺少多个源码单元包含的 `yolo_log.h`，顶层编译列表也没有日志初始化的实现单元，`yolo_log_init()` 实际内容无法从该检出核验。提交说明提到异步、终端及文件日志，现有证据只确认 spdlog 宏调用和包含路径。日志等级、sink、文件目录、格式和轮转策略应从实际交付的日志实现核对。依据为 `main.cc:19,2627–2631`、`CMakeLists.txt:49–67` 和提交 `e9c7957`。
- 当前源码仓库未提供项目级 CTest 或板端测试入口，也未提供本进程的服务脚本。内置 `spdlog/tests/` 属于第三方库。Qt 对照版本的标定页相关重启入口 `ProcRunner::restartYoloObjectDetect()` 从 `/root/cameras` 选择首个可执行候选并以该目录作为 cwd、无参数启动，能对照相对文件路径和默认运行模式。实际设备的后台拉起策略仍应查看部署配置。依据为 `CMakeLists.txt` 与 Qt `src/ProcRunner.cpp:24–68`。

## 九、原有资料复核

| 原有资料 | 适用范围和当前结论 |
| --- | --- |
| `代码框架分析.md`、`架构概览.md` | 可用来定位模块。运行入口、模型、帧协议、发布与硬件输出按本次基线复查。主路径是 POSIX BGR、默认 YOLOv5、检测框共享内存，单轮至多两路。 |
| `多线程并行处理方案.md`、`parallel_detection_impl.md`、`多线程实现总结.md`、`parallel_detection.h` | 描述每路独立 context 和 `std::async` 等设想。当前 `main.cc:2794–2845,3018–3086` 实际是串行轮询，默认共用一个 context，历史文档的推理加速倍数缺少当前版本实测依据。 |
| `检测框与AEB距离分析.md` | 框共享内存为世界 Y 厘米的描述与当前吻合。AEB 的欧几里得公式及相关场景推导对应旧说明，当前报文取世界 Y 米值。 |
| `验证共享内存.md` | 仍可从对象名及提交版本查入口。大小按 ABI 试验为 6496，检查字节用 `10 c7 7e de`，判断是否活跃需结合输入及实际变更，旧说明中“约 4KB”与单独检查文件存在均不足。 |
| `main_cc_修改说明.md`、`main_cc_integration_example.patch`、`CMakeLists_修改示例.txt` | 当作集成历史参照。当前源码已编入检测 writer、平滑器，行号、缺省行为和失败分支以本次 Git 基线为准。 |

## 十、故障定位

| 现象 | 先核对的证据 |
| --- | --- |
| 启动即退出、日志只见模型加载 | 查实际 cwd、执行参数、模型文件、SDK 日志与编译宏。模型初始化错误返回发生在监控线程启动后，要结合退出状态和主线程栈核对 `std::terminate`。 |
| 后视无框或掉帧拖累其他路 | 查 `/dev/shm/picshare2` 是否可开、对象 inode 和大小、生产端序号与 BGR 布局。后视是优先级调度，每次不合格帧可能走重试，查看 `[rear-roi]` 和 `[AEB-TIME]` 日志。日志里的间隔包含相邻路和等待时间，不能当作 RKNN 单次延迟。 |
| 有帧、无检测框 | 查模型输出数量、形状、类型、量化参数、工作目录标签、置信度、后视裁切和坐标回映射。区分检测失败、没有有效行人、writer 未初始化和 UI 没有重新映射。 |
| 数据区有旧框但画面停止 | 检查是否已成功处理到无目标帧，是否满足 100 ms 清框条件，是否存在多个实例，Qt 是否映射到了同一对象和序号空间。仅看到 seq 不变无法区分无变化、掉流或写端退出。 |
| UI 距离和 AEB 距离有差异 | 记录原图宽高、ROI、原始框和 UI 平滑框、H 的来源、脚点取整、显示端正值过滤与单位。将同一原始框的世界 Y 从厘米换算成米后与报文核对。 |
| BSD 通道状态或阈值不符 | 拿同一次 `/tmp/ui_config.json` 的实际内容及 mtime，按本轮第一个读取的通道和缓存逻辑复核，不单凭配置文件写了四套值下结论。 |
| AEB 触发与掩码判断不符 | 核对前后通道号、启动实际加载的文件、L1/L2 尺寸、最小 Y 框是否被过滤以及 `aebEnabled`。记录整个报文的段状态与对象级 `alarm.trigger`，两者在 `disabled` 分支可能不同。 |
| 有本地报警日志但设备无动作 | 按图像、命中、组包、发送、relay/订阅、引脚和外部控制器逐段取证。观察实际配置的 endpoint、接收的长度字段、事件序号、GPIO 123 电平，再核对硬件接收和控制结果。 |

现场读证据可使用下列命令，`pid` 取实际进程 ID。

```sh
ps -eo pid,comm,args | rg 'yolo_main|yolov5_object_detect'
readlink "/proc/${pid}/cwd"
tr '\0' ' ' < "/proc/${pid}/cmdline"
rg '^(Name|Cpus_allowed_list):' /proc/"${pid}"/task/*/status
stat -c '%n inode=%i size=%s mtime=%y' /dev/shm/picshare{0,1,2,3} /dev/shm/detection_boxes
xxd -l 16 /dev/shm/detection_boxes
ss -ltnp '( sport = :19225 )'
cat /sys/class/gpio/gpio123/value
```

## 十一、验证记录与待测边界

### 11.1 源码走读

**源码和调用点。** 对照 `git ls-files`、顶层 CMake、宏分支及符号引用。用脚本提取 `add_executable()` 的 14 个编译单元，逐项回查在本文中的职责与调用说明。Graphify 在独立临时快照中做代码结构索引，排除第三方 spdlog、模型和历史文档，得到 650 节点与 1321 条边。索引仅用于定位，运行路径由宏和直接调用复核。

### 11.2 构建与安装

**原样主机构建。** x86_64、GCC 13.3、CMake 3.28.3。在原源码上用 `cmake -S . -B <临时构建目录>` 配置成功，找到主机 OpenCV 4.6.0。执行 `cmake --build <临时构建目录> --parallel 2` 时编译失败，报 `yolo_log.h` 和 `im2d.h` 缺失。

**RK3576 隔离交叉构建。** 在 `git archive` 临时副本只替换 CMake 中的 SDK 绝对前缀，使用本机 `/home/tronlong/RK3576/rk3576_linux6.1_release` 对应的 Buildroot AArch64 GCC 12.4。配置成功，找到 SDK OpenCV 3.4.5，编译仍报缺 `yolo_log.h`。再仅在临时副本补 `#include <spdlog/spdlog.h>` 和空 `yolo_log_init()` 后，默认宏成功编译、链接出 AArch64 ELF。该 ELF 的 `readelf -d` 还列出动态 `libopencv_videoio.so.409`，链接命令同时含 SDK OpenCV 3.4.5 静态库。记录这是该环境的实际链接组合，板端加载和兼容性未验证。

**备选分支交叉语法检查。** 复用上述交叉编译命令中的目标、包含路径和临时日志头，以 `-fsyntax-only` 对 `main.cc` 临时副本检查 7 种配置。默认、R6 单输出、960 单输出、R6 INT8、960 INT8、YOLOv11，以及默认模型关闭后视 ROI 并切为逐路 AEB 均返回 0。YOLOv11 样例解除源内定义，逐路样例调整源内宏。这些结果覆盖条件编译语法，各变体的模型文件、张量和运行路径仍需验证。

**H 加载宏。** 用相同交叉编译命令运行 `-dM -E`，在 CMake 缓存为 OFF 的默认条件下，预处理结果仍是 `LOAD_HOMOGRAPHY_FROM_USERDATA=1`。显式定义为 0 或 1 时，分别得到相应值。

**安装。** 对上述隔离产物运行 `cmake --install <临时构建目录> --prefix <临时安装目录>`，可执行文件先被复制，随后因 `model/car.jpg` 缺失停下。标签、默认 YOLOv5 模型独立通过仓库清单和文件存在性检查确认缺失。

交叉试验的 CMake 配置使用 `-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64` 及 Buildroot host 下 `bin/aarch64-buildroot-linux-gnu-gcc`、`bin/aarch64-buildroot-linux-gnu-g++` 的绝对路径。临时替代日志头仅用于辨别构建是否还有其他阻断，不能据此证明实际日志行为或设备部署成功。

### 11.3 接口和行为试验

**通道轮询。** 编译 `main.cc:3030–3072` 的原始轮询语句，用对象存在位掩码替代 `shm_open` 结果。无参数模式验证全部 16 种对象组合，显式单路验证 16 种对象组合与四个通道的 64 种组合，每种 6 轮。含后视且有其他路时后视优先，其他路轮转。无对象的自动模式跳过本轮，单路模式仍选择指定路。测试只覆盖通道选择。

**检测框 ABI。** 编译一个直接包含 `detection_shm.h` 和 `camera_grab.h` 的主机程序，打印尺寸与偏移。AArch64 工具链同头文件通过静态断言。结果为每框 24、每通道 1620、总 6496、通道偏移 16、框数组通道内偏移 20，辅助 `FrameHeader` 16 字节。

**图像读帧与检测框写入。** 主机编译原读帧函数片段与原 `detection_shm_writer.cpp`，将对象名及对应的 `stat` 路径导向临时目录的普通文件，以实际 `mmap` 运行。确认读端拒绝错误字节数、旧 seq 在 500 ms 超时前被拒绝、同 seq 首次遇到新 inode 或超时重开后可再次读到。写端确认 70 框截断成 64、相同数据不推进 seq、空框清零、第二个 writer 初始化会清第一份内容。用例串行执行，未模拟跨进程竞争和板端写图时序。

**BSD、AEB 和 settings 配置。** 主机临时程序编译 `main.cc` 原函数片段和原 `cJSON.c`，日志宏换为空操作，输入从临时目录读取。确认缺失 settings 键不会补齐，先查询 ch2 的 2/4/6 后立刻查询 ch0 会得到 2/4/6，BSD 总开关可读到 false，顶层 AEB 开关优先于嵌套字段。输入 `{}` 另跑逐路 BSD 取值，UBSan 在 `cJSON.c:655` 确认空指针成员访问。

**配置文件时间戳。** 在隔离文件上用 `utimensat` 保持秒部分相同、改变纳秒及 JSON 内容，逐次直接检查配置。AEB 延用同秒前的值，BSD 总开关读到新值。另模拟某秒先读到无效 JSON、随后该秒补写有效内容，AEB 在这段样例中一直延用旧值，下一次秒值改变才重读。试验控制了写入时间戳，未测设备端读写重叠的频率。

**CPU 预处理和 H 加载。** 主机链接原 `letterbox()`，验证 640×360 图到 640×640 的上下各 140 px 补边与 5→10 px 的奇数补边。4096×1 输入触发 OpenCV 异常。使用将标定路径改到临时目录的 `homography_loader.cpp` 副本，验证缺文件、截断文件保留相应默认 H，单路文件只覆盖对应通道。也确认全零矩阵和九个数字后的额外文本会被接收。RGA 硬件直缩放未在主机测试中执行。

**三条后处理路径的正常输入。** GCC 主机程序直接链接 `postprocess.cc` 和 `yolov11_postprocess.cpp`，启用 UBSan，以合成张量验证。YOLOv5 三头在 640 和 960 网格正确还原构造的单个候选。已解码的 `1×2×85` 与 `1×85×2` 得到相同分数及坐标，`1×2×84` 返回零框。YOLOv11 的 9 个 FP16 缓冲经 DFL、class 0 筛选和 NMS 后保留预期框。试验覆盖 CPU 解码及坐标恢复，模型导出的真实输出布局和量化参数仍以板端 RKNN 查询为准。

**YOLOv5 后处理。** 用原 `postprocess.cc`、临时标签和合成张量验证。单输出两个高度重叠的不同类框只剩高分 bicycle。三头模式无标签时输入一组可形成候选的 INT8 张量，UBSan 在 `postprocess.cc:505` 报 `strncpy` 收到空源指针。此结果验证后处理逻辑，不涉及 RKNN 驱动。

**掩码、标定、事件 JSON 与框平滑。** 主机编译原函数片段和原 `box_smoother.cpp`，采用 OpenCV 4.6.0、人工 mask 和单位 H。确认像素 127/128 的阈值边界、L1 优先、缺 mask 放行，确认 1080 宽 L1 加入后会使同一个原本命中的 1280 宽 L2 框失配。用单位 H 验证 640×360 到 1280×720 的缩放及 AEB 浮点脚点取值，解析合成 JSON 检查秒/毫秒、`disabled` 段含 `alarm.trigger=true` 命中项及四路 BSD 字段。用三帧框序变化复现平滑历史索引错配。用例没有连接 GPIO、相机和 relay。

**逐路 AEB 与 GPIO 文件逻辑。** 单独调用 `build_payload_single_cam_bbox()`，解析右视候选生成的 JSON，确认单 AEB 段和固定的 `"normal,triggered,disabled"` 字符串。把原 GPIO 函数的 sysfs 路径指向临时文件，验证 123 在读到 0 时被置 1，及辅助 `GpioDo` 传入 96/97 初始化后仍写 94/95，触发后立即请求关闭时仍保持高。用例验证文件读写及即时保持条件，未操作硬件引脚。

**辅助图像接口。** 主机验证 2×2、横排、竖排的格子位置与空格背景。启用 `_GLIBCXX_ASSERTIONS` 后确认横排及竖排公开函数的空向量触发越界断言。另用内存环形缓冲替代 SysV 系统调用，验证槽长度不匹配时丢帧、成功抓取 YUYV、空队列返回、转换 BGR 和 PPM 回退。标定预览用临时文件做实际 `mmap`，核对 BGRA 字节、stride、magic 和序号变化。

**消息封装和 mask 工具。** 主机调用原 `pub_json.cpp` 的 `buildFrame()`，字节级比对主题长度、主题、四字节小端载荷长度和 JSON 正文。使用系统 Pillow 加本机 NumPy 环境运行原 `create_mask.py` 至临时目录，实测 PNG 为 1280×720 的 L 模式，所测多边形内为 255、外为 0。

### 11.4 板端待验证

**板端待测。** 使用实际日志头、目标模型、标签、标定资产和板端系统，验证开机初始化、真实张量契约、摄像头热启/重建时的帧读取、四路或单路调度、Qt 更新、事件链路及硬件输出。此次未运行板端程序，无有效的 FPS、端到端延迟、测距精度、误报率和制动效果数据。

真实 RKNN 模型输出、RGA 驱动、Qt 与 YOLO 同时运行的读写一致性、SKES 下游订阅处理和实际控制器响应，需要对应的设备配置和现场记录。拼接、标定预览和离线抓拍已做接口级主机试验，板端生产者与读写进程的联合运行仍待核验。
