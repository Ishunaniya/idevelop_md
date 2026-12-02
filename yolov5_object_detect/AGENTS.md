# yolov5_object_detect 项目说明

## 仓库与文档位置

- 功能源码位于 `/home/tronlong/lyp/code/yolov5_object_detect/`。本目录 `/home/tronlong/lyp/perCode/idevelop_md/yolov5_object_detect/` 用于维护分析文档。核验源码时使用 `git -C /home/tronlong/lyp/code/yolov5_object_detect …`，构建目录与临时验证产物另行指定。
- 本次核验基线为 `feature/multi_process_acc_boxdet_yolov5_zhuangzaiji` 分支的 `e9c7957bba33d92e428a88c7f54937ba9e621223`。切换分支或提交后，从入口、编译宏和实际调用点复核变更。
- 程序用于 RK3576 摄像头行人检测。它从共享内存读图，使用 RKNN 推理，向界面写检测框，经本机 nanomsg 发布 AEB 和 BSD 事件，并在 AEB 触发时尝试输出 GPIO 高电平。
- 按任务查阅 [数据通路](yolov5_object_detect_源码全面分析.md#21-数据通路)、[配置优先级](yolov5_object_detect_源码全面分析.md#七配置优先级及边界)、[故障定位](yolov5_object_detect_源码全面分析.md#十故障定位)或 [验证记录](yolov5_object_detect_源码全面分析.md#十一验证记录与待测边界)。分析文档给出了对应函数和基线行号。

## 主链路和维护入口

| 涉及范围 | 先查 | 联查 |
| --- | --- | --- |
| 启动、参数、通道调度 | `main.cc` 的 `main()` | 无通道参数时每轮串行处理至多两路，后视存在且有其他路时优先后视。单路参数为 0 前、1 右、2 后、3 左。第二个可选位置参数选择 `letterbox` 或 `resize`，默认前者。 |
| 输入帧和后视 ROI | `main.cc` 的 `PicMetaV2`、`fetch_bgr_from_named_picshare()`、后视 ROI 宏 | 主链路读 `/picshare0` 到 `/picshare3` 的 BGR 像素和 32 字节尾部元数据。联查 Qt 生产端的通道、实际帧尺寸和像素布局。ROI 后处理坐标要加回原图偏移。 |
| 模型和推理 | `main.cc` 的模型宏、`load_yolo_net()`、推理循环 | 当前四路共用 `yolov5s-640-640_rk3576.rknn` 的一个 context。换模型时一起核对输入格式、输出数量、布局、量化参数、后处理与标签文件。单输出 YOLOv5 宏会改变全局后处理，但后视文件仍是默认三头模型。 |
| 预处理和后处理 | `preprocess.*`、`postprocess.*`、`yolov11_postprocess.*` | 默认用 OpenCV 做 BGR→RGB 和 letterbox。选择 `resize` 时尺寸变化走 RGA。YOLOv5 依赖工作目录的 `coco_80_labels_list.txt`，默认检测分数阈值 0.25、NMS 0.45。行人过滤另读 `conf_yolo.json`。 |
| 标定和距离 | `main.cc` 的 `map_ground_point()`、`payload_add_cam_bbox()`、`homography_loader.cpp` | 输入框底边中点按实际帧尺寸缩放到 1280×720 后映射。选框比较有符号世界坐标 Y。检测框 `mappedY` 为厘米，AEB `distance` 为世界 Y 的米值。两个路径取中点的舍入细节不同。 |
| UI 框输出 | `detection_shm.h`、`detection_shm_writer.*`、`box_smoother.*` | `/detection_boxes` 有四路，每路最多 64 框。已核验目标 ABI 为 6496 字节。改字段、顺序或序列号协议时联查 Qt 的 `DetectionBoxShmBridge`。所有实例共用同名对象，启动时会清空全部通道。 |
| AEB、BSD 和硬件输出 | `main.cc` 的 `CamHit`、双 mask、配置解析和轮询尾部 | AEB 前后向判定、BSD 一级距离报警共用每轮 `hits`。启用 AEB 并触发时尝试拉高 GPIO 123。本机 `NN_PUB` 连接 `tcp://127.0.0.1:19225`，主题 `/skes/event`，线格式由 `pub_json.cpp` 的 `buildFrame()` 定义。 |
| 辅助模块和旧方案 | `camera_grab.*`、`grab_api.*`、`stitcher.*`、`shm_preview.h`、`parallel_detection.h` | SysV YUYV 抓拍、拼接和标定预览属于辅助接口。当前 `main()` 走 POSIX BGR，`ParallelDetectionProcessor` 只有声明。 |

## 运行配置

- `/root/cameras/conf_yolo.json` 优先于当前工作目录的同名文件，启动时取首个可打开文件。缺失或无效值用 0.55，仓库样例为 0.45。
- 当前普通 CMake 构建由源码兜底启用 `/userdata/matrix_<ch>_1280x720.txt`，加载失败用 `homography_loader.cpp` 初始化的逐路默认 H。CMake 缓存中的 `LOAD_HOMOGRAPHY_FROM_USERDATA=OFF` 此时仅表示未传宏。
- 默认合并模式的 AEB/BSD 生效调用点读取 `/tmp/ui_config.json`。AEB 取顶层 `aebEnabled`，缺字段时尝试 `aeb.enabled`，缓存按秒粒度 mtime 识别更新。BSD 总开关取 `pedestrian.bsdEnabled`，当前逐路门限实现有跨通道缓存和缺字段问题。使用编译期逐路 AEB 分支时，联查它的使能条件和报文字段。
- 前后视 AEB mask 在启动时加载，前视采用 `front_mask_l1/l2`，后视采用 `aeb_rear_mask_l1/l2`，后缀和旧文件回退顺序见分析文档。`/userdata/calibration_<ch>.json` 属于另一套多边形掩码，主循环只构造这份掩码。
- `yolo_mon_cfg` 每秒检查 `/root/cameras/settings.json`，解析失败或结构缺失时可能重写该文件。当前主循环没有使用 `show_boxes` 或 `merge_boxes` 作输出条件。

## 构建与核验

- `CMakeLists.txt` 生成 C++17 可执行文件 `yolov5_object_detect`。核对目标交叉工具链、脚本硬编码的 `RKNPU_PATH` 和 `SYSROOT`、RKNN、RGA、OpenCV、DRM、nanomsg 与 pthread。OpenCV 配置和实际链接的 videoio 要一起查。
- 当前检出缺少源码引用的 `yolo_log.h`，也缺少安装要用的 `model/car.jpg`、标签和默认 YOLOv5 模型。确认真实依赖来源后再判断可交付状态。临时副本用替代日志头通过的交叉链接，仅证明该次隔离构建结果。
- 核查变体支持、告警边界或共享内存异常时，用验证记录区分交叉语法检查、主机复现和板端待测项。设备上的相机、真实 RKNN 输出、进程间读写与控制信号需要板端取证。
- 维护行为结论时，注明源码提交、命中的分支或宏、源码证据、运行验证条件和观察结果。仓库中的多线程方案、旧 AEB 欧几里得距离说明和共享内存大小示例需要按当前代码复核。
- 排查时先定位输入帧、模型初始化、框共享内存、事件接收或硬件输出中的哪一层有异常。GPIO 写入来自实际触发分支，板端联调需要核对接线、控制器接收与安全测试条件。
