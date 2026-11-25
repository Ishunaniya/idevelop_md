# VBox Artery MCU 固件仓库指南

## 工作目录与证据

- 本文件位于 Codex 会话工作区 `/home/tronlong/lyp/perCode/idevelop_md/vbox_artery_mcu_kernel_with_new_protocol_for_ec200a`。固件 Git 仓库位于 `/home/tronlong/lyp/code/vbox_artery_mcu_kernel_with_new_protocol_for_ec200a`。下文的相对源码路径、Git 和构建命令均以固件仓库为基准。执行命令前确认工作目录。
- 核对基线为源码仓库 `master` 的 `ef8f4b97346bca88a3012d34f07440f24cf4e67f`。开始新任务时先运行 `git status --short --branch` 和 `git rev-parse HEAD`，以当时的工作树重新核对相关路径和行为。
- 当前目标的编译范围看 `atley_mcu_code_kernel.uvprojx`。运行路径看启动汇编、条件编译、初始化调用、注册表和实际调用方。镜像布局看对应构建的链接输出。版本迁移看 `README.md` 与对应提交。
- 两个目录各自有一份 `mcu_analysis_report.md`，两份内容存在差异，源码仓库中的报告在本次基线上是未跟踪文件。两份报告可用于定位，引用具体描述前须回查源码、项目配置或产物。硬件行为、升级端兼容性和实测结果按证据范围表述。
- 本指南覆盖仓库中的应用固件、构建成员、运行入口和交接边界。厂商库按当前目标使用的组件定位。Bootloader、EC200A 对端实现、板卡原理图和正式升级包生成工具需要从对应工程或发布流程取得证据。

## 项目与构建

这是 VBox 的 AT32 MCU 应用固件，通过 RTMS SPI 新协议连接 EC200A，并处理 CAN、锁机、GPS、模拟量、数字 IO、事件、日志、OTA 和电源管理。README 声明支持 VBox V1.2/V1.3。当前 Keil 设备为 ArteryTek **AT32F403AVGT7**，Cortex-M4，带 FPU，小端。固件主、次版本宏为 `0x10` 和 `0x03`，README 记作 16.3（0x10.03）。SPI 协议版本宏 `RTMS_SPI_PROTOCAL_VERSION` 为 1.0。版本宏位于 `Src/User/dev_mng/dev_mng.h`。

| 项目 | 基线配置 |
| --- | --- |
| 构建入口 | 从固件仓库打开 `atley_mcu_code_kernel.uvprojx`，在 Keil µVision 中选中目标 `app` 并执行 Rebuild。 |
| 工具链与设备包 | 工程记录 Arm Compiler 5.06 update 7（build 960，`uAC6=0`）和 `Keil.AT32F4xx_DFP.1.3.6`。FreeRTOS 端口为 RVDS ARM_CM4F，启动汇编为 MDK 版本。 |
| C 编译配置 | 工程启用 C99。目标宏为 `AT32F403Axx, LIBRARY_VERSION, HDV1126, AT32F403AVGT7, AT_START_F403A_V1_0`。包含路径和新编译单元的登记位置见目标的 `VariousControls` 和 `Groups`。 |
| 输出 | 工程输出 `Objects/atley_mcu_code_kernel.axf`。构建后的 `fromelf --bin -o BinKernel\atleyKernel.bin Objects/atley_mcu_code_kernel.axf` 生成裸 BIN。工程关闭 HEX 输出。 |
| 下载与调试配置 | `atley_mcu_code_kernel.uvprojx` 的 `FlashDriverDll` 指向设备包里的 `AT32F403A_1024.FLM`。调试器选项也见 `atley_mcu_code_kernel.uvoptx`。烧录地址和擦除范围应与所用镜像、Bootloader 及台架方案核对。 |
| 已跟踪产物 | `Objects/atley_mcu_code_kernel.axf`、`BinKernel/atleyKernel.bin`、`BinKernel/update_0x10.02.bin`、`BinKernel/update_0x10.03.bin`。全量重建可能修改已跟踪的 AXF 和裸 BIN，审查时检查产物 diff。 |
| 仓库内验证入口 | 基线未发现针对本固件的 Makefile、CMake、CI 或可直接运行的主机测试入口。CMSIS DSP 示例有自己的项目，LITE-utils 的 `lite-utils_testsuites.c` 也存在，二者均在 `app` 编译清单之外。 |

