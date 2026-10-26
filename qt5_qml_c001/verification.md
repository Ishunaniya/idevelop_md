# qt5_qml_c001 核验记录

核验日期：2026-09-30（Asia/Shanghai）。源码根目录 `/home/tronlong/lyp/code/qt5_qml_c001`；分支 `feature/startup-update`；HEAD `641af2c83ffe8ee9834f6de694c9d44a2de72f81`。

## 方法与可信范围

本次做了仓库文件清点、入口和关键调用链阅读、构建/资源声明核对、配置解析、脚本语法检查、翻译 XML 检查、主应用实际交叉构建尝试，以及两个录像工具工程的配置检查和一个工具的实际交叉构建。

关键调用链涵盖：应用启动与 QML 注入、前后台摄像头、预览/编码/图像写出、检测共享内存、环视控制与显示、状态/定位/网络/录像告警、配置读写、语言、标定与矩阵、导入导出、密码、存储、Wi-Fi、背光、升级准备与启动脚本。对 legacy、备用实现和测试示例做了编译清单/接口对照；没有对全部文件逐行做正确性证明，也没有对第三方 JSON 库逐行审计。

文档采用三类证据：

- **实测**：本机命令与保留日志直接支持。
- **源码确认**：指出当前实现和接线，不能等同硬件运行结果。
- **待验证**：依赖外部进程、板端环境、完整升级包或性能测量；不补写成既成结论。

旧 `docs/` 文件只作为查找线索和历史说明。涉及时延、CPU、零拷贝、稳定性、帧率等表述均对照当前源码；未复测的数字不纳入当前实测结论。

本次没有修改项目源码、配置、翻译源或 Git 分支；没有执行设备部署、升级、恢复、重启、网络配置或进程启停；构建产物均在 `/tmp/qt5_qml_c001_init_audit.Y3eyWx`。原有 Word 未做需求一致性审查，历史精简记录称其于 2026-10-03 按用户要求删除；2026-10-26 整理时目录中实际存在一份 HMI Word 文档，现存文件与处理范围见本文末尾的目录整理记录。

## 结果一览

| 检查 | 历史结果 | 说明 / 原证据名称（附件已删除） |
| --- | --- | --- |
| 当前分支与 HEAD | 已确认 | `verification.json`（已删除） 中 git 字段 |
| 工作区 | 干净 | `git status --porcelain=v1` 输出为空 |
| 本地上游差异 | ahead=0，behind=0 | 未 fetch，仅对本地跟踪引用比较 |
| 受版本控制文件清单 | 301 个可读取文件，当时记录大小与 SHA-256 | `source_manifest.json`（已删除）；这表示清点/快照，不表示全部人工逐行审查 |
| 主 `.pro` 声明的 SOURCES | 32 个，全部存在 | `verification.json`（已删除） |
| 主 `.pro` 声明的 HEADERS | 33 个，全部存在 | 同上；文件存在不等于接口完整 |
| qrc | XML 可解析，40 项路径全部存在 | 25 项 QML、15 项图标；没有运行 QML 引擎 |
| 配置 | 8 个 JSON 均可解析 | 没有验证全部字段的业务语义或板端实际值 |
| Shell 脚本 | 21 个语法检查通过 | 按 shebang 用 `bash -n` 或 `sh -n`，没有运行脚本业务逻辑 |
| 翻译 TS | 6 个 XML 均可解析 | 不证明翻译全部完成或界面字体显示正确 |
| qmake/Qt | qmake 3.1，Qt 5.15.11 | `toolchain.log`（已删除） |
| C++ 编译器 | AArch64 Buildroot GCC 12.4.0 | 同上，编译标准参数 `-std=gnu++1z` |
| 主应用 qmake | 退出 0 | `qmake.log`（已删除） |
| 主应用 make | 退出 2，失败 | `build.log`（已删除），缺少 `gst/gst.h` include 路径 |
| 独立录像验证工具 qmake/make | 均退出 0 | `test_verify_qmake.log`（已删除）、`test_verify_build.log`（已删除） |
| 共享内存录像工具 qmake | 退出 3，失败 | `test_shm_qmake.log`（已删除），`.pro:10` 赋值语法错误 |
| 板端运行 / 录像 / 告警链路 | 未执行 | 没有目标设备会话，不能声明运行通过 |
| ASan / 泄漏 / CPU / 延迟 | 未执行 | 不沿用历史性能结论 |

