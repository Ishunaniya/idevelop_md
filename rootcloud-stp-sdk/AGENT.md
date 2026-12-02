# ROOTCLOUD STP SDK 工作区指南

## 工作目录与核对基线

- **源码仓库**位于 `/home/tronlong/lyp/code/rootcloud-stp-sdk`。本文中的 SDK 路径均相对该目录，源码 Git、CMake 和测试命令从这里定位。
- **会话工作区**位于 `/home/tronlong/lyp/perCode/idevelop_md/rootcloud-stp-sdk`，Git 根目录是上一级 `idevelop_md`。这里存放本文、`CODEBASE_GUIDE.md`、`repo_full_analysis.md` 和日志分析工具。两份旧文档可用于检索术语和模块，版本、行为和问题结论以目标工作树的源码、有效构建配置及复现结果为依据。
- **核对基线**为源码分支 `sany-crane`、提交 `7d3b27745064eca3bf6a9cfb81d48fc6bfdf5648`。核对时 SDK 已跟踪文件无未提交差异，另有一个未跟踪的叉车 Stub 仓库，详见下文。分支和状态用 `git -C /home/tronlong/lyp/code/rootcloud-stp-sdk status --short --branch` 重新确认。
- **指令文件名**采用本次指定的 `AGENT.md`。Codex 默认发现 `AGENTS.md`，采用单数文件名时可通过 `project_doc_fallback_filenames` 配置自动发现。参见 [Codex 项目指令指南](https://developers.openai.com/codex/guides/agents-md)。

SDK 面向 Linux 设备侧，根 `README.md` 将其定义为三一新 C 项目的 STP SDK，并包含 SCP 实现。业务代码主要使用 C，核心和适配器的多个目标设置了 C99，GoogleTest 测试使用 C++11。构建入口为根目录 `CMakeLists.txt`。源码许可和分发范围见 `LICENSE.txt`，三方库遵循各自许可。

核对以该提交的 930 个 Git 跟踪路径为清单，深度到模块、构建目标、主要运行路径、安装与联调入口。这个数量包含源码、配置、文档、历史发行包和三方压缩包。逐行代码审计和运行结果验证各有独立证据。要看单个目录的精确文件清单，在源码根目录运行 `git -c core.quotePath=false ls-files -- <目录>`。要看配置后实际生成的目标，运行 `cmake --build <构建目录> --target help`。

## 模块与入口

| 位置 | 职责与查找入口 |
| --- | --- |
| `erk-agent/` | `main.c` 是 `erk-agent` 可执行程序入口。`erk-agent.c` 处理命令行、配置、日志和版本查询。对外版本定义在 `include/erk-agent/erk-agent.h`，包元数据从该目录的 `CMakeLists.txt` 和 `make-version.sh` 生成。 |
| `erk-core/erk/` | `erk.c` 封装 libumqtt 和 libev，提供 MQTT 连接与管理、订阅发布、回调、自动重连和事件循环。`erk-instance.c` 提供实例封装。入口头文件位于 `erk-core/include/erk/`。 |
| `erk-core/stp/` | `stp.c` 实现连接、物模型、数据 Profile 的解析和查找等 STP 公共能力。`stp_cbor.c` 处理 CBOR 数据和 Schema。对应入口为 `erk-core/include/stp/stp.h`、`erk-core/include/stp/stp_cbor.h`。 |
| `erk-core/rcpv4/` | `rcpv4.c` 接入 ERK MQTT，负责协议句柄、命令路由、Profile、插件加载和报文发布。`rcpv4-task.c` 管理工作线程、队列和周期任务。类型、公开 API、插件 ABI、任务和 Topic 定义见 `erk-core/include/rcpv4/`。 |
| `erk-core/rcpv4-utils/`、`erk-core/erk-log/`、`erk-core/erk-utils/` | 公共工具，包括文件、下载、编码、摘要、INI 处理、日志和系统辅助函数。修改前从 `erk-core/include/rcpv4-utils/` 和 `erk-core/include/erk/` 找现有接口。 |
| `erk-plugins/plugins/scp-adapter/` | SCP 设备适配及 CAN/J1939、DBC、DTP 相关处理。`scp-adapter.c` 管理插件生命周期和协议分派，`can-data-link.c` 接入数据及命令通道。配置同步、Profile 同步、规则过滤、原始数据过滤和缓存、外部存储导出分别在对应 `scp-*.c`、`rule-filter/`、`rd-export/`。 |
| `erk-plugins/plugins/dtp-adapter/`、`erk-plugins/plugins/virtual-adapter/` | DTP 从 `dtp-adapter.c`、`dev-data-link.c` 进入，配合 `dtp.c` 和规则过滤模块。Virtual 从 `virtual-adapter.c` 进入，是可选构建的设备适配器。 |
| `erk-3rd-party/` | 构建依赖层。部分目录含压缩包和 `build.sh`，也有直接编译的项目。依赖入口见 `erk-3rd-party/CMakeLists.txt`，各 `*-git` 目录中的 CMake 文件和包模板决定版本、构建及链接方式。 |
| `erk-otad/` | SDK 安装、升级和进程启动脚本。`erk-daemon.sh` 管理 SDK 守护进程，`erk-otad.sh` 处理 SDK 运行与升级，`install.sh` 初始化或迁移安装布局。`app-otad.sh`、`app-daemon.sh`、`erk-stubd.sh` 管理三方应用和 Stub。 |
| `cmake/`、`docker/`、`.gitlab-ci.yml` | Linux 交叉编译配置、CI 镜像和 Runner 脚本、当前分支的 GitLab 构建流水线。 |
| `erk-core/tests/`、`erk-core/benchmark/` | 核心测试和协议联调脚本，以及独立的压缩/CBOR benchmark 子目录。核心默认构建接入 `tests/`。 |
| `tools/`、`release/` | `tools/` 有 `erk-rtty` 打包逻辑、`erk-kits`、Qt `stub_filter`、x86-64 工具和恢复出厂脚本。根工具 CMake 进入 `erk-rtty/`，其打包逻辑受 `ERK-RTTY` 控制。`release/` 存放历史预发行包和发行目录说明。 |

排查链接问题时从使用方的 `target_link_libraries()` 追到 `erk-3rd-party/`。主要依赖包括 ERK 的 libumqtt、libev 和 OpenSSL，STP 的 cJSON 和 libcbor，RCPv4 的 libcurl、SQLite、zlib、Minizip 和 erk-keyring，设备通信的 nanomsg、J1939 和 cantools。`e2fsprogs-git` 提供 libuuid，`googletest-git` 提供测试框架。链接、随包安装和目标设备上的动态库解析各有独立入口。

### 独立工具和参考资料

| 要查的对象 | 入口及有效范围 |
| --- | --- |
| erk-agent 运行日志 | 分析 CAN 接收、TCP/MQTT 连接、原始报文存储和上传、系统资源时，从会话工作区运行 `python3 erk-agent-log-analysis/scripts/parse_erk_agent_log.py <日志或目录>`。分段和判定规则见 [日志分析指南](erk-agent-log-analysis/SKILL.md)。 |
| SDK 内部命令行工具 | 默认构建的 `erk-tweaker` 源码在 `erk-3rd-party/erk-tweaker-git/`，`erk-otad/erk-otad.sh` 调用它比较 OTA 包版本。 |
| RTTY | `erk-3rd-party/erk-rtty-git/CMakeLists.txt` 定义默认参与构建的外部项目，程序入口是 `erk-3rd-party/erk-rtty-git/src/main.c`。`tools/erk-rtty/` 提供脚本、INI 和受 `ERK-RTTY` 控制的 CPack 配置。 |
| 原始报文工具 | SDK 插件的导出逻辑在 `erk-plugins/plugins/scp-adapter/rd-export/`。`stub-rdexp-flash` 提供导出结果的 LED 提示，设备侧实现见其 README 和 `led-flash.sh`。`erk-3rd-party/rd_export/rd_export.c` 是另一个已跟踪实现，其目录没有接入默认三方 CMake。 |
| 主机侧工具 | `tools/erk-kits/erk-kits.py` 和 `package.py` 对应 GUI 与 PyInstaller 打包，依赖见该目录 README。`tools/stub_filter/stub_filter.pro` 是独立的 Qt 工程。`tools/x86-64/` 含 `stress` 与另一份 `stub-linker-git`，SDK 默认构建取 `erk-3rd-party/stub-linker-git/`。 |
| 压测和维护 | `erk-core/benchmark/CMakeLists.txt` 定义 `gz_cbor_benchmark`，上层默认构建未接入该目录。独立脚本 `tools/ca-certificates.sh`、`tools/make-md5.sh`、`tools/factory-reset/factory-reset.sh` 以自身参数和脚本动作为准，执行前核对作用目录及持久数据。 |
| API 与协议原始资料 | `erk-core/doc/` 有历史 SDK 开发 PDF、插件开发流程与三方程序升级说明。Stub 和规则引擎的 nanomsg 文档分别在 `erk-3rd-party/stub-linker-git/doc/`、`erk-3rd-party/hedge-linker-git/doc/`。CAN/DBC 与设备 Profile 示例在 SCP/DTP 插件各自的 `doc/` 下，当前协议以目标头文件和编解码路径为准。 |

### 运行与数据链路

1. `erk-agent/main.c` 初始化环境，读取端点及主配置，再配置日志。程序用 `rcpv4_new()` 创建协议句柄并处理扩展命令行，然后用 `rcpv4_task_new()`、`rcpv4_task_run()` 启动工作线程。`rcpv4-task.c` 的工作线程调用 `rcpv4_run()`，后者读取 RCPv4 配置和 Profile、装载插件、初始化缓存、转发及 MQTT 连接。涉及回调或退出时同时核对 ERK 事件循环、RCPv4 工作线程和适配器线程的调用边界。
2. **上行**从适配器的输入解析和 Profile 映射追到 `device_adapter_post_*()`，再查 RCPv4 的对应数据处理、封包、发布或缓存分支。JSON 和 CBOR 的选择取决于具体报文和配置。批量及分组看 `rcpv4-grouping.c`，SQLite 缓存与重发处理从 `rcpv4-hook.c` 定位，转发看 `rcpv4-forwarder.c`。SCP 原始数据过滤、缓存和导出另有插件侧实现。
3. **下行**从 `rcpv4-topic.h`、`rcpv4.c` 的订阅、接收和路由进入相应的 `rcpv4-cmd-*.c`。需要设备侧处理的命令经 `device_adapter_t` 的 `execute_cmd` 等接口下发，回复和异步关联可查 `device_adapter_cmd_reply()`、`rcpv4-cmd-response.c`、`rcpv4-cmd-cache.c`。按实际命令走对应分支，包括配置、实时数据、文件、锁机、影子和 OTA。
4. **插件加载**由 `rcpv4_load_plugins()` 扫描运行目录的 `plugins/`，读取各子目录的 `plugin.json`，按主配置 `plugins.device.<name>.enabled` 决定是否加载，再用 `dlopen()` 和 `dlsym()` 调用导出的 `device_adapter_create`。卸载时查 `device_adapter_release`。插件的生命周期、回调、设备关联和参数归属均以 `erk-core/include/rcpv4/rcpv4-plugin.h` 及调用点为准。
5. **本地进程通信**从 SCP 的 `can-data-link.c` 或 DTP 的 `dev-data-link.c` 查实际通道配置。Stub 的 nanomsg 收发、消息包装和绑定看 `erk-3rd-party/stub-linker-git/` 的 `stub-linker.{c,h}`、`stub-msg.{c,h}`、`stub-bind.{c,h}`。规则数据交换另查 `erk-3rd-party/hedge-linker-git/`，设备侧接口可查 `erk-3rd-party/dev-linker-git/`。改 Topic、字段或数据格式时追踪双方的配置、构帧、解析和回复。
6. **OTA 和文件传输**从 `rcpv4-ota.c`、`rcpv4-ota-cache.c`、`rcpv4-ota-file-table.c` 和 `rcpv4-task.c` 追协议与任务状态，下载、上传和历史原始数据请求另见 `rcpv4-adl.c`、`rcpv4-aul.c`、`rcpv4-ahrr.c`。涉及本机安装、三方程序升级或启动时同时读 `erk-otad/` 的对应脚本。`erk-core/doc/SDK三方程序的升级和启动.txt` 提供包布局与 INI 示例，当前行为应与脚本核对。

### 配置和构建范围

- **端点与主配置。** `erk-agent/erk-agent.c` 接受 `--endpoints` 和 `--config`，默认查当前工作目录下的 `endpoints.json`、`config.json`。端点文件读取失败会中止参数处理，主配置允许缺省。`erk-agent/` 与 `erk-core/` 均有模板，默认包的这两个安装输入可追 `erk-core/CMakeLists.txt`。运行已有安装时先定位实际端点文件、凭据来源和工作目录。`ERK_ROOT` 由环境或 `init_env()` 初始化，安装入口从 `erk-otad/erk-daemon.sh` 追到版本目录。
- **Profile 与插件配置。** `erk-core/profiles/` 下有 `connection-profile.json`、`thing-profile.json`、`data-profile.json` 示例。`rcpv4_load_profiles()` 处理影子加载后，读取当前工作目录的 `schema_template.json` 和 `profiles/` 下的三个文件。生成的默认安装脚本没有这四个输入的复制规则，开发启动和部署时需核对实际提供方式。涉及 `rcpv4.profile` 配置时，另查 `rcpv4_get_profile_path()` 及 SCP 的 `scp-profile-sync.c`。解析函数在 `stp.c` 和 `stp_cbor.c`。各适配器的 `plugin.json` 描述插件和私有配置。SCP 的 `fileprocess_config_default.json`、`filestore_config_default.json` 在安装时分别重命名为 `fileprocess_config.json`、`filestore_config.json`，依据 `erk-plugins/plugins/scp-adapter/CMakeLists.txt`。
- **插件目标与打包。** 默认编译 `scp-adapter`、`dtp-adapter`，`virtual-adapter` 由 `ERK_PLUGIN_VIRTUAL_ADAPTER_ENABLED` 控制。SCP 的库和配置有安装规则，DTP 的安装规则处在 `if(0)` 内，Virtual 的 CMake 定义了库安装。实际装载还取决于配置和运行目录中的文件。见 `erk-plugins/plugins/` 下各级 `CMakeLists.txt`。
- **Stub 的范围。** `erk-plugins/plugins/scp-adapter/tools/CMakeLists.txt` 当前只接入 `stub-rdexp-flash`。`stub-simulator`、`stub-sany-crane`、`stub-rootcloud-overseas`、`stub-demo` 的接入行是注释。`stub-sany-ota`、`stub-reg`、`apps/` 也有已跟踪文件，具体构建和安装要看各目录脚本、CMake 及上层入口。
- **本地叉车 Stub。** `erk-plugins/plugins/scp-adapter/tools/stub-sany-forklift/` 是独立 Git 仓库，SDK 当前提交的默认构建未接入它。核对时该嵌套仓库在 `tpad-lock-cmd` 的 `42ec8d7e858e057756d752bd0425652083a054f0`，本地修改涉及 `nn_sock.c`、`nn_sock.h`、`stub-sany-forklift.c`。其 `CMakeLists.txt` 声明 `stub-forklift`，执行入口在 `stub-sany-forklift.c`。处理这个 Stub 时在该目录独立查看 Git 状态，并保留已有修改。
- **版本。** 本基线的 SDK TGZ 包版本为 `0.3.5.117.p2`，取自 `erk-agent/CMakeLists.txt`。组件版本单独定义，例如 ERK `0.8.1.18`、RCPv4 `0.17.13.136`、STP `0.6.6.39`，依据 `erk-core/include/` 中对应头文件的宏。更新版本时定位实际使用者，包括 CPack、头文件宏和 `make-version.sh` 生成文件。

### 持久状态和诊断入口

| 现象或改动 | 首先核对的实现和状态 |
| --- | --- |
| MQTT 掉线、重连、主备用接入地址切换 | `erk.c` 的连接与重连回调，`rcpv4.c` 的 `rcpv4_parse_mqtt_config()` 和 `rcpv4_update_multiple_access_address()`，以及 `rcpv4-cmd-shadow.c` 使用的 `etc/shadow.json`、`etc/multiple-access.json`。 |
| 工况断点续传、命令重复、配置同步重试 | 工况缓存查 `rcpv4-hook.c` 和 `mqtt-data/`。命令缓存查 `rcpv4-cmd-cache.c` 的 `erk_cmd.db`。配置同步查 `rcpv4-config-sync.c`、`rcpv4-config-sync-cache.c` 和 `etc/erk_config_sync.db`。SCP 原始数据使用独立的 `raw_data.db` 与原始报文文件。 |
| 安装布局或存储迁移 | `erk-otad/install.sh` 创建或链接 `profiles/`、`plugins/`、`tools/`、`apps/` 等目录，处理 `mqtt-data/`、下载目录和 `etc/`。`erk-agent/mappings.ini` 是存储映射样例，目标机器上的文件和链接需要现场确认。`app_info.ini` 的 `program_code` 由 `rcpv4_get_program_code()` 读取。 |
| OTA 升级失败或重启后恢复 | RCPv4 的 `rcpv4-ota-cache.c` 使用 `etc/erk_ota.db`。SDK 守护脚本读取 `ota_update`，三方应用守护脚本读取 `ota_update_app`，两处分别查任务、包校验、进度和恢复路径。安装时 `erk-otad/install.sh` 读取 `package_version` 并在存在时校验 `SHA256SUMS`。 |

## 构建、打包和 CI

### Linux 本机构建

CI 使用 Ubuntu 24.04、GCC 13、CMake 3.28 及 Make。工具清单见 `docker/ci.Dockerfile`，包含 autotools、pkg-config、flex、bison、Check 及构建脚本需要的 Perl 等。根 CMake 声明 `2.8.12`，`README.md` 记录了旧版 CMake 对 hedge-linker 的影响，给出的规避版本为 `3.21` 或更高，推荐 `3.24`。README 还记录了 tar `1.29` 及以上的打包要求。

仓库从自带的源文件和源码包构建依赖，生成的包配置经 `find_package` 解析到构建目录，部分模块使用 `export(PACKAGE)`。切换工具链或三方库开关时使用新的构建目录和独立的包注册表，检查 `CMakeCache.txt` 中的 `*_DIR:PATH` 是否指向本次构建或预期系统路径。配置阶段的版本脚本会在源码目录生成 `erk-agent/version`、`erk-otad/version` 和 `erk-otad/package_version`。要保持外部源码树只读，可用下面的临时副本验证已提交的基线。

```bash
set -euo pipefail
sdk_src=/home/tronlong/lyp/code/rootcloud-stp-sdk
sdk_verify=$(mktemp -d /tmp/rootcloud-stp-sdk.XXXXXX)
mkdir -p "$sdk_verify/src" "$sdk_verify/ci-home"
git -C "$sdk_src" archive HEAD CMakeLists.txt LICENSE.txt cmake \
  erk-3rd-party erk-core erk-agent erk-otad erk-plugins tools \
  | tar -x -C "$sdk_verify/src"
env HOME="$sdk_verify/ci-home" cmake -S "$sdk_verify/src" -B "$sdk_verify/build"
env HOME="$sdk_verify/ci-home" cmake --build "$sdk_verify/build" -j1
```

验证未提交补丁时，在副本中同步本次改动及新增或删除的文件，再重新配置和编译。需要比对 CI 时从干净构建目录重现，并按 CI 校验依赖路径。根项目设置 `Release`，部分子目录覆盖构建类型，编译参数以目标实际生成的命令为准。

| CMake 开关 | 基线默认 | 用途 |
| --- | --- | --- |
| `ERK_USE_OPENSSL_3X` | `OFF` | 默认使用仓库内的 OpenSSL 1.1.1t 源码包，开启后选择 3.0.21。 |
| `ERK_PLUGIN_VIRTUAL_ADAPTER_ENABLED` | `OFF` | 生成 Virtual 插件目标。 |
| `ERK_PACK_STATIC_LIB_ENABLED` | `OFF` | 控制相应静态库的安装与打包。 |
| `ERK_PACK_OPENSSL_LIB_ENABLED` | `ON` | 控制 SDK 包内 OpenSSL 动态库。 |
| `ERK_PACK_SQLITE3_LIB_ENABLED` | `ON` | 控制 SDK 包内 SQLite 动态库。 |
| `ERK_STRIP_FILES_ENABLED` | `OFF` | 根 CMake 的 strip 逻辑和包级 `CPACK_STRIP_FILES` 分开设置。默认生成的 CPack 配置中后者为 `TRUE`，分析调试符号时以实际产物为准。 |
| `PKG_DEB` | 未设时走 TGZ | `erk-agent/CMakeLists.txt` 仍有 DEB 分支，根 README 将 DEB 标为旧版方式。该分支生成的 CPack 配置引用 `erk-agent/CMake/debian/` 里的控制脚本，这些路径在该提交的跟踪清单中缺失。 |
| `ERK-RTTY` | 未设时跳过工具层的 RTTY 打包配置 | 可用 `-DERK-RTTY=ON` 生成该配置，独立包版本由 `tools/erk-rtty/CMakeLists.txt` 定义。 |

`ENABLE_GCOV` 在根 CMake 中添加 `pregcov` 子目录，本基线的已跟踪文件里没有该目录。覆盖率任务应先明确所需源码和构建入口。

### 交叉编译、打包和发布流程

- **交叉编译。** 已跟踪的工具链文件是 `cmake/toolchain_armv7-a.cmake` 和 `cmake/toolchain_aarch64.cmake`。先按 `cmake/README.md` 配好实际编译器、目标 sysroot 和环境，再把相应文件传给 `-DCMAKE_TOOLCHAIN_FILE`。核对工具链文件和三方构建脚本的目标架构、编译器前缀和预编译库 ABI。README 中提到的 ARMv5 是文档里的目标描述，使用前需要核实当前分支及实际工具链。
- **本机 `rootcloud_rk3576` 编译入口。** `/home/tronlong/lyp/code/install_toolchain.sh` 的函数通过 `source /home/tronlong/lyp/code/install_toolchain.sh rootcloud_rk3576` 调用，令工具链环境变量和工作目录切换保留在当前 shell。它固定使用 `/home/tronlong/lyp/code/rootcloud-stp-sdk/build` 和 RK3576 Buildroot host 工具链，检查项目目录、`cmake/toolchain_rk3576.cmake`、交叉编译器及 `aarch64-buildroot-linux-gnu` 目标，然后以 Release 配置 CMake 并切到 `build/`。函数只配置、不编译；配置成功后在当前 shell 手动运行 `make -j"$(nproc)"`。切换架构或复用构建目录前核对 `CMakeCache.txt`，必要时使用干净构建目录。按源码基线 `7d3b2774`，SDK 跟踪树只有 `toolchain_aarch64.cmake` 和 `toolchain_armv7-a.cmake`，没有该入口所需的 `toolchain_rk3576.cmake`；现有 `build/CMakeCache.txt` 也引用这个缺失路径。因此当前入口会在工具链文件检查处退出，运行前需先确认本机脚本与 SDK 分支、工具链文件及构建缓存已对齐。
- **打包。** 构建完成后可用 `cmake --build "$sdk_verify/build" --target package -j1` 生成包。默认名由包名、版本和目标处理器组成，包校验钩子见 `erk-agent/checksum.cmake`。先检查包内容、相对路径、库和配置，再按根 README 的 TGZ 布局放到 `erk-root/images/<版本目录>`。`install.sh` 会操作链接、进程和持久目录，验证安装或升级时使用隔离的安装树并检查脚本的实际分支。
- **CI。** `.gitlab-ci.yml` 在 MR、`sany-crane` 分支推送和版本 tag 等规则下触发，已关联 MR 的分支推送有去重规则。Docker Runner 使用 `ERK_RUNNER_TAG`、`ERK_CI_IMAGE`，在 `build/ci` 配置后检查依赖来源并执行串行构建。`GIT_DEPTH=1`，清理过程保留 `build/`、`.ci-home/` 供增量使用。镜像由宿主机根据 `docker/ci.Dockerfile` 维护，Runner 配置见 `docker/bootstrap-runner.sh`。当前 job 的验证范围是本机编译。
- **中断后的重试。** 在同一构建目录重试前，确认上一轮 CMake、Make 和子项目脚本已退出。若两轮日志交错或出现 `conftest` 临时文件互相覆盖，换用干净构建目录重新验证。排查三方项目时结合其 `CMakeLists.txt`、`build.sh`、构建日志和生成在 `build/erk-3rd-party/` 下的配置日志。

## 测试与联调

- **核心测试。** `erk-core/tests/CMakeLists.txt` 生成 `erk-core-tests`，`main.cc` 启动 GoogleTest。直接运行二进制，可先用 `--gtest_list_tests` 枚举。通过 `file` 检查已有构建产物的架构。本次检查时，源码树已有的 `build/erk-core/tests/erk-core-tests` 属于 AArch64 构建。核心目标没有注册到 CTest，命令结果以实际运行的用例为准。
- **工作目录。** Profile 用例从当前目录读 JSON，Base64 用例调用 `../../../erk-core/tests/base64_test.sh`。以下示例保留这层目录关系，执行可脱离 MQTT broker 的 Profile、Base64 和 CBOR 用例。`ERKConfig` 组还会读取当前目录下的 `config.json` 和 `endpoints.json`。遇到失败应同时核对断言、输入和实现。

```bash
sdk_test_dir="$sdk_verify/src/test-run/erk-core/tests"
mkdir -p "$sdk_test_dir"
cp "$sdk_verify/src/erk-core/profiles/"*.json "$sdk_test_dir/"
(
  cd "$sdk_test_dir"
  "$sdk_verify/build/erk-core/tests/erk-core-tests" \
    --gtest_filter='rcpv4utils.*:STPdataprofile.*:STPthingprofile.*:STP_connection_mode.*:STPCbor.*'
)
```

- **其他测试目标。** `j1939-scp-tests` 的 GoogleTest 覆盖 BAM、RTS/CTS 和多种发送触发方式，`dev-linker-tests` 有设备链接收发测试，`erk-keyring-git-tests` 是含独立 `main()` 的密钥存取测试程序。入口为 `erk-3rd-party/` 下相应 `*-git/tests/CMakeLists.txt`，可执行文件在对应构建子目录中。运行前读各自的 `main.cc` 和用例，确认运行依赖和写入位置。`j1939-scp-bam-sender-test.cc` 在循环体内重置退出计数，可用外层超时约束执行。`dev-linker-test.cc` 的 `rts_cts_send_test` 用 `<=` 作数组遍历上界，末次会读取 `lengths` 末尾之后的元素，判读该用例时应考虑这处源码问题。
- **集成环境。** MQTT 组的若干用例连接 `127.0.0.1`，需要检查测试代码中 broker 的端口、认证和超时。`erk-core/tests/` 按 `cmd-*`、`shadow-*`、`ota-*`、`rule-*`、`nanomsg-*` 等名称提供联调用例，也有位置、Schema 和云端时间用例。Python MQTT 脚本引用 `paho.mqtt`，nanomsg 脚本引用 `nnpy`。每次先核对脚本参数、端点、相对路径和副作用。`erk-core/scripts/test.sh` 与 `erk-plugins/scripts/test.sh` 会安装软件包、终止已有进程并尝试启动安装树中的程序，适合在隔离环境中按实际依赖执行。
- **最小启动检查。** 直接运行开发构建时，按根 README 准备应用的当前工作目录、端点、主配置、Profile 和需要加载的插件配置及 `.so`。从 `erk-agent/erk-agent.c` 查看 `--help`、`--version` 和真实启动路径的区别。协议联调使用明确的测试端点和设备替身，记录实际 broker、插件、Profile、Stub 和目标架构。

### 本次核对记录

- 在提交 `7d3b2774` 的临时副本上，x86-64 的 GCC 13.3.0、CMake 3.28.3 默认配置通过，20 个 `*_DIR:PATH` 条目都指向该副本的构建目录。生成的 Makefile 含 50 个命名构建目标，计数排除了 `all` 和安装、清理、打包等通用目标。`ctest -N` 显示 0 项已注册测试。
- 在另一临时副本上同时开启 `ERK_USE_OPENSSL_3X`、`ERK_PLUGIN_VIRTUAL_ADAPTER_ENABLED`、`ERK-RTTY`，配置成功并生成 `virtual-adapter` 目标与 RTTY 的 CPack 配置。单独开启 `PKG_DEB` 也能生成 CPack 配置。单独开启 `ENABLE_GCOV` 在根 `CMakeLists.txt` 的 `add_subdirectory(pregcov)` 处失败。配置通过体现的是目标和元数据生成，编译与打包需要执行相应目标。
- 对两套端点和主配置、三个核心 Profile、三个插件配置、SCP 默认配置及 Schema 模板共 14 个 JSON 文件做语法解析，对 16 个安装、版本与测试脚本做 `bash -n`，均通过。
- 用同一提交的 `base64.c`、`main.cc`、`rcpv4-utils-base64-test.cc` 和仓库内 GoogleTest 1.8.1 在 x86-64 单独编译，运行 `rcpv4utils.*` 得到 3 项通过、1 项失败。失败在 `erk-core/tests/rcpv4-utils-base64-test.cc` 的 `base64_encode` 长度和字节比较。固定输入 58 个 `A` 时，SDK 输出 80 字节，`base64_test.sh` 调用 GNU coreutils 9.4 的 `base64` 输出 82 字节。去掉换行后两者相同。这个现象的核对入口是 `erk-core/rcpv4-utils/base64.c` 和 `erk-core/tests/base64_test.sh`。
- 用同一提交的 J1939 源码、`j1939-scp-bam-sender-test.cc` 和仓库内 GoogleTest 1.8.1 单独编译，运行 `J1939SCP.bam_send_test` 得到 1 项通过。该用例通过回调模拟收发。
- 独立的 CMake 构建尝试在 `googletest-git` 阶段遇到 `No space left on device`，未进入 `j1939-scp-tests` 和 `dev-linker-tests` 的完整目标编译。上面的 BAM 用例结果来自单独编译。
- 全量串行构建中断后的同目录重试，与上一轮残留的 curl 配置进程发生重叠。共享日志记录了两轮配置交错以及 `conftest` 文件丢失，受影响的重试退出码为 2。该结果仅记录本轮验证的环境干扰。完整编译、交叉编译、打包、设备部署与联调按各自执行结果确认。

## 修改前后核对

1. 定位目标提交、目录和 CMake 父链，核对该文件是否参与目标构建、安装或运行时加载。遇到相近的 Stub、Profile 样例或历史包时，以调用点和产物清单确认路径。
2. 修改公开 C 头文件、插件 ABI 或协议时，沿所有在用调用点核对结构体、返回值、内存归属和已有部署的兼容性。上行或下行字段变更要检查 Profile、JSON/CBOR、Topic 和 IPC 两端，相关配置同步见 `rcpv4-config-sync.c` 与 `scp-config-sync.c`。
3. 修改线程、回调和退出路径时，追踪启动、停机、定时器、锁及资源释放的实际顺序。修改缓存、配置或 OTA 时，按实际运行路径检查旧数据、失败重试、重启恢复及安装脚本对持久目录的影响。
4. 产出结论时记录提交、架构、选项、命令、退出状态和适用范围。现场硬件、业务端点、交叉编译、打包和 OTA 各自需要对应的执行证据。附上结论相关的源码位置或复现记录，存档说明与当前实现出现差异时记录两者来源。