`app` 有 117 个工程文件条目，其中 108 个是 C 或汇编。Git 跟踪的 `Src/User/` 有 50 个一级目录、94 个 C 文件，其中 79 个列入 `app`。新增编译单元时同步检查 `app` 的工程文件和头文件搜索路径。下表列出其余 15 个应用 C 文件，路径相对 `Src/User/`。

| 位置 | 未列入 `app` 的 C 文件 |
| --- | --- |
| 应用模块（5） | `Src/at32f4xx_it.c`、`can_msg/can_msg.c`、`mcu_info_spi_item/mcu_info_spi_item.c`、`rs485/rs485.c`、`share_ram/share_ram.c`。共享 RAM 头文件仍被引用，MCU 信息请求在 `cmd_spi_item.c` 处理。 |
| CIU98（3） | `CIU98/libCRC16.c`、`CIU98/port/stm32l433/port_stm32l433_spi.c`、`CIU98/port/stm32l433/port_stm32l433_util.c`。当前目标列入 AT32 移植。 |
| 工具库（7） | `utils/LITE-utils/lite-utils_prog.c`、`utils/LITE-utils/lite-utils_testsuites.c`、`utils/bs64/b64.c`、`utils/digest/utils_base64.c`、`utils/digest/utils_hmac.c`、`utils/digest/utils_sha1.c`、`utils/misc/utils_net.c`。同一目录的头文件仍可能被应用包含。 |

`Src/User/Inc/` 提供应用头文件与 FreeRTOS 配置。`Src/User/spi_mng/spi_mng.h` 在该基线只含换行。CMSIS 树里的其他 MCU 启动文件、GCC 链接脚本和 DSP 示例各有独立用途。当前固件的启动与链接以 `app` 配置和对应的构建产物为准。Linux 下解析 include 时留意已有引用的大小写，例如 `nmealib/gps.c` 的 `utils/lite-utils/lite-utils.h` 对应 Git 中的 `utils/LITE-utils/lite-utils.h`。

### 链接、启动时钟和升级产物

- 工程 `OnChipMemories` 下的 `OCR_RVCT4` 为 `0x08004000` 起、长度 `0x20000`，`OCR_RVCT9` 为 `0x20000000` 起、长度 `0x10000`。同一工程的 `LDads/TextAddressRange` 则记录 `0x08040000`，`useFile=0`，并保留 `Objects/atley_mcu_code_kernel.sct` 路径字段。基线没有这份分散加载文件。历史 AXF 的首个 `LOAD` 段和 `__Vectors` 都在 `0x08004000`，另有 `0x20010000` 起、大小 `0x28000` 的 RAM 段。涉及地址的修改以新构建的 map、AXF 和板端启动验证为准。
- `Src/CMSIS/CM4/DeviceSupport/startup/mdk/startup_at32f403avgt7.s` 的 `Reset_Handler` 调用 `SystemInit`，再跳转 ARM C 运行时的 `__main`，最终进入 `Src/User/Src/main.c`。`SystemInit` 内的 `SetSysClock()` 调用被注释，VTOR 写入位于 `#if 0`。该目标下 `SystemCoreClock` 的软件初值为 150000000 Hz。整机实际时钟、向量表设置和 Bootloader 跳转需由对应 Bootloader 或板端测量确认，本仓库基线未发现 Bootloader 工程。`main.c` 另有固定地址 `0x08004800` 的 `cnst_boot_version`。
- 当前构建后命令只生成 `atleyKernel.bin`。基线裸 BIN 的 67,064 字节与 AXF 首个 `LOAD` 段的文件数据逐字节相同。`update_0x10.03.bin` 共 67,100 字节，从偏移 36 开始与整个裸 BIN 一致。升级包的生成命令在工程和 README 中均无记录。发布时按实际发布链路核对封装及 Bootloader 兼容性。

## 运行入口与并发

`main()` 设置 NVIC 分组、GPIO 和调试串口，初始化全局 `g_device_mng`，通过 PCF8563/IWDG 标记判断启动类型，同步 RTC、读取上次故障记录，接着初始化 EEPROM、CAN 定时发送和 SPI1 DMA，创建任务并启动调度。任务之外的工作分布在 IRQ 和 FreeRTOS 软件定时器回调中。查 IRQ 定义时，从启动向量到对应模块查符号，再核对 `.uvprojx` 中的源文件归属。

