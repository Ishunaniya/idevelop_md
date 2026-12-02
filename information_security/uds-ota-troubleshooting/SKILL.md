---
name: uds-ota-troubleshooting
description: >-
  Diagnose engineering-vehicle OTA failures across HMI notification (J1939 TP+JSON),
  VCU preconditions, HEX/bin prepare, CAN UDS flashing (ISO 15765), and Ethernet OTA
  (UDP+FTP). Use when analyzing PCAN .trc/.asc traces, TBOX uds-ota logs, NRC codes,
  screen popup/progress issues, VCU allow/deny, PREPARE/-1003, or Ethernet FIND/FTP/check failures.
---

# UDS / OTA 报文排查

工程车辆 OTA 是跨系统链路。先判失败落在哪一层，再对症取证；不要一上来怀疑刷写算法。

## 何时启用

用户提到以下任一情况时立即按本 skill 执行：

- OTA 升级失败、进度卡住、大屏无弹窗/确认无反应
- UDS 刷写、NRC、编程会话、安全访问、34/36/37
- PCAN `.trc` / ASC、TBOX `uds-ota-client` 日志、HEX 解析失败
- VCU 条件不允许、以太网 OTA（UDP 8831/8931 + FTP）

## 工作流（强制顺序）

复制并勾选：

```
排查进度:
- [ ] 1. 取证齐全（现象 / 任务 / 日志 / 抓包 / 时间对齐）
- [ ] 2. 分层定位（A 通知 / B VCU / C0 HEX / C1 UDS / C2 以太网）
- [ ] 3. 解码或逐步对报文
- [ ] 4. 给出根因 + 证据帧/日志行 + 下一步动作
```

### 1. 取证清单

**必取**

1. 现象：卡弹窗 / 条件校验 / 进度% / 刷写失败 / 升完异常
2. 任务：ECU 类型与地址、版本、包名、MD5、下发时间
3. TBOX 日志：状态机（PREPARE / DOWNLOAD / FLASH…）与错误码
4. CAN 抓包：PCAN `.trc` 或 ASC；注明总线与波特率
5. 时间对齐：抓包起点、日志时间、用户操作时刻

**按路径加取**

| 怀疑层 | 额外证据 |
|--------|----------|
| 显示屏通知 | `0x1CEC*` / `0x1CEB*`；解码 JSON |
| VCU 条件 | `0x1AD6464A` / `0x1AD6ADD0` |
| UDS 刷写 | `18DAxxF1` / `18DAF1xx`；NRC |
| HEX 预处理 | 原 `.hex`、`load_hex_file` 日志 |
| 以太网 OTA | UDP 8931/8831、FTP 21/PASV |

### 2. 分层总览

```text
云平台 → TBOX
  ├─ A. J1939 TP + JSON → 显示屏 HMI（弹窗/确认/进度）
  ├─ B. 周期 CAN → VCU（N档/手刹/电量/车速）
  └─ C. 刷写 → ECU
        ├─ C0 HEX→BIN 预处理
        ├─ C1 CAN UDS（ISO 15765）
        └─ C2 以太网 UDP+FTP（非 DoIP）
```

经验：无弹窗→A；已弹但不允许升级→B；已确认且 VCU 允许但进度失败→C。

### 3. 现象速查

| 现象 | 优先层 |
|------|--------|
| 大屏无升级弹窗 | A：RTS/CTS/EOM/JSON |
| 确认后不开始 | A 确认回包或 B VCU |
| 电量/空挡/手刹提示 | B：`1AD6ADD0` Byte1 |
| 进度偶发失败/卡住 | A TP Abort/EOM；或 C1 NRC |
| PREPARE、进度 0%、-1003 | C0 HEX |
| 进不了编程会话 | C1：`10 02` / NRC 22/7F |
| 安全访问失败 | C1：`27 07/08`、NRC 35/37 |
| 擦除/编程失败 | C1：`31 FF00`、`34/36/37`、NRC 72/70/73 |
| 发现不到以太网 ECU | C2：FIND、全局 ID、8831/8931 |
| FTP/校验失败 | C2：PASV、字节数、结果码 |

