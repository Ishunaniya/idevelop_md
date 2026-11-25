# 07 — 掉电状态、迁移和状态文件

## 一、三个文件的生命周期

| 载体 | 生成方式与消费方 |
| --- | --- |
| `/tmp/realtime_status.json` | `main` 每次启动尝试用 profile 的 `realtime_schema` 覆盖。状态管理器构造时读入并要求根为对象。运行时读者查询内存快照，下面的计数、设置、RFID 写入各自的状态树路径。见 `main.cc:167`、`main.cc:266`、`core/realtime_status_manager.cc:628`、`core/realtime_status_manager.cc:1978`。[实时状态管理](03_realtime_status_manager.md) |
| `/tmp/SensorStatus` | 显式开启 Modbus 且配置、通道初始化通过时，主程序根据映射预填零。5 s watcher 在两种 profile 上都注册，保留已有键并按 CAN 通用映射或 Modbus 的实际接收记录重算。坏 JSON 重建，定期更新使用同目录临时文件原子替换。见 `main.cc:157`、`main.cc:279`、`main.cc:310`、`core/realtime_status_manager.cc:1923`。 |
| `/data/forklift_persistent.db` | 共享 SQLite 掉电库，`persistent_state(id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)` 保存一份完整 JSON 对象。旧 `/data/forklift_persistent.json` 是首次初始化导入源。实际路径取 `PERSISTENT_DB_FILE`、`PERSISTENT_DATA_FILE` 的编译期默认值或覆盖。profile 的 `persistent_file` 字段仍在。Modbus 的 `sensor_db` 是另一套配置库。见 `profiles/forklift/vehicle_profile.json:15`、`core/persistent_state_store.cc:17`、`core/persistent_state_store.cc:172`、`core/persistent_state_store.cc:258`、`main.cc:288`。 |

## 二、SQLite 函数与返回约定

| 函数 | 数据、失败及资源释放 |
| --- | --- |
| `PersistentStateStore::PersistentStateStore` | 构造只保存两个路径，初始化推迟到首个 `Load/Save`。父目录须已存在并具备相应权限。每实例持有互斥锁和初始化完成标志。见 `core/persistent_state_store.h:17`、`core/persistent_state_store.cc:167`。 |
| `DatabaseHandle` / `~DatabaseHandle` / `get` | 用 `READWRITE / CREATE / FULLMUTEX` 打开，设置 5000 ms busy timeout，执行 `PRAGMA synchronous=EXTRA`。打开或同步策略失败时先释放已得到的句柄及错误文本再抛异常。复制构造和 `operator=` 均删除，析构关闭，`get` 仅在作用域内借用原始句柄。当前代码未显式设置 `journal_mode`，源码注释解释默认 DELETE journal 下 EXTRA 的目录同步目的。见 `core/persistent_state_store.cc:29`、`core/persistent_state_store.cc:56`。 |
| `Exec` | 包装 `sqlite3_exec`，错误包括调用方操作名以及 SQLite 返回的错误文本，提取后释放错误字符串。用于建表、开始和提交事务。见 `core/persistent_state_store.cc:69`。 |
| `ReadState` | prepare 并查询 `id=1`。`SQLITE_DONE` 表示无记录，finalize 后返回 false。prepare/step 失败抛异常。已有行按 SQLite 给出的字节长度完整解析 payload，NULL、JSON 解析失败、根节点非对象分别报错，已有 statement 在离开前 finalize。见 `core/persistent_state_store.cc:78`。 |
| `WriteState` | 先 `state.dump()` 序列化，再 `BEGIN IMMEDIATE`。准备绑定参数的 UPSERT，按实际字节数绑定 `?1`，通过 `SQLITE_TRANSIENT` 交 SQLite 复制，`step` 必须为 `SQLITE_DONE`。prepare 失败尝试回滚，bind/step 失败记录 SQLite 错误并 finalize、回滚。成功 step 后 finalize 再 COMMIT，提交失败尝试回滚并重抛。见 `core/persistent_state_store.cc:116`。 |
| `RemoveLegacyFile` | `std::filesystem::remove`，直接移除错误或删除未完成且路径仍存在时抛异常，查询文件状态失败也会抛异常。路径已经不存在视为清理完成。见 `core/persistent_state_store.cc:155`。 |
| `EnsureInitialized` | 已初始化直接返回。否则打开连接、建表，按已有行和旧文件的组合走下节的分支，完成后才置 `initialized_`。见 `core/persistent_state_store.cc:172`。 |
| `Load` | 实例锁内确保初始化，再开连接读取并按值返回完整对象。已初始化后若表中记录消失，报“数据库记录缺失”。异常向调用者传播。见 `core/persistent_state_store.h:27`、`core/persistent_state_store.cc:230`。 |
| `Save` | 先检查根类型，无效即 false。实例锁内确保初始化、另开连接再写一整个对象。捕获标准异常并返回 false，按需写出错误文本，成功时保留 `error` 的原内容。保存接口调用一次对应单行更新事务。见 `core/persistent_state_store.h:31`、`core/persistent_state_store.cc:240`。 |
| `GetPersistentStateStore` | 函数局部静态实例统一服务状态管理器和 Qt 桥。见 `core/persistent_state_store.h:48`、`core/persistent_state_store.cc:258`。 |