源清单还显示 `.qmake.stash`、两个 `.pro.user*` 和两个 H.264 测试二进制已被 Git 跟踪；`.gitignore` 规则不会自动移除已有跟踪记录。最新提交关于忽略二进制的摘要不能泛化为“tests 中没有被跟踪的构建产物”。

## 实际构建核验

### 主应用

在临时工作目录执行（环境脚本内容已先读取）：

```bash
source /home/tronlong/RK3576/rk3576_linux6.1_release/buildroot/output/rockchip_rk3576/host/environment-setup
cd /tmp/qt5_qml_c001_init_audit.Y3eyWx
qmake /home/tronlong/lyp/code/qt5_qml_c001/qt5_qml_c001.pro
make -j2
```

qmake 成功生成 Makefile；make 在编译 `CameraProvider.cpp` 和 `camera_shm_multi.cpp` 时失败：

```text
fatal error: gst/gst.h: No such file or directory
make: *** [Makefile:880: camera_shm_multi.o] Error 1
make: *** [Makefile:876: CameraProvider.o] Error 1
```

当前 SDK 的 `sysroot/usr/include/gstreamer-1.0/gst/gst.h` 存在，编译命令却使用 `.pro` 中残留的 `/home/xp/rk3576/.../usr/include/gstreamer-1.0`。该目录在当前主机不存在。因此首个失败可归因于头文件搜索路径不匹配，不能直接写成“SDK 未安装 GStreamer”。

`.pro` 中同时存在 `/home/tronlong/RK3576/`、`/home/xp/rk3576/`、`/home/xp/android_sys/` 等绝对路径；`tests/pkg-config_wrapper.sh` 还有 `/mnt/mydisk/`。当前后面三类已检查的 sysroot 目录不存在。部分 RKNN/RGA/private Qt 路径也需要统一，但本次不修改源码或声明剩余构建问题已经解决。

本次没有继续通过临时 include 覆盖绕过此失败，因此主应用后续编译、最终链接、QML 插件、硬件运行均未证明。

### 两个录像测试工程

分别在 `test_verify/` 和 `test_shm/` 临时子目录 source 同一环境，执行对应的绝对路径 `.pro`：

```bash
qmake /home/tronlong/lyp/code/qt5_qml_c001/tests/test_h264_record_verify.pro
make -j2
```

配置和构建成功；该工具使用 pkg-config 配置 GStreamer，生成的目标为 AArch64。未执行生成程序，不能证明录像质量、帧率、时长或设备资源竞争。

```bash
qmake /home/tronlong/lyp/code/qt5_qml_c001/tests/test_h264_shm_record.pro
```

配置失败，原始错误：

```text
test_h264_shm_record.pro:10: Assignment needs exactly one word on the left hand side.
Error processing project file: .../tests/test_h264_shm_record.pro
```

相应源码行是 `SYSROOT ?= ...`。该结果由当前 qmake 实际产生，而不是凭语法印象推断。此工具未进入编译阶段；仓库自带的可执行文件存在也不能证明能从当前 `.pro` 重新构建。

两个既有 `tests/test_h264_*` 二进制经 `file` 检查均为 ARM aarch64，主机 `uname -m` 为 x86_64，本次没有尝试直接执行或使用仿真器。

## 需要修正文档陈述的差异

