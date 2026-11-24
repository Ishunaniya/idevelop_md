# 卷扬冰雪 UI 实现与板端验证

本报告合并旧设备程序核对、Qt Quick 接入方案、首版板测和 1.1 版复测。两轮板测均为 2026-10-21 的 RK3588 Ubuntu 单路相机记录，使用真实相机、当时的 RKNN 模型与配套动态库。首版和 1.1 版对应各自的安装产物和证据。查阅时可直接跳到[板端结果](#ui-evidence)、[历史复现条件](#ui-reproduction)或[验证边界](#ui-limits)。

| 阶段 | 实现及适用范围 |
| --- | --- |
| 设备旧程序 `evs_ice_ui` | Qt Quick 拉起 `evs_ice_cam`，用 stdout 传结果，用 PPM 传图像。检查范围为当时二进制、配置及调用链 |
| 独立 `winch_ice_ui` 首版 | 使用有源码的 Qt Quick 宿主、旧 `evs::winch_ice::Detector` 和同帧内存包。实测 500 次检测 |
| 独立 `winch_ice_ui` 1.1 | 补充显示口径、结束时序、相机配置重读与依赖记录。实测 1000 次检测 |
| `e3e86d9` | 后续历史统一 demo，提供 image、camera、ui 三种入口。该版本的运行范围按资料提交 `32bbca4` 的总体报告第 6.7 节查阅 |
| `aa67258` | 现行冰雪接入使用 `WinchSnowDetector`，仓库的冰雪示例入口为 `winch_snow_basic` 图片及序列回放。下文的相机、Qt 操作与构建命令属于历史独立宿主。[现行四 API](../卷扬冰雪四个对外API调用链分析_0836b37.md#section-3)、[现行示例](../卷扬冰雪四个对外API调用链分析_0836b37.md#section-11) |

## 旧设备程序及接入约束

```text
Qt Quick / QProcess → evs_ice_cam --channel 0
                     ├─ GStreamer NV12 → VisionTask::detect → stdout：比例、报警、首个框
                     └─ NV12 转 RGB → 编号 P6 PPM → Qt 定时读取并叠加
```

旧程序对相机只启动一路，通道 0 映射到 `/dev/video0`。配置表存在多条映射，但旧 UI 启动参数固定。旧选择器找不到通道时会回退，显式命中时也不检查 `enable`。任务 YAML 与采集 JSON 承担不同职责，修改其中一处不会自动切换物理相机。

旧 UI 解析 stdout 的尺寸和首个框，但未使用结果帧号与 PPM 配对。它约每 80 ms 尝试读取最近的完整 PPM，再用当前结果叠加框和文字。旧任务配置记录为 `backend: mock`、`output_format: yolov8` 和 `area_ratio: 0.3`，这次只读核对验证的是调用结构。后续真实 RKNN 证据来自独立宿主。

| 接入约束 | 独立宿主的实现 |
| --- | --- |
| 相机来源 | 按逻辑号严格选择设备并检查唯一性、存在性和启用状态。选中通道与该实例的 `camera_channel` 一致。首版实测仅通道 0 |
| 像素数据 | 从 GStreamer caps 获取实际尺寸和格式，按 `GstVideoFrame` 的 offset 和 stride 整理为自持有的紧凑 RGB。GstBuffer 解映射后仍持有可用的像素 |
| 线程 | 独立采集线程和算法线程，检测器在同一算法线程串行初始化、检测和释放。待处理帧与完成包容量各一 |
| 显示与快照 | 会话、帧序号和通道绑定原图与结果。显示和快照使用同一帧的原图、叠加图、JSON；界面缩放时同步映射框 |
| 状态 | 分开表示无目标、无效计量、API 错误和相机错误。切换通道等待旧会话停止，错误或过期结果清除旧数据 |
| 退出 | GUI 发起停止，等待采集和正在执行的同步推理返回，算法线程释放实例后结束会话 |

## 开始、检测与显示

```text
选择相机 → 协商 RGB 并整理 stride → 最新待处理帧
→ 旧 Detector 串行处理 → 同帧原图、结果、帧号及通道
→ 最新完成包 → GUI 显示或保存快照
```

采集速度高于处理速度时可覆盖待处理旧帧，GUI 交付次数与显示器实际刷新分别计量。帧序号用独立的 `uint64_t` 管理。首版的相机与初始化失败会结束会话，单帧 API 错误以错误观察交付，后续可恢复。切换通道在停止后进行，实例按新通道初始化，磁盘 YAML 保持原样。

旧版百分比是 **卷扬矩形框内经 HSV 与形态学规则筛选的候选像素占比**。当时默认 S≤80、V≥180，分母含框内背景。界面绿色表示有效估算低于阈值，红色表示达到阈值，黄色虚线与 N/A 表示计量无效，NO RESULT 表示没有目标。全局告警读取库的结果。帧内对象编号随帧变化。现行算法使用卷筒工作面计量，宿主应按现行结果字段读取比例与告警。[现行数据契约](../edgevision分析报告.md#sub-9-6)

### 1.1 修复项

| 问题 | 1.1 处理 |
| --- | --- |
| 对象编号和裸百分比容易误读 | 明示“框内冰雪估算”，提示颜色含义、分母和遮挡/反光限制。导出 JSON 保存比例依据与对象编号口径 |
| 小窗口、无帧和停止状态 | 支持 800×480 布局，无帧禁用快照，停止中禁止重复操作；停止或出错清除图像、帧号、FPS 和阈值 |
| 修改相机配置后使用旧缓存 | 开始和切换时重读 JSON，严格校验通道、启用状态和绝对设备路径 |
| 有限帧结束丢失最后一帧 | 确认可结束后仍先交付最终完成包，并使最终快照匹配检测帧号 |
| 退出和 EOS 等待 | SIGINT、SIGTERM、SIGHUP 处理器设置停止标志，由 GUI 进入正常停止。Appsink 保留有限取帧与容量一，并设 `wait-on-eos=false` |
| 实际环境难以确认 | ready 事件记录程序版本、Qt/GStreamer 运行版本、平台与配置路径 |

<a id="ui-evidence"></a>

## 板端验证和证据

两轮均使用 RK3588 Ubuntu、Qt 5.15.3、通道 0 的真实图像及当时配套算法。1.1 还记录了 GStreamer 1.22.9 和 xcb。两轮的连续测试使用 offscreen，X11 真实窗口操作由独立探针验证。首版 500 帧测试从 `/tmp` 启动安装包，验证配套库和配置在更换工作目录后仍可加载。

| 项目 | 首版 | 1.1 |
| --- | --- | --- |
| CTest | 7/7，宿主检查 47 项通过。[首版 CTest](validation_20261021/ctest.log) | 7/7，宿主检查 53 项通过。[1.1 CTest](review_20261021/ctest.log) |
| X11 交互 | 12 项通过，覆盖启停、同帧快照、切换限制和无效设备后的恢复。[首版交互](validation_20261021/gui_probe_result.json) | 16 项通过，涵盖重读配置和结束场景。[1.1 交互](review_20261021/gui_probe_result.json) |
| 采集／检测／完成包交付 | 501／500／500，API 错误 0 | 1001／1000／1000，API 错误 0 |
| 墙钟区间 | 46.690 s，约 10.71 次处理/秒 | 86.568 s，约 11.55 次处理/秒 |
| detect 中位数／P95 | 66.522／82.258 ms | 66.654／79.948 ms |
| 连续运行原始摘要 | [500 帧结果](validation_20261021/sustained_camera_probe_summary.json) | [1000 帧结果](review_20261021/review_sustained_summary.json) |

首版用真实帧做了两个定向检查：将比例阈值临时调到 0.1，5 帧验证了库告警到界面的传递；将置信度阈值调到 0.99，5 帧验证了空目标与 NO RESULT 的显示。两组测试服务于结果传递核验。[报警探针](validation_20261021/alarm_threshold_probe_summary.json)、[无结果探针](validation_20261021/no_result_probe_summary.json)

1.1 的 10 次单帧会话中，最后一次检测、交付和快照 JSON 使用同一帧号。受控退出覆盖 SIGINT、SIGTERM、SIGHUP 及会话尚未开始时的 SIGTERM。800×480 截图含最小窗口检查。[时序和退出记录](review_20261021/runtime_review_result.json)、[窗口尺寸和恢复记录](review_20261021/compact_review_result.json)

安装包的库加载与版本追溯按以下记录核对。[首版动态库依赖](validation_20261021/installed_ldd.log)、[首版源码和二进制校验清单](validation_20261021/source_binary_manifest.sha256)、[1.1 归档校验清单](review_20261021/packages_review.sha256)

![首版真实相机窗口](validation_20261021/ui_live.png)

![首版无效设备错误状态](validation_20261021/ui_camera_error.png)

![1.1 的 800×480 窗口](review_20261021/ui_800x480.png)

截图中的室内地面大框是模型误检。按启动 10 秒后的进程 RSS 样本，首版约 104.8～149.4 MiB，1.1 约 75.6～148.4 MiB。末次样本接近资源释放阶段，适用范围为该次短时运行。请求的 25 fps、上述墙钟速率、NPU 耗时和 GUI 刷新应分别解读。

<a id="ui-reproduction"></a>

## 历史复现方式

先准备独立 Qt Quick 宿主对应的历史源码包并解压为 `source/`，再准备当时的 `winch_model.rknn` 和板端依赖。首版模型 SHA256 是 `cff5bb8245653e2fcf6eec66ae7083aa6506fad1d2e4fd89bec933a6afe7d5e8`。两个版本的安装包和依赖按各自清单核对，`e3e86d9` 统一 demo 属于后续版本。[首版文件清单](validation_20261021/source_binary_manifest.sha256)、[1.1 归档清单](review_20261021/packages_review.sha256)

下列命令在准备好源码和模型的目录执行。旧宿主的构建声明依赖 Qt ≥ 5.12、GStreamer ≥ 1.16，板端实测组合见[上节](#ui-evidence)。

```sh
cmake -S source -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DEVS_BACKEND=rknn -DEVS_WITH_OPENCV=ON -DEVS_WITH_GSTREAMER=ON \
  -DEVS_BUILD_SHARED=ON -DEVS_BUILD_ICE_UI=ON -DEVS_BUILD_LEGACY_TOOLS=OFF \
  -DRKNN_API_INCLUDE_DIR=/path/to/rknn/sdk \
  -DRKNN_API_LIB=/lib/librknnrt.so
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake --install build --prefix "$PWD/package"
cp winch_model.rknn package/share/edgevision/winch_model.rknn
```

在已登录的设备桌面启动。无人值守核验可执行有界检测并保存最后帧。

```sh
./package/bin/run_winch_ice_ui.sh --channel 0
QT_QPA_PLATFORM=offscreen ./package/bin/run_winch_ice_ui.sh \
  --channel 0 --frames 10 --snapshot-on-finish --log-json
```

相机配置和算法 YAML 位于 `package/share/edgevision/configs/`。选择其他通道前先停止会话并核对实际设备映射。首版及 1.1 的设备登录环境、原运行位置及更多测试细节按资料提交 `e585ac7` 下的 `evs_ice_ui_实现与板端验证.md` 和 `evs_ice_ui_核验与优化.md` 查阅。

<a id="ui-limits"></a>

## 验证边界与后续优化

- **精度。** 用真实卷扬、不同雪量、暗光、反光及遮挡样本分别标注卷扬位置和冰雪区域，核对定位与计量偏差。旧百分比和框色仅代表当时算法输出。
- **相机与平台。** 现有证据覆盖单路 V4L2、X11 和 offscreen。其他物理通道、Wayland、eglfs、Qt6、压缩取流和不同板卡各需复核。
- **长时间及异常恢复。** 测相机拔插和设备忙、重复启停、NPU 错误及长时间内存与温度。同步 RKNN 调用需等待返回。需要从驱动卡死恢复时由宿主评估进程级监护。
- **快照与性能。** 当时手动 PNG 编码及落盘在 GUI 线程，慢存储会影响交互。快照文件分别写入，JSON 最后写。优化保存和拷贝时继续核对同帧身份、缓冲生命周期与坐标映射。

旧二进制检查及原接入方案也可以按资料提交 `e585ac7` 查阅。源码接口、模型和板端测试结果按各自版本匹配。
