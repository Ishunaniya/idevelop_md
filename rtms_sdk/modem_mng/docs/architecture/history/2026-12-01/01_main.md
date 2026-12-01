# 01 — 入口、启动与退出

## 五个入口与装配

| 入口 | 装配顺序与等待语义 |
| --- | --- |
| `ec200a/main.cpp:78` | SD 日志、CP dump 和诊断初始化，等 `ccinet0` 最多 30 秒，登记 CPActive，再启动 38001 线程、初始化 48001 和流量对象，启动拨号线程。首个接口回调等 60 秒，超时只报提示。 |
| `ag35/main.cpp:78` | 自有入口装配同类公共服务，拨号线程使用 AG35 实现。接口发布与流量使用 `setInterfaceName()`。等待条件与退出顺序见 `ag35/main.cpp:181` 至 `ag35/main.cpp:232`。 |
| `eg25/main.c:58` | 先安装退出信号并启动诊断 observer，再登记 CPActive、读取配置、通过 C 包装启动 REP/PUB、建拨号上下文及 `dial_task`。SMD 打开失败先记录，状态机仍启动。主线程每轮补采身份和 CSQ。流量监测分支检查接口名称，当前接线见 [08](08_traffic.md)。 |
| `imx6ull/main.cpp:10` | 初始化日志，解析 `RTMS_MODEM_INITIAL_DIAL_TIMEOUT_SECONDS` 的 0–86400 秒取值并进入自己的 `runModemService()`。缺省 0 允许首次拨号持续恢复。 |
| `rk3506j/main.cpp:7` | 获取 AT 进程所有权，设置 GPIO 网灯，启动模式设为 `Unknown`，再进入自己的 `runModemService()`。持锁失败直接退出。 |

五个目标的 CPActive 名称均为 `modem_mng`，登记用纯版本。EC200A、AG35、EG25G 登记 60 秒，主机侧两个目标登记 30 秒。拨号循环的 `cpactive_upt_atime()` 表示进程活动，和蜂窝是否连通是两条状态线。库和守护端见 [运行依赖](13_运行依赖对照.md)。

## 关键入口函数

| 位置 | 行为 |
| --- | --- |
| `ec200a/main.cpp:37`、`ag35/main.cpp:37` `getIntValue` | 取流量阈值，缺键转为 `0xffff`，字符串留原值。 |
| `ec200a/main.cpp:53`、`ag35/main.cpp:53` `setInterfaceName` | 向状态处理器和流量监测传接口名，并唤醒主线程的接口等待。 |
| `ec200a/main.cpp:67`、`ag35/main.cpp:67` `signal_handler` | SIGINT/SIGTERM 通知拨号器退出。主线程 join 拨号线程、停止流量、收尾 CP dump 与日志，再 `exit(0)`。下方显式停止并 join REP 的语句位于该退出点之后。 |
| `eg25/main.c:41`、`eg25/main.c:47` | 信号回调只写 `sig_atomic_t` 标志，由主线程和拨号线程消费。主线程随后等待拨号线程、停止观察器、清理受管 RBMaster 和流量，并调用 REP 回收函数。 |
| `nanomsg_process_wraper.cpp:19`、`nanomsg_process_wraper.cpp:34` | C 接口创建状态对象和线程。停止函数先 join 再析构，没有给 REP 循环设置退出标志。主线程若走到这里且 REP 仍在运行，便会等待该线程退出。见 `eg25/main.c:225`、`nanomsg_process.cpp:1383`。 |
| `imx6ull/service/modem_service.hpp:63` | 主机侧服务入口。CPActive 登记失败时继续，REP 或 PUB 绑定失败时退出。首次拨号只有成功发布接口才启动额度监测，配置的正超时到期则请求拨号线程退出。 |
| `rk3506j/service/modem_service.hpp:63` | 主机侧服务入口。服务绑定有自己的重试线程，拨号进度和首接口等待分别记录。 |

## 首次失败与退出边界

- 开机网卡检测、首次接口发布、持续断网恢复属于不同计时段。EC200A 开机硬门槛在 `ec200a/main.cpp:111`，接口回调等待则在 `ec200a/main.cpp:189` 以后。两次等待的起点及后果不同。
- EG25 的诊断线程启动失败时退回采样调用点记心跳。SMD 不可用和 `pthread_create` 失败也有各自路径。见 `eg25/main.c:67` 至 `eg25/main.c:139`。
- EC200A、AG35、EG25 的 L3 分支可直接退出进程，路径与收到 SIGTERM 后回收不同。RK3506J 由服务退出回调关 LED。解释现场日志时保留退出原因和最后一次进程活动记录。
- 构建生成 `modem_mng_startup_level.json`，值为 1。实际运行次序还取决于发布包中的启动列表及设备配置。见 `CMakeLists.txt:334` 和 [构建验证](10_build_validation.md)。