| 可能造成误读的说法 | 当前核验结果 | 证据位置 |
| --- | --- | --- |
| 项目统一只有 4 路摄像头 | 模板 6 路、UI 4 路、检测 4 路、拍照 IPC 4 路；能力按模块说明 | `config/camera_config.json`、`main.cpp:630/693`、`DetectionBoxShmBridge.h`、`NanoSnapshotServer.cpp:144` |
| 当前所有视频路径统一 | 前台 VideoSurfaceItem 和后台 start_camera00 两套管线、编码参数和开关接线不同 | `VideoSurfaceItem.cpp:1629/1786`、`camera_shm_multi.cpp:641/1021` |
| YOLO、环视算法完全由本项目实现 | 当前主编译路径主要集成外部程序；环视启动路径指向仓库外的设备位置 | `ProcRunner.cpp:24`、`AvmControlBridge.h`、`MainPage.qml:258` |
| 使用共享内存就是端到端零拷贝 | 图像写出有 memcpy/转换；检测框组装 QVariant | `VideoSurfaceItem.cpp:120/392/890`、`DetectionBoxShmBridge.cpp:219` |
| 检测轮询 10 ms，实际延迟小于 20 ms | 源码定时器是 1 ms；历史 `<20ms` 指标本次未测，不能沿用 | `DetectionBoxShmBridge.cpp:38`、`docs/SharedMemory方案总结.md` |
| 检测进程晚启动自动恢复 | 构造首次 initShm 失败时不启动定时器；readFromShm 的重试还需有人调用；当前 QML 未发现 refresh 调用 | `DetectionBoxShmBridge.cpp:10/135/252`、`qml/MainPage.qml` |
| CPU 绑核优化已启用并有效 | 既有文档讨论该主题；当前主源码未找到 sched_setaffinity/pthread_setaffinity_np/CPU_SET 的接线，未复测 | 对 `src/` 的符号搜索；`docs/CPU亲和性优化说明.md` 等 |
| 模板 25 fps 就等于实际录像 25 fps | 前台 flexible caps 与后台固定 caps 不同；各支路有队列/限流；实际 PTS 和帧数未测 | `camera_config.json`、`VideoSurfaceItem.cpp:1629`、`camera_shm_multi.cpp:641` |
| RGB/BGRA/MJPEG 回退都支持相同编码 | 只有 RGB 变体有 encode-tap；H.264 writer 受变体编号条件限制 | `VideoSurfaceItem.cpp:680/1718` |
| picshare 开关对后台同样生效 | 包装未转发开关，后台写图像未判断这一字段 | `camera_shm_multi.cpp:899/1021` |
| 所有配置都由通用函数查找 | 部分组件使用固定绝对路径；AppSettings、Settings、I18n 不同 | `config_paths.h`、`SettingsManager.cpp:300`、`SettingsData.cpp:15`、`I18nBridge.cpp` |
| 设置保存总会保留语言字段 | SettingsManager 重建已知 JSON 节；与 I18n 操作同一文件时可能移除 i18n 字段，待回归 | `SettingsManager.cpp:648`、`I18nBridge.cpp:61` |
| 默认 AEB 保留上次关闭状态 | 加载及入口都强制开启；当前持久写入代码不写 AEB 节 | `SettingsManager.cpp:620/673`、`main.cpp:435` |
| 通信页 Online 已验证业务服务器在线 | Online 来自外部 cellular.network_online；该对象没有自行建立业务会话 | `NetStatusPoller.cpp:192` |
| 拍照 ok 就表示文件已经保存 | 响应为 accepted，保存异步完成，需再确认文件 | `NanoSnapshotServer.cpp:165`、`camera_manager.cpp:154` |
| 翻译已打包，失败回退 qrc | QM 不在当前 checkout 或 qrc；加载函数实际返回文件系统路径 | `I18nBridge.cpp:14`、`qml.qrc`、`.gitignore` |
| 参数导入马上覆盖应用当前配置 | 导入目标是 `/userdata/etc`，应用多个配置路径另有所指，未证明自动应用 | `ParamImporter.cpp:140` |
| 参数导出总带时间戳目录 | 实际 baseOut 是 export_params，时间戳拼接已注释 | `ParamExporter.cpp:123` |
| 升级标记确认重启之后才写 | 拷贝成功立即写标记，再弹确认；取消才清理 | `Upgrader.cpp:194` |
| ZIP 搜索就意味着 ZIP 可安装 | S90 搜索 zip，但当前安装入口 tar 解压；未实测支持链路 | `deploy/S90upgrade_boot`、`deploy/install.sh` |
| 完整回滚已实测 | 门禁和升级 UI 为外部组件，未完整提供或实机验证 | `deploy/S90upgrade_boot`、`deploy/S95usb_restore` |
| install_to_cameras 安装全部依赖资源 | 只复制程序/配置及可选安装入口；不覆盖外部图标、QM、算法和全部启动组件 | `deploy/install_to_cameras.sh` |

这些记录是文档准确性核验发现，不是本次已修复的软件缺陷列表。部分项属于配置/接口约定或启动时序，是否形成实际故障需要对应复现。

## 翻译检查的具体含义

| TS | message 数 | 标记 unfinished 或缺 translation 节点 |
| --- | --- | --- |
| `app_zh_CN.ts` | 172 | 3 |
| `app_en_US.ts` | 158 | 144 |
| `app_ko_KR.ts` | 151 | 86 |
| `app_ru_RU.ts` | 154 | 81 |
| `app_es_ES.ts` | 151 | 35 |
| `app_de_DE.ts` | 151 | 33 |