## 三、旧 JSON 的首次导入和续做

| 数据库及源文件 | 当前行为 |
| --- | --- |
| 没有 `id=1`，旧文件也不存在 | 提交空对象，回读核验后置完成标志。 |
| 没有 `id=1`，旧文件存在 | 打开并完整解析 JSON，要求对象。提交原对象 → 回读 `id=1` → 按 JSON 值比较相等 → 删除旧文件 → 置完成标志。 |
| 已有合法 `id=1`，旧文件不存在 | 读取成功并直接置完成标志。 |
| 已有合法 `id=1`，旧文件存在 | 独立完整解析旧文件。对象和值与数据库相同才继续删除，支持上次已提交但未删文件的情况。两份内容冲突时初始化报错，旧文件保留。 |
| 数据库行坏，或旧文件无法打开、无效、为非对象 | 抛异常保留旧文件。无行路径会具体报告非对象，已有行路径把非对象归入不一致。迁移使用完整 JSON 解析，尾随空白可接受，拼接第二份 JSON 或其他尾随内容会拒绝。 |
| 提交/回读核验失败，或旧文件删除失败 | 返回错误且初始化标志仍为 false。提交后的删除失败可能同时留下新数据库行和旧源文件，下次仍按双份内容核对。 |

源见 `core/persistent_state_store.cc:172`、`core/persistent_state_store.cc:181`、`core/persistent_state_store.cc:204`、`core/persistent_state_store.cc:222`。初始化异常会由状态管理器构造一路回到 `main` 的初始化失败退出。桥初始化的独立读取同样会传播为桥初始化失败。见 `core/realtime_status_manager.cc:628`、`main.cc:269`、`vehicles/forklift/skes_qt_bridge.cc:2863`。

## 四、对象字段、锁与提交时机

| 调用入口 | 读改写和可见性 |
| --- | --- |
| `RealtimeStatusManager::LoadPersistentData` | 启动恢复里程、显示工时和累计工时，旧版缺累计字段以显示工时填充。逐项清洗 RFID 历史，保留近 100 条，兼容旧单条字段。恢复待保养与下一节点。详细约定见 `core/realtime_status_manager.cc:2750`、`core/realtime_status_manager.cc:2814`。[恢复与计数](03_realtime_status_manager.md) |
| `SavePersistentDataLocked` / `SavePersistentData` | 在完整对象上覆盖 `totalMileage`、`totalWorkHours`、`cumulativeTotalWorkHours`、`unlockCardId`、`unlockTime`、`unlockDuration`、`rfidHistory`、`maintenancePending`、`nextMaintenanceHours`、`lastSaveTime`，最后一个是墙上时钟转 `time_t`。普通保存入口获取整段读改写所用的 `g_persist_file_mutex`。带 Locked 的前置条件是调用者已持有该锁。底层读取与事务提交均失败可返回 false 并记录。见 `core/realtime_status_manager.cc:2865`、`core/realtime_status_manager.cc:2900`。 |
| `SetTotalMileage` / `SetTotalWorkHours` / `ConfirmMaintenance` | 拿状态锁，再拿掉电锁。里程和显示工时带候选值提交，成功后更新内存字段。确认保养先暂置候选状态，提交失败在两把锁仍持有时回退。见 `core/realtime_status_manager.cc:2906`、`core/realtime_status_manager.cc:2926`、`core/realtime_status_manager.cc:2945`。 |
| `SkesQtBridge::SavePersistent` | 用同一 `g_persist_file_mutex` 保护跨两次存储调用的读改写。覆盖 `password`、`speedMode`、`steeringMode`、`horizontalStopSetting`、`language`、`screenBrightness`、`disableCardSwipe`、`displayLogo`、`tempCardSwipe`、`autoSetDateTime`、`timezoneIndex`、`twentyFourHoursFormat`，移除 `passwordKdf/passwordIterations/passwordSalt/passwordHash`。当前密码项沿用明文字段。见 `vehicles/forklift/skes_qt_bridge.cc:943`。[桥接命令与设置](04_skes_qt_bridge.md) |
| `SkesQtBridge::LoadPersistent` | 桥启动时用包装函数取完整对象，对密码长度和整数设置作字段级检查后恢复时区、NTP、状态树和亮度。当前提交版的按字段默认值和上下限见 `vehicles/forklift/skes_qt_bridge.cc:974`、`vehicles/forklift/skes_qt_bridge.cc:984`。 |
| 周期与即时保存 | watcher 首次 5 s 后执行，之后每 60 s 保存。整车工时使能由真变假、累计工时跨保养阈值、有效 RFID 解锁及匹配的下电结算都触发即时保存。关闭主流程会停止线程和桥，当前无关闭专用的最后一次计数提交。见 `core/realtime_status_manager.cc:794`、`core/realtime_status_manager.cc:1240`、`core/realtime_status_manager.cc:1697`、`core/realtime_status_manager.cc:3107`、`core/realtime_status_manager.cc:3160`、`main.cc:444`。 |

