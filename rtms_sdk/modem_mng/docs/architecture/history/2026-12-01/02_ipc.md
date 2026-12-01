# 02 — 蜂窝状态查询与事件 IPC

## 38001 请求与应答

`NanoReqHandler` 创建 nanomsg REP，绑定 `tcp://127.0.0.1:38001`。接收超时 1000 ms，发送超时 3000 ms。接收超时和 EINTR 清零连续错误次数，持续的其他接收错误才触发重绑定。见 `nanomsg_process.hpp:177`、`nanomsg_process.hpp:222`、`nanomsg_process.cpp:1377`。

```json
{"ts":1700000000000,"status":{"network":["cellular"]}}
```

| 位置 | 核对结果 |
| --- | --- |
| `nanomsg_json_frame.hpp:9` `modemParseJsonFrame` | 直接按收到的字节长度调用 cJSON，检查 JSON 本体内的 NUL。有效 JSON 后允许空白或 NUL 填充。允许兼容后缀时，须是对象后有空白分隔的 `--raw`，尾部仍限空白或 NUL。 |
| `nanomsg_process.cpp:1437` | 当前版本仅 EG25G 与 EC200A 打开 `--raw` 兼容。AG35 虽定义 `USE_EC200A_DIAL`，由 `QL_MODULE_PLATFORM_AG35` 显式排除。 |
| `nanomsg_process.cpp:1454` 至 `nanomsg_process.cpp:1502` | 检查 `ts` 和 `status` 存在，且 `status.network` 为数组。跳过非字符串元素，取第一个包含 `cellular` 的字符串构造应答。 |
| `nanomsg_process.cpp:1504` 至 `nanomsg_process.cpp:1562` | 组装 `status.network.cellular`，回复 `ts` 取墙钟整秒，发送长度包括 NUL。数组没有匹配项时无状态应答，组包异常由线程捕获并记录。 |

## 状态采集分支

| 平台 | 读取来源 |
| --- | --- |
| EC200A / AG35 | 身份进 `quectel_identity_snapshot()`。部分 PLMN、CSQ 与注册指标在请求内通过 `serial_atcmd`、本机接口或缓存读取。运营商名字存在按 PLMN 的固定分支，详细口径见字段索引。 |
| EG25G | 接口地址由 `Eg25Network::snapshot()` 获取，IMSI/ICCID 由拨号通道身份缓存提供。IMEI、运营商、PLMN 的 AT 刷新按锁可用性与本地缓存回退。SIM 身份对及 PDP 地址分别有自己的同步边界。 |
| i.MX6ULL / RK3506J | 多项模组字段来自 `PlatformModemState::snapshot()`。i.MX6ULL 通过 `refreshApn()` 在缓存不足且 AT 口就绪时可以发起查询，RK3506J 的同名方法是空实现。状态应答仍会执行主机接口、DNS、路由或可达性检查。见 `nanomsg_process.cpp:1281`、`imx6ull/state/platform_modem_state.cpp:11`、`rk3506j/state/platform_modem_state.cpp:6`。 |

`getStatus()` 从多个 getter 组装字段，入口为 `nanomsg_process.cpp:68`。外部观察的单条 JSON 是一次组装结果，各来源可能来自不同采样时点。完整类型、缺省值、可选字段和位置见 [字段索引](14_接口字段索引.md)。

## 48001 事件发布

`NetWork_EventPublisher::init()` 创建并绑定 PUB。互斥锁保护 socket 和发送。消息根对象含墙钟秒级 `ts` 和 `event.all`，其中 `names` 按位置对应 `data`。发送长度包括终止 NUL。见 `nanomsg_process.hpp:280`、`nanomsg_process.hpp:332`。

订阅者的登记、字段映射及与 SKES 消费端的关系见 [对端源码](13_运行依赖对照.md)。状态 REQ/REP、异步事件 PUB/SUB 与日志各有自己的失败和时序证据。