| `main.c` 创建的任务函数 | 优先级 | 栈深度（32 位字） | 主要职责 |
| --- | ---: | ---: | --- |
| `StartDefaultTask` | 2 | 512 | 喂 IWDG、处理 CAN 配置和 MCP2515 错误，SPI 断连超时后触发复位。 |
| `ec20_mng_task` | 8 | 1024 | 等待电压条件，执行 EC200A 供电与启动处理。 |
| `comm_msg_handler_task` | 7 | 3072 | 从 SPI RX 队列取帧并按 item 标签分发。 |
| `sleep_mode_task` | 10 | 1024 | 检查休眠条件，发送倒计时事件并执行关机流程。 |
| `led_task` | 11 | 256 | 更新 LED 状态。 |
| `lock_task` | 13 | 512 | 处理绑定、锁机和解锁请求，并与 ECU 交换状态。 |

- `Src/User/Inc/FreeRTOSConfig.h` 配置 1000 Hz tick、160 KiB FreeRTOS 堆、抢占、软件定时器及 tickless idle。版本宏在 `Src/FreeRTOS/Source/include/task.h` 标为 V9.0.0。该配置使用 `Src/FreeRTOS/Source/portable/MemMang/heap_4.c` 中放在绝对地址 `0x20010000` 的堆数组。`HAL_Malloc/HAL_Free` 由 `Src/platform/hal/HAL_OS_FreeRTOS.c` 对接 FreeRTOS。`PreSleepProcessing` 的 tickless WFI 与 `sleep_mode_task` 的整机关机流程是两个入口。
- `spi_items_mng_new` 调用 RX/TX 注册函数，这些函数初始化 CAN 通道、ADC、GPS（含供电和 USART3）、NCA9555，以及命令、OTA、事件、ADC、DI、定位、NMEA、日志的软件定时器。另有 `ciu98_mng_new` 创建 5 tick 的 `pro_com_timer`。`FreeRTOSConfig.h` 的定时器服务任务优先级为 3，命令队列长度为 10。修改周期或耗时操作时沿同一服务任务核对对其他回调的影响。
- IRQ 定位从启动向量开始。FreeRTOS 端口经 `FreeRTOSConfig.h` 映射 SVC、PendSV 和 SysTick。HardFault 汇编入口调用 `hardfault_info_write`。运行期 CAN 发送用 TMR2，RTC 在 `Src/User/rtc/rtc.c` 用 TMR5。`Src/User/comm_msg/comm_msg.h` 的 `COMM_SPI_TRIGGER_BY_MCU` 和 `COMM_SPI_TIMING_TEST` 默认均为 0。修改 SPI 触发方式时一并核对 `hal_timer.c` 中受宏控制的 TMR5 配置。
- 修改队列、回调或 IRQ 时，追踪初始化顺序、队列元素类型与长度、缓冲区所有权、满队列路径和中断优先级。按调用上下文核对 task/FromISR API，并结合 `FreeRTOSConfig.h` 的实际 `configMAX_SYSCALL_INTERRUPT_PRIORITY`、端口实现和 NVIC 配置评估。持有指针的 `cmd_item_t` 尤其需要沿分发到消费端核对释放责任。

## 按任务定位代码

本节应用模块路径相对 `Src/User/`。

