# 现场排障

1. [拨号调试经验交接](HANDOVER_DEBUG_EXPERIENCE_EC200A.md)说明如何确认现场版本、区分 SIM/注册/PDP/数据面异常，以及如何按分支解读恢复行为。
2. [诊断脚本](../ec200a_old_diag_network.sh)面向旧单 SIM、ECM/ccinet 部署。将脚本复制到设备后执行 `sh ec200a_old_diag_network.sh`，通过 `-v` 查看详细日志。以输出中的 `PASS/WARN/FAIL` 判断结果，退出码仅表示脚本执行结束。
3. [USB 抓取 CP Log](EC200A_USB抓CP_log操作指南.md)说明采集入口和解析所需材料。AP logcat、拨号日志与 CP Log 各记录不同层面的行为。
4. [上行、下行、Ping 与 LTE 信号指标](网络上行下行与4G信号指标_完整会话记录.md)说明如何结合信号、接口收发和业务探测定位故障。

历史分析和厂商协查记录见 [案例索引](../cases/README.md)。源码恢复逻辑和旧文档的版本对应见 [拨号实现](../design/README.md)。
