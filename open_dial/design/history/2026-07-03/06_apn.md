# 06 — apn/apn.c + apn/apn.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

APN 配置从 `/usr/dial/apn.json` 读取，按 ICCID 精确匹配记录，写入模组的公网 profile `DATA_CALL_APN_PUBLIC`（6，`_public.h:35`）。未命中时向同一 profile 写入空 APN，设计意图是让模组自动选择。文件开头保留 `m_data_call.c` 示例的标记和部分示例函数。

`apn.c:26` 的 `data_call_service_error_cb()` 仅被同文件的示例注册函数引用（`apn.c:46-59`）。运行期在 `dial.c:325` 注册的是 `dial.c:114-118` 的同名 `static` 回调，两者具有不同的链接作用域。

## 二、关键数据结构、宏（apn.h）
```c
typedef struct { char iccid[32]; char apn[32]; char usr_name[32]; char pwd[32]; } apn_obj_t;
```
| 宏 | 值 |
|---|---|
| `APN_JSON_NAME` | `"apn.json"`（apn.h:77） |
| `APN_NAME_PUBLIC` | `"apnpublic"`（`apn.h:78` 与 `_public.h:37` 重复定义，值相同，基线源码中未使用此宏） |

## 三、逐函数分析

### sample 函数（运行期不调用）
- `data_call_service_error_cb`（`apn.c:26-29`）：仅打印服务异常提示。
- `item_ql_data_call_init/set_service_error_cb/deinit`（`apn.c:31-74`）：sample 菜单封装。
- `dump_data_call_config`（`apn.c:76-131`）：打印 param 的 apn_id/ip_version/reconnect_mode/interval。
- `item_ql_data_call_get_list`（`apn.c:133-155`）：`ql_data_call_get_list` 打印实例列表。
- `dump_apn_cfg`（`apn.c:157-164`）：打印 apn_config 字段。
- `apn_set(apn_id, profile_idx, usr_name, pwd)`（`apn.c:166-188`）：构造 `cfg`（ip_ver=V4，`apn_name="apn<idx>"`），`ql_data_call_set_apn_config(apn_id, &cfg)`。**无工程内调用者**。

### `apn_obj_t *apn_load_from_json(char *json_path, int *p_apn_count)`（`apn.c:190-297`）
- `fopen` → `fseek/ftell` 求长度 → `malloc(len+1)` → `fread`（校验读取字节数）→ `str[len]='\0'` → `json_tokener_parse`。
- 先将 `*p_apn_count` 置零。取根对象的 `"apn"` 成员，用 `json_object_array_length()` 读长度。长度大于零时分配并清零 `apn_obj_t` 数组，将长度写回 `*p_apn_count`。
- 逐条用 `json_object_object_get_ex()` 取 `apn`、`iccid`、`usrname`、`pwd`。每个字段最多复制 31 字节并补 `\0`。缺失字段保留零值，`supplier` 只查找成员，未读取其值。
- 结束 `json_object_put(obj)`（注释说明修复过 put(json_temp) 的误用崩溃——borrowed reference 不应 put）。`free(str)`、`fclose`。
- 成功时返回由调用方 `free()` 的堆数组。文件打不开、分配或读取失败、JSON 解析失败、缺少 `apn` 成员或数组为空时返回 NULL。

### `int set_apn(char *iccid)`（`apn.c:299-373`）—— **运行期实际使用**
1. 拼 `json_path = "/usr/dial/apn.json"`（`apn.c:305`）。
2. `apn_load_from_json` 载入，打 `[APN] load … count=N`。
3. 数组非空时用 `strcmp(p_apn_obj[i].iccid, iccid) == 0` 找第一条精确匹配。命中后清零配置，拷贝 APN、用户名和密码，设置 `QL_NET_IP_VER_V4`，写入 profile 6（`apn.c:308-344`）。配置失败时记录 SDK 返回码并释放数组，返回 -1。
4. 未读到数组或未匹配时，用零初始化配置，令 `apn_name` 为空串，设置 `QL_NET_IP_VER_V4`，写入 profile 6（`apn.c:348-368`）。配置失败时同样记录 SDK 返回码并释放数组，返回 -1。
5. 释放数组，返回 `QL_ERR_OK`（`apn.c:371-372`）。

两个分支互斥，命中后写入失败也会直接返回。`dial_loop()` 忽略 `sim_get_iccid()` 的返回值，即使读卡失败仍会将缓冲区传给 `set_apn()`，后者允许空串参与比较。无论 `set_apn()` 成败，`dial_loop()` 都继续创建数据连接并尝试配置 profile 6（`dial.c:293,333-335,355-382`）。`dial.c:288` 的“默认 apnpublic”是旧注释，兜底分支以 `apn.c:354-362` 为准。

## 四、关键分支/阈值

| 位置 | 内容 |
|---|---|
| `apn.c:312` | ICCID `strcmp` 精确匹配 |
| `apn.c:338,362` | 均写 `DATA_CALL_APN_PUBLIC`（6） |
| `apn.c:321,360` | 两个分支都显式设置 `QL_NET_IP_VER_V4` |
| `apn.c:348-362` | 无记录或未命中时写入空 APN |

## 五、潜在问题 / 需实测确认

1. `apn_load_from_json()` 未检查 `fseek()` 结果，也未检查 `ftell()` 的负值及长度向 `int` 的转换（`apn.c:205-215`）。例如长度为 -1 时会请求 `malloc(0)`，若分配返回非 NULL，`fread()` 会接收转成 `size_t` 的长度。
2. JSON 解析后，`apn` 成员未做数组类型检查便传给 `json_object_array_length()`。字段值也未检查类型或 `json_object_get_string()` 的 NULL 返回值便传给 `strncpy()`（`apn.c:226-277`）。这些输入能否安全走到兜底，取决于实际 JSON 值和设备所用 json-c 行为。
3. 匹配日志 `[APN] matched` 会原样输出 ICCID、用户名和密码（`apn.c:322`）。未调用的示例 `apn_set()` 则用 `sprintf()` 和 `strcpy()` 写配置字段（`apn.c:174-176`）。
4. `apn.c:335-336` 的注释提到公网 profile 6 和私网 profile 7。基线运行期无 profile 7 配置分支。空 APN 下模组的自动选择结果、私网卡在目标配置中的表现需实测。
5. `apn_get_idx()` 只在 `apn.h:80` 声明，基线源码中无定义及调用点。