| 领域 | 入口与关联 |
| --- | --- |
| 设备对象、队列与注册 | `dev_mng/dev_mng.c` 的 `dev_mng_init` 创建设备对象、SPI 缓冲、各命令与事件队列，并用 `spi_dev_rx_items`、`spi_dev_tx_items` 初始化 item 管理器。`dev_mng/dev_mng.h` 定义共享状态和版本。 |
| EC200A SPI 传输 | `spi_dma/spi_dma.c` 配置 SPI1 从机和 DMA1。RX 完成由 `DMA1_Channel2_IRQHandler` 校验、置 ACK 并投递 `h_spi_rx_queue`。`comm_msg/comm_msg.c` 的任务解析普通帧，`EXTI9_5_IRQHandler` 组装 TX，`EXTI4_IRQHandler` 因 CS 边沿复位传输计数。引脚、电平和板型识别看 `gpio/gpio.h`、`gpio/gpio.c`。 |
| SPI 数据项与命令 | `comm_msg/comm_msg.h` 定义外层 `comm_hdr_t` 和缓冲大小。头和正文校验调用 `common/common.c` 的 `check_sum_16`，其实现为加和。内层 `spi_item/spi_item.h` 定义 `spi_item_hdr_t` 和 RX/TX 标签，`spi_item/spi_item.c` 负责注册、映射和队列取放。基线 RX 注册 OTA、命令和三路 CAN，TX 注册 OTA/命令应答、三路 CAN、事件、GPS、DI、AI、GPS 串口、日志、NMEA 和聚合 CAN。具体配置和查询由 `cmd_spi_item/cmd_spi_item.c` 的定时回调分发。 |
| CAN 数据路径 | SPI 的逻辑 CAN0/1/2 分别对应片内 CAN1/CAN2 和 SPI4 上的外置 MCP2515。配置和下行队列见 `can_spi_item/can_spi_item.c`，周期发送见 `hal_timer/hal_timer.c` 的 `TMR2_GLOBAL_IRQHandler`。片内 RX 见 `can/can.c`，MCP2515 RX 从 `gpio/gpio.c` 的 EXTI13 分支进入。驱动和统计分别看 `mcp2515/mcp2515.c`、`can_mng/can_mng.c`。 |
| 锁机与绑定 | 命令从 `cmd_spi_item/cmd_spi_item.c` 分流到 `h_cmd_lock_queue` 和 `h_cmd_id_secret_queue`。`lock/lock.c` 调度，`lock/lock_common.c` 管理命令、状态和持久化，`lock/lock_etm.c` 处理当前 RFT_ENGINE 路径的 ECU CAN 交互，`can/can_isa_func.c` 提供按 CAN ID 注册和读取的接口。状态结构见 `lock/lock_common.h`、`lock/lock_general_message.h`。分别核对命令应答和最终 ECU 执行状态。 |
| EC200A 电源、串口与 CIU98 | `ec20/ec20_pwr.c` 实现供电、电源键及状态检查，`ec20/ec20_mng.c` 的 `ec20_config()` 在基线原样返回 config 状态。CIU98 SDK 层见 `CIU98/app/api/`、`CIU98/app/cmd/`、`CIU98/driver/` 和 `CIU98/port/at32f4xx/`。应用侧 USART6 DMA、接收环形缓冲、`pro_com_timer_handler` 和帧分发见 `CIU98/app/CIU98.c`。该模块有向 `h_ec_uart_rx_queue` 投递 EC UART 帧的代码，消费者在 `ec_uart_msg/ec_uart_msg.c`。当前六个任务中无 `CIU98_task` 或 `ec_uart_mng_task`，应用树中也未定位到 `ciu98_usart6_init()` 调用。判断串口通路时同时核对配置、启动和消费者。 |
| 电源、低功耗与板型 | `gpio/gpio.c` 从 PE10 选择硬件版本 `0x12/0x13` 和 SPI ACK 引脚。`sleep_mode/sleep_mode.c` 使用 ACC 和 CAN 活动续期，源码以 `SLEEP_SRC_CAN0` 位控制对共享 `is_can_msg_received` 标志的判断，该标志可从多个 CAN RX 入口设置。关机走 EC200A 断电、可选 PCF8563 唤醒、共享 RAM 状态、板级掉电控制及复位。引脚极性、唤醒方向和阈值结合 `gpio/gpio.h`、`adc/adc.h` 及对应板型验证。 |
| 数据采集、事件和日志 | `adc/`、`adc_spi_item/` 对应采样与 AI 上报，`io_spi_item/` 对应 DI/DO，`nca9555/` 为 IO 扩展驱动。`nmealib/gps.c` 的 GPS RX 入口使用 USART3，解析在 `nmealib/src/`，上报在 `gps_spi_item/`。`event_spi_item/` 处理事件检测和上报，`led/` 处理指示，`log/log.c` 的调试端口使用 USART1，SPI 日志看 `log_com_spi_item/`。`g_sensor/` 有 I²C 探测代码并列入工程，基线未定位到 `g_sensor_init()` 调用。 |
| 时间、总线和基础设施 | `rtc/`、`pcf8563/`、`i2c/`、`at32f4xx_i2c_ex/`、`at24cxx/`、`e2prom/` 分别提供时间、外部 RTC、I²C 和 EEPROM 支持。通用串口、FIFO 和工具看 `uart/`、`rb/`、`rb_obj/`、`common/`、`utils/`。固件还包含 `extend_ram/` 和 `share_ram/` 的内存相关定义。 |
| MCU OTA 与 FOTA 参数 | SPI OTA 从 `ota_spi_item/ota_spi_item.c` 的定时回调进分包处理，调用 `ota/ota.c` 擦除暂存区、从暂存镜像检查分段并写入描述信息，接收完成分支触发复位。另有 `fota/fota.c` 管理 EEPROM 中的 FOTA 配置，由 `dev_mng_init` 创建管理对象。检查升级时分别追踪 SPI 分包、落盘格式、复位后的加载行为与镜像封装。 |