详细地址、NRC、错误码见 [reference.md](reference.md)。

## 阶段 A：显示屏通知（J1939 TP）

地址：TBOX=`0x4A`，HMI=`0x28`，PGN=`0x1234`，topic=`/dev/ota`。  
控制：`0x10` RTS · `0x11` CTS · `0x13` EOM_ACK · `0xFF` Abort。

信封：`[1B topic_len][topic...][4B LE json_len][UTF-8 JSON]`。  
`TP声明长度` 必须等于 `1 + topic_len + 4 + json_len`。

**解码脚本（有 TRC 时先跑）**

```bash
python scripts/decode_j1939_ota_trace.py "抓包.trc" --output ./output/本次排查.json
```

关注：EOM_ACK 是否齐全、有无 Abort、`type/action/code/progress/msg_id`、topic 是否 `/dev/ota`。

正常序列：`ota_request` → 用户确认 `response code=0 actor=hmi`（同 `msg_id`）→ 多次 `ota_status`（每条需 EOM）。  
进度 `100` 仍可能是 `status=downloading`，勿单独当失败。

PCAN 的 `Rx` 只表示工具收到帧，**不是**业务方向；方向看 CAN ID 源/目的地址。

## 阶段 B：VCU 条件

| 方向 | CAN ID | 周期 |
|------|--------|------|
| TBOX→VCU | `0x1AD6464A` | 200ms |
| VCU→TBOX | `0x1AD6ADD0` | 200ms |

Byte0：`0x02`=允许，`0x03`=不允许。不允许时读 Byte1（见 reference）。  
Checksum：`(Byte0…Byte6) & 0xFF` 再 `XOR 0xFF`。

## 阶段 C0：HEX → BIN

PREPARE / `-1003` / `parse hex file error` 多半还没进 UDS。

优先查：UTF-8 BOM、行校验和错误、行首非 `:`、传输损坏（MD5 不一致）。  
**推荐修上游 HEX/工具链**；勿静默吞掉校验错误（有砖机风险）。

## 阶段 C1：CAN UDS 刷写

寻址（29 位扩展帧）：

| 类型 | CAN ID |
|------|--------|
| 功能请求 | `18DBFFyy`（yy 常 F1） |
| 物理请求 | `18DAxxyy`（xx=ECU，yy=诊断仪） |
| 物理响应 | `18DAyyxx` |

诊断仪地址常用 `0xF1`（与显示屏通道 `0x4A` **勿混**）。

三段式摘要：

1. **预编程（功能）**：`10 03` → `28 03 03` → `85 02`
2. **主编程（物理）**：`10 02` → `27 07/08` → `2E F184` → `34/36/37`+`31 F001` → `31 FF00` 擦除 → 下应用 → `31 FF01` → `11 01`
3. **后编程（功能）**：`10 83` → `28 80 03` → `85 81` → `10 81` → 物理 `14FFFFFF`

保活：`3E 00` 建议 2~4s；S3server=5s。收到 `78` 用 P2*（约 5s）等待，属正常。  
`36` 超时随块长缩放，勿按固定 100ms 误判。

## 阶段 C2：以太网 OTA（非 DoIP）

顺序不可跳：`FIND` → `SEED/KEY` → FTP PASV+STOR → `FW_CHECK` → 本地刷写 → `UPDATE_FINISH`。  
端口：TBOX UDP `8931`，ECU UDP `8831`，FTP `21`；魔数 `AA 55 55 AA`。

## 输出格式

排查结论按此结构回复：

```markdown
## 结论
- 失败层：A / B / C0 / C1 / C2
- 根因：（一句话）

## 证据
- 关键帧/日志：（CAN ID、时间偏移、NRC/字段值）

## 建议动作
1. …
2. …
```

规范与实车冲突时：**以确认的软件版本行为 + 抓包事实为准**。

## 附加资源

- 速查卡与错误码：[reference.md](reference.md)
- 安装与外发说明：[INSTALL.md](INSTALL.md)
- 显示屏 TRC 解码：`scripts/decode_j1939_ota_trace.py`