统计包含文件里的所有 message，未区分 obsolete/vanished 等状态，也未覆盖“有 translation 节点但文本为空”的所有情况；不能据此给出精确当前界面缺译率。英文源文在 translator 未提供翻译时可能仍能显示，不能把英文 unfinished 数直接描述为界面乱码数量。

## 尚需板端或外部资料的验证

1. 当前真实摄像头节点、物理方向、caps、驱动和 `/proc/tp2855_status` 的字段映射。
2. Wayland/Weston、Qt Quick Controls/QML 插件、GStreamer MPP/RGA 插件、图标、QM、字体在设备上的部署。
3. YOLO/AVM/状态/网络/relay/录像消费者的真实版本、生产者结构、单位、启动顺序、重启恢复及多消费者行为。
4. 前后台通道预览、picshare、编码、拍照、开关切换、退出/重启的完整回归。
5. 标定真实尺度、点序、矩阵重载及测距误差，不能仅凭公式或文件生成确认。
6. 设置与语言交互、重启持久化、密码保存失败时的真实行为；代码中的文本密码/维护密码属于当前实现，不描述为安全性已验收。
7. UI 交互、触摸、页面叠层、Wi-Fi/AP、SIM/CSQ、TF/USB、录像告警等真实整机结果。
8. 完整升级包、包内安装脚本、升级/恢复 UI、启动顺序、空间不足、超时、断电和回滚门禁。
9. CPU、RSS、内存泄漏、端到端时延、实际 fps/码率/录像时长；需记录设备、条件和测量方法。

## 设备排查与流程图补充核验（2026-10-02）

本轮补充基于同一 HEAD 的源码复核与先前已交付证据，未重新执行原来的交叉构建。主文档新增 15 类故障入口、现场命令、逐段定位、判断证据及回归要求。当时交付为三份 Markdown、原有 Word 和 evidence；后续精简情况见 2026-10-03 记录，当前文件分工见“复核与交付文件”。

| 复核事实 | 排查影响 | 源码依据 |
| --- | --- | --- |
| 检测桥首次 initShm 成功才启动定时器 | 不能从 readFromShm 内有重试推出首次失败后会自动恢复 | `src/DetectionBoxShmBridge.cpp:36,135` |
| AVM enabled 同值直接返回；类中未见持续重拉定时器 | enabled 不证明外部进程仍运行 | `src/AvmControlBridge.cpp:105` |
| CalShmItem 复用已映射对象并保留缓存 | 对象重建/旧缓存需单独检查 | `src/cal_shm_item.h:99,105` |
| 前台启动后设置 bus flushing | 缺少运行时 bus error 不证明采集/编码健康 | `src/VideoSurfaceItem.cpp:628` |
| variant 0 才有 encode-tap；预览分支约 40/100 ms 限流 | 预览、编码和关闭预览后的供帧不可混为同一结果 | `src/VideoSurfaceItem.cpp:224,297,680,1629` |
| 拍照返回 accepted 后由工作线程保存 | 必须再查文件及 JPEG 内容 | `src/NanoSnapshotServer.cpp:166,177` |
| shmat 后判断空指针，与 Linux 失败值不同 | 是失败检查问题；现场触发仍需返回值/地址/栈证明 | `src/VideoSurfaceItem.cpp:654`、`src/camera_shm_multi.cpp:606` |
| 设置与语言共用配置文件但保存策略不同 | 需交叉验证操作顺序和字段覆盖 | `src/SettingsManager.cpp:645`、`src/I18nBridge.cpp:63` |
| RSS A/B 的两项环境变量未在 src/qml 找到消费处 | 脚本组名不证明模块实际禁用 | `scripts/run_rss_ab.sh`、源码检索 |
| S201_wifi 使用 S101_wifi 日志前缀 | 检索需同时考虑实际输出路径 | `deploy/S201_wifi:18,71` |
| S90 无升级标记时清理暂存包 | 重启前保留证据，外部安装/门禁还需另验 | `deploy/S90upgrade_boot:47` 起 |