工程基础依赖在 `Src/CMSIS/`（核心、设备支持、启动汇编与 DSP 库）、`Src/AT32F4xx_StdPeriph_Driver/`（厂商外设库）、`Src/FreeRTOS/Source/`（内核、端口、堆和 CMSIS-RTOS 适配）和 `Src/platform/`（IoT 接口及 FreeRTOS HAL）。以文件列表判定当前目标实际使用的库和移植。

### 跨模块变更的核对点

- SPI 的普通包分支负责 item 分发。`COMM_CMD_OTA` 在帧头文件中有定义，基线 `comm_msg_handler_task` 只分发 `COMM_CMD_NORMAL`，实际 OTA 走普通包内注册的 OTA item。变更解析或收发时核对帧、item、业务头三层的长度与校验，以及 ACK 电平和业务应答。
- CAN 波特率由 `can_rx_spi_item_register` 从 Flash 读取并初始化各通道，无效值回落到 250。更改波特率的命令经 `can_cmd_handle` 持久化，有变化时走延后复位流程。验证配置时覆盖应答、复位和复位后的重新加载。
- 锁机有平台请求状态和 ECU 反馈状态。`lock_task` 周期执行命令消费、心跳、反馈读取、待发命令和状态上报。排查状态不一致时对照两份状态、CAN 回读、`lock_common.c` 的 `send_ecu_status_to_platform`，以及 `cmd_spi_item.c` 中返回锁机执行状态的 `CMD_TAG_LOCK_REPLY` 分支。
- OTA 收尾时，基线 `ota_file_build_info()` 中的 `ota_file_size` 初始化为 0，函数体没有累加，调用点随后复位且未使用布尔返回值。评估升级成败时要核对 MCU 写入元数据和 Bootloader 实际判据，仓库内的源码只能证实前者。

## 持久化与兼容性

| 区域 | 定义和访问 |
| --- | --- |
| 内部 Flash 与故障记录 | `Src/User/flash/flash.h` 在基线定义 1 MiB Flash、2 KiB 页。锁状态/密码从 `0x080D0000`、CAN 波特率从 `0x080D1000`、设备 ID/密钥从 `0x080D2000` 开始，其读写见 `lock/` 和 `can_spi_item/`。COM/GPS/DI/AI 地址宏也在头文件中，基线应用源码搜索仅见定义。`Src/User/Src/main.c` 定义 `SYS_CRASH_INFO_ADDR=0x08024000`，读写函数和 HardFault 汇编入口可互查。 |
| OTA 暂存 | `Src/User/ota/ota.h` 定义擦除范围 `[0x08070000, 0x080D0000)`，元数据预留 0x1000，镜像数据从 `0x08071000` 开始。OTA 结束边界与锁参数起址相邻。 |
| EEPROM | AT24Cxx 的访问和用户区约束看 `Src/User/at24cxx/`，带校验的数据读写和错误行为看 `Src/User/e2prom/`，FOTA 的 EEPROM 结构看 `Src/User/fota/`。 |
| 跨复位共享 RAM | `Src/User/share_ram/share_ram.h` 定义 `SHARA_RAM_ADDR=0x2000FF00`。设备管理器直接绑定此地址，休眠任务设置状态和 CRC。涉及结构、地址、校验或清除时机时需核对 Bootloader 约定。 |

- Flash 读写接口的 `NumToRead/NumToWrite` 以半字计数。`flash.c` 中名为 `FLASH_Erase` 的辅助函数逐半字调用 `FLASH_ProgramHalfWord(..., 0xFFFF)`，OTA 暂存区擦除使用厂商 `FLASH_ErasePage`。调整地址、结构或擦除路径时，核对对齐、字节与半字换算、跨页、相邻存储数据及已有设备数据的兼容性。
- 提交 `675f35a` 在 0x10.02 引入锁机相关旧地址迁移。`ef8f4b9` 在 0x10.03 移除该首次升级/烧写迁移。涉及锁机持久化或跨版本升级时，按实际起始版本和原始 Flash 布局验证保留数据。
- SPI、UART、CAN 和 Flash 结构如有变动，沿生产者、消费者与持久化路径核对字段宽度、对齐、字节序、校验覆盖范围、版本兼容与状态回退。当前代码存在通过结构体布局直接收发或持久化的路径。主机编译结果需结合 ARMCC 布局或目标机样本验证。