锁方向为状态管理器 `mutex_` → `g_persist_file_mutex` → 存储实例 `mutex_`。只有需要同时修改状态树和掉电对象的入口才持有三层，桥保存持有后两层。定时保存先完成并释放掉电锁，再读取实时快照，不会逆序嵌套两锁。SQLite 事务保护每次整对象写入，调用方的外层互斥使本进程里的两个字段所有者不会互相覆盖。直接操作数据库的独立进程不受这把内存锁约束。见 `core/realtime_status_manager.cc:2900`、`core/realtime_status_manager.cc:2906`、`core/realtime_status_manager.cc:3146`、`vehicles/forklift/skes_qt_bridge.cc:943`、`core/persistent_state_store.cc:230`。

## 五、原子文件工具

| 函数 | 行为 |
| --- | --- |
| `atomic_file::WriteAll` | 用累积写入偏移处理短写，`EINTR` 重试，其他错误或零字节写入返回 false。可选填错误文本。见 `core/atomic_file_utils.h:30`。 |
| `atomic_file::Write` 准备 | `lstat` 检查目标，存在时仅接受普通文件并沿用低九位权限，不存在使用 0644 或指定模式。用 `O_WRONLY/O_CREAT/O_TRUNC/O_CLOEXEC/O_NOFOLLOW` 打开同目录固定名 `<path>.tmp`，执行 `fchmod`、完整写入、`fsync`、`close`。提交前任何一步失败均返回 false，成功打开后的失败会清理临时文件。见 `core/atomic_file_utils.h:59`、`core/atomic_file_utils.h:74`。 |
| `atomic_file::Write` 提交 | `rename` 失败清理临时文件并返回 false。成功即目标换为新内容，再尝试打开、同步和关闭父目录。目录侧有错误记录到 stderr 和可选参数，仍返回 true。固定临时名的调用路径由同一 watcher 串行使用。见 `core/atomic_file_utils.h:98`、`core/realtime_status_manager.cc:1957`。 |
| `atomic_file::PreserveCorrupt` | 可把指定文件改名为 `<path>.corrupt`，rename 成功或 `ENOENT` 返回 true，其他错误返回 false。当前 `SensorStatus` 读坏文件后直接重建对象并调用 `Write`，生产路径没有对此 helper 的调用。见 `core/atomic_file_utils.h:147`、`core/realtime_status_manager.cc:1923`。 |

## 六、验证边界

`tools/persistent_state_store_test.cc:149` 的场景覆盖迁移首次/重试、尾随废料/拼接值/空白以及模拟已提交数据库记录在 journal 删除丢失条件下的表现。状态、桥接重读和故障注入用例见 `tools/dataengine_safety_test.cc:160`。主机验证说明 SQLite 事务与测试模型的行为，实际异常掉电后是否保持提交还依赖目标文件系统、存储介质和实际 journal 模式。[构建与验证](10_build_validation.md) · [核对与工单](11_核对与工单.md)