命令说明对照 [GStreamer](https://gstreamer.freedesktop.org/documentation/tutorials/basic/debugging-tools.html)、[Linux /proc](https://docs.kernel.org/filesystems/proc.html)、[shmat](https://man7.org/linux/man-pages/man2/shmat.2.html)、[GDB](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Backtrace.html)、[Qt 5](https://doc.qt.io/qt-5/debug.html) 官方/维护方文档。目标 BusyBox、插件和权限仍以设备为准。

当时完成了源码清单哈希比对、链接/行号范围、章节锚点、shell 语法和图像完整性检查，图像也经过实际渲染及人工查看。原结构化结果、布局检查和生成脚本现已删除，本文保留历史核验结论。

本次未连接板端、执行应用诊断命令、GDB/ASan、拍照/网络消息、升级/恢复或回归。静态发现与设备根因明确分开，不能用文档检查通过替代实机通过。先前 `/tmp` 构建目录可能已清理，原始日志及源码哈希清单现也已删除；以后需要重新核验时应从源码重新执行相关检查。

## 精简记录（2026-10-03）

按当时记录及用户明确要求，删除归档目录及其原 Word、日志、脚本、JSON、整理前文档副本。记录中的精简后交付为三份 Markdown 和六个 PNG/SVG 流程图文件；图片内容和路径在该轮保持不变，失效的附件引用已清理。此段保留历史处理说明，当前目录状态以 2026-10-26 整理记录为准。

本文件保留历次检查的结论与限制，原始附件已不再提供；下表中的旧证据名称只说明历史来源。

## 复核与交付文件

- `AGENTS.md`：项目位置、用途、Git、技术名词、构建与开发指引。
- [source-overview.md](source-overview.md)：架构、模块、视频/共享内存/通信、配置、标定、升级、测试与术语详解，包含完整 D01～D15 故障排查。
- 本文件 `verification.md`：方法、历史命令结果、差异与未验证边界。
- [references/tpad-hmi-design.docx](references/tpad-hmi-design.docx)：HMI 设计参考资料，未做需求一致性审查。
- [diagrams/](diagrams/)：三张流程图，各保留 PNG 与 SVG。

文档来源中的行号对应此次 HEAD，后续源码变更可能移动。更新文档时先确认 HEAD/分支，再按函数名复查；源码快照哈希一致只表示内容未变，不能替代重新运行动态验证。

## 流程图格式更新（2026-10-13）

主报告 `项目源码说明.md` 中的模块边界、前台视频链路和设备故障排查三张图已改为 Mermaid 代码块，并移除原 PNG 嵌入和 SVG 放大链接。`evidence/diagrams/` 下六个 PNG/SVG 文件未修改，作为静态副本保留。对目录内三个 Markdown 的引用进行了检查；本次仅更新主报告、`AGENTS.md` 和本核验记录，没有修改其他目录。

## 目录整理（2026-10-26）

按用户确认的方案统一使用英文路径，常用 Markdown 保留在根目录，设计参考资料放入 `references/`，流程图静态副本放入 `diagrams/`。路径映射如下；历史记录中的旧名称仅表示当时路径。

| 原路径 | 当前路径 |
| --- | --- |
| `项目源码说明.md` | `source-overview.md` |
| `核验记录.md` | `verification.md` |
| `Tpad主界面HMI设计说明书.docx` | `references/tpad-hmi-design.docx` |
| `evidence/diagrams/01_module_boundaries.png` / `.svg` | `diagrams/01-module-boundaries.png` / `.svg` |
| `evidence/diagrams/02_video_paths.png` / `.svg` | `diagrams/02-video-paths.png` / `.svg` |
| `evidence/diagrams/03_fault_triage.png` / `.svg` | `diagrams/03-fault-triage.png` / `.svg` |

整理前实际发现 `Tpad主界面HMI设计说明书.docx`，本次将其保留并移入参考资料目录；未核对它与历史删除记录中 Word 的内容关系，也未审查其需求与源码的一致性。

本次仅调整路径、文档链接、阅读导航和目录现状说明，主文档未拆分，既有源码分析、三张 Mermaid 图和 D01～D15 故障排查内容保留。未重新执行构建或设备功能验证。

整理检查通过：10 个交付文件的相对路径均为英文；Word 与六个图像文件的 SHA-256 与整理前一致；主文档除导航、链接和目录路径说明外保持原文，三张 Mermaid 图及 15 个故障排查小节完整保留；三个 Markdown 中 130 个本地链接与锚点均可解析，其中 22 个为相对文件或目录链接。未重新核验外部网站链接。