## 修改与验证

1. 先定位目标、调用入口及对应板型。对照同目录的 C/H 声明、实际注册与 IRQ/任务上下文。源码有 UTF-8 与非 UTF-8 注释，也有使用单独 CR 换行的文件，例如 `Src/User/nca9555/nca9555.c`。局部编辑时保留原编码和换行。复用项目已有 HAL、状态、队列和工具函数。
2. 静态检查 `git diff --check` 和完整 diff。涉及构建、链接、协议或存储时一起检查工程文件、文件成员、协议头、注册表及对应调用方。检查源文件是否只存在于目录中，或确实进入了当前目标。
3. 在具备项目所记录的 Keil/ARMCC 和设备包的环境下重建 `app`。记录编译/链接诊断、AXF 和裸 BIN 的时间及大小，必要时核对 map、向量位置、绝对段和镜像边界。历史产物可作对照。文档初始化只完成了静态核对和已跟踪产物检查。
4. 固件行为变更按涉及范围做台架回归。SPI 核对两种板型握手、收发和业务应答。CAN 核对三路映射、标准帧/扩展帧、收发与错误恢复。锁机核对授权命令、ECU 返回、超时、重启和已存状态。低功耗核对 ACC、CAN 活动、RTC 唤醒和 EC200A 电源时序。OTA 核对正常升级、掉电恢复及升级前后参数保留。改动 USART6、GPS、IO、ADC 或 I²C 时使用对应外设或总线抓取核对。记录所用板型、搭配固件版本和观测结果。
5. 交付说明区分源码可证实的行为、历史产物观察、新构建结果及板端结果。对缺失的 Bootloader、对端协议实现、封装工具或硬件条件，明确写出尚无法确认的结论及其依赖。

### Linux 下的只读核对命令

```bash
cd /home/tronlong/lyp/code/vbox_artery_mcu_kernel_with_new_protocol_for_ec200a
git status --short --branch
git rev-parse HEAD
git diff --check
rg -n 'TargetName|pCCUsed|Device>|PackID|OCR_RVCT4|TextAddressRange>|AfterMake|FilePath' atley_mcu_code_kernel.uvprojx
rg -n 'xTaskCreate|vTaskStartScheduler' Src/User/Src/main.c
rg -n 'spi_dev_rx_items|spi_dev_tx_items|dev_mng_init' Src/User/dev_mng/dev_mng.c
readelf -h -l Objects/atley_mcu_code_kernel.axf
readelf -sW Objects/atley_mcu_code_kernel.axf | rg '__Vectors|Reset_Handler|cnst_boot_version|ucHeap'
sha256sum BinKernel/*.bin
```

从源码仓库根目录运行下列命令，可重新对账 Git 跟踪的应用 C 文件与工作树中 `app` 的成员。处理其他版本时，以实际输出为准。

```bash
python3 - <<'PY'
from pathlib import Path
from subprocess import check_output
from xml.etree import ElementTree

tracked = set(check_output(["git", "ls-files", "Src/User"], text=True).splitlines())
target = next(t for t in ElementTree.parse("atley_mcu_code_kernel.uvprojx").findall(".//Target")
              if t.findtext("TargetName") == "app")
entries = [Path(node.text.replace(chr(92), "/")).as_posix()
           for node in target.findall("./Groups/Group/Files/File/FilePath")]
application_c = {path for path in tracked if path.endswith(".c")}
assert len(entries) == len(set(entries)), "工程清单有重复条目"
assert all(Path(path).is_file() for path in entries), "至少一个工程文件不存在"
print("应用目录", len({path.split("/")[2] for path in tracked}))
print("工程条目", len(entries))
print("应用 C 文件", len(application_c), "列入 app", len(application_c.intersection(entries)))
print("未列入 app 的应用 C 文件")
print(*sorted(application_c.difference(entries)), sep="\n")
PY
```
